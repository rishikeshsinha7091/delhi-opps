"""Listing platforms: Internshala, Unstop, Devfolio, Hack2skill.

Each platform's public listing pages are fetched politely (robots.txt checked
first) and opportunity links are picked out by URL pattern, which survives
markup changes better than CSS selectors. When a platform blocks us, disallows
the path, or renders its listings only with JavaScript (zero links found), we
skip it and, budget permitting, use a site-restricted search instead. We never
try to get around a block.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

import httpx
from bs4 import BeautifulSoup

from .. import config
from ..http import BlockedError
from ..models import RawCandidate
from .base import RunContext, SourceResult
from .tavily import BudgetExhausted

MAX_CARD_TEXT = 1200


@dataclass
class PlatformSource:
    name: str
    pages: list[str]
    link_pattern: re.Pattern  # matched against the absolute URL
    fallback_domain: str
    default_type: str | None = None

    def fetch(self, ctx: RunContext) -> SourceResult:
        res = SourceResult()
        blocked: list[str] = []
        errors: list[str] = []
        for page in self.pages[: config.HTTP_MAX_PAGES_PER_SOURCE]:
            try:
                html = ctx.fetcher.get_text(page)
            except BlockedError as exc:
                blocked.append(str(exc))
                break  # one block is enough to leave this site alone for the run
            except httpx.HTTPError as exc:
                errors.append(f"{page}: {exc}")
                continue
            res.candidates.extend(self.parse(html, page))

        res.candidates = _dedupe_by_url(res.candidates)
        if res.candidates:
            res.note = f"{len(res.candidates)} links from {len(self.pages)} pages"
            if errors:
                res.note += f"; page errors: {errors}"
            return res

        reason = blocked[0] if blocked else ("page errors: " + "; ".join(errors) if errors
                                             else "no listing links found (likely JS-rendered)")
        return self._fallback(ctx, reason, "skipped" if blocked else ("error" if errors else "skipped"))

    def parse(self, html: str, base_url: str) -> list[RawCandidate]:
        soup = BeautifulSoup(html, "html.parser")
        out: list[RawCandidate] = []
        for a in soup.find_all("a", href=True):
            url = urljoin(base_url, a["href"]).split("#")[0]
            if not self.link_pattern.search(url):
                continue
            card = _card_for(a, self.link_pattern, base_url)
            title = _clean(a.get_text(" ")) or _clean(a.get("title", "")) or _title_from_url(url)
            snippet = _clean(card.get_text(" "))[:MAX_CARD_TEXT] if card is not None else ""
            hints = {"type": self.default_type} if self.default_type else {}
            out.append(RawCandidate(url=url, title=title[:200], snippet=snippet,
                                    source=self.name, hints=hints))
        return out

    def _fallback(self, ctx: RunContext, reason: str, status: str) -> SourceResult:
        if ctx.tavily is None:
            return SourceResult(status=status, note=f"{reason}; no search fallback (no TAVILY_API_KEY)")
        if ctx.fallbacks_used >= config.TAVILY_MAX_PLATFORM_FALLBACKS:
            return SourceResult(status=status, note=f"{reason}; fallback cap reached this run")
        query = config.PLATFORM_FALLBACK_QUERIES.get(self.fallback_domain, "VLSI embedded")
        try:
            ctx.fallbacks_used += 1
            found = ctx.tavily.search(query, source=f"{self.name}(search)",
                                      include_domains=[self.fallback_domain])
        except BudgetExhausted:
            return SourceResult(status=status, note=f"{reason}; tavily budget exhausted")
        except httpx.HTTPError as exc:
            return SourceResult(status="error", note=f"{reason}; fallback search failed: {exc}")
        return SourceResult(candidates=found, status="fallback",
                            note=f"{reason}; used site-restricted search ({len(found)} results)")


def _card_for(a, pattern: re.Pattern, base_url: str):
    """The largest ancestor of `a` that contains exactly one listing link: the whole card.

    Climbing stops just before an element that would also hold a second listing (the
    list container), so card text such as stipend, location and deadline is included
    without mixing in neighbouring cards. Independent of the site's class names.
    """
    target = urljoin(base_url, a["href"]).split("#")[0]
    node = a
    for _ in range(12):
        parent = node.parent
        if parent is None or parent.name in ("body", "html", "[document]"):
            break
        links = {urljoin(base_url, x["href"]).split("#")[0] for x in parent.find_all("a", href=True)}
        listing_links = {u for u in links if pattern.search(u)}
        if listing_links - {target}:
            break
        node = parent
    return node


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


def _title_from_url(url: str) -> str:
    slug = urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1]
    return re.sub(r"[-_]+", " ", slug).strip().title()


def _dedupe_by_url(cands: list[RawCandidate]) -> list[RawCandidate]:
    seen: dict[str, RawCandidate] = {}
    for c in cands:
        prev = seen.get(c.url)
        if prev is None or len(c.snippet) > len(prev.snippet):
            seen[c.url] = c
    return list(seen.values())


def build_platform_sources() -> list[PlatformSource]:
    return [
        PlatformSource(
            name="internshala",
            pages=[
                "https://internshala.com/internships/vlsi-internship/",
                "https://internshala.com/internships/embedded-systems-internship/",
                "https://internshala.com/internships/electronics-internship-in-delhi/",
                "https://internshala.com/internships/work-from-home-embedded-systems-internships/",
            ],
            link_pattern=re.compile(r"^https?://(www\.)?internshala\.com/internship/detail/"),
            fallback_domain="internshala.com",
            default_type="internship",
        ),
        PlatformSource(
            name="unstop",
            pages=["https://unstop.com/hackathons", "https://unstop.com/competitions"],
            link_pattern=re.compile(
                r"^https?://(www\.)?unstop\.com/(hackathons|competitions|internships|events|workshops-webinars)/[a-z0-9-]+-\d+"
            ),
            fallback_domain="unstop.com",
        ),
        PlatformSource(
            name="devfolio",
            pages=["https://devfolio.co/hackathons"],
            link_pattern=re.compile(r"^https?://(?!www\.|api\.|guide\.|org\.)[a-z0-9-]+\.devfolio\.co/?$"),
            fallback_domain="devfolio.co",
            default_type="hackathon",
        ),
        PlatformSource(
            name="hack2skill",
            pages=["https://hack2skill.com/"],
            link_pattern=re.compile(r"^https?://([a-z0-9-]+\.)?hack2skill\.com/(event|hackathon)s?/[a-z0-9-]+"),
            fallback_domain="hack2skill.com",
            default_type="hackathon",
        ),
    ]
