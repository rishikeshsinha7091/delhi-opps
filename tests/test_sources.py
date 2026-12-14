import json
import re
from pathlib import Path

import httpx

from pipeline.http import PoliteFetcher
from pipeline.sources.base import RunContext, rotate
from pipeline.sources.careers import CareersSource
from pipeline.sources.platforms import PlatformSource
from pipeline.sources.tavily import SearchSource, TavilyClient

FIXTURES = Path(__file__).parent / "fixtures"


def fetcher(routes):
    def handler(req):
        status, body = routes.get(str(req.url), (404, ""))
        return httpx.Response(status, text=body)
    return PoliteFetcher(client=httpx.Client(transport=httpx.MockTransport(handler)),
                         min_interval=0, sleep=lambda s: None)


def tavily(budget, calls):
    def handler(req):
        body = json.loads(req.content)
        calls.append(body)
        n = len(calls)
        return httpx.Response(200, json={"results": [
            {"url": f"https://example.com/r{n}", "title": f"Result {n}", "content": "VLSI intern"}
        ]})
    return TavilyClient("k", budget, client=httpx.Client(transport=httpx.MockTransport(handler)))


INTERNSHALA = PlatformSource(
    name="internshala",
    pages=["https://internshala.com/internships/vlsi-internship/"],
    link_pattern=re.compile(r"^https?://(www\.)?internshala\.com/internship/detail/"),
    fallback_domain="internshala.com",
    default_type="internship",
)


def test_platform_parses_listing_links_only():
    html = (FIXTURES / "internshala_listing.html").read_text()
    f = fetcher({"https://internshala.com/internships/vlsi-internship/": (200, html)})
    res = INTERNSHALA.fetch(RunContext(fetcher=f, tavily=None, run_number=0))
    assert res.status == "ok"
    titles = sorted(c.title for c in res.candidates)
    assert titles == ["Embedded Firmware", "VLSI Design"]
    vlsi = next(c for c in res.candidates if c.title == "VLSI Design")
    assert "Acme Semiconductors" in vlsi.snippet and "Noida" in vlsi.snippet
    assert vlsi.hints == {"type": "internship"}


def test_platform_blocked_by_robots_uses_search_fallback():
    f = fetcher({"https://internshala.com/robots.txt": (200, "User-agent: *\nDisallow: /internships/\n")})
    calls = []
    ctx = RunContext(fetcher=f, tavily=tavily(8, calls), run_number=0)
    res = INTERNSHALA.fetch(ctx)
    assert res.status == "fallback"
    assert "robots.txt disallows" in res.note
    assert calls[0]["include_domains"] == ["internshala.com"]
    assert res.candidates[0].source == "internshala(search)"
    assert ctx.fallbacks_used == 1


def test_platform_js_only_page_falls_back_and_respects_cap():
    f = fetcher({"https://internshala.com/internships/vlsi-internship/": (200, "<div id=root></div>")})
    calls = []
    ctx = RunContext(fetcher=f, tavily=tavily(8, calls), run_number=0, fallbacks_used=2)
    res = INTERNSHALA.fetch(ctx)
    assert res.status == "skipped" and "fallback cap" in res.note
    assert calls == []


def test_platform_blocked_without_tavily_is_skipped_not_error():
    f = fetcher({"https://internshala.com/internships/vlsi-internship/": (403, "")})
    res = INTERNSHALA.fetch(RunContext(fetcher=f, tavily=None, run_number=0))
    assert res.status == "skipped" and res.candidates == []


def test_rotate_advances_and_wraps():
    items = list("abcde")
    assert rotate(items, 0, 2) == ["a", "b"]
    assert rotate(items, 1, 2) == ["c", "d"]
    assert rotate(items, 2, 2) == ["e", "a"]
    assert rotate(items, 0, 9) == items
    assert rotate([], 3, 2) == [] and rotate(items, 1, 0) == []


def test_search_uses_remaining_budget_only():
    calls = []
    t = tavily(5, calls)
    ctx = RunContext(fetcher=fetcher({}), tavily=t, run_number=0)
    CareersSource().fetch(ctx)  # 2 searches
    res = SearchSource().fetch(ctx)  # gets the remaining 3
    assert len(calls) == 5 and t.remaining == 0
    assert len(res.candidates) == 3


def test_careers_restricts_domains_and_sets_org_hint():
    calls = []
    ctx = RunContext(fetcher=fetcher({}), tavily=tavily(8, calls), run_number=0)
    res = CareersSource().fetch(ctx)
    assert calls[0]["include_domains"] == ["jobs.intel.com", "intel.wd1.myworkdayjobs.com"]
    assert res.candidates[0].hints["org"] == "Intel"
    assert res.candidates[0].source == "careers:Intel"


def test_sources_skip_cleanly_without_tavily_key():
    ctx = RunContext(fetcher=fetcher({}), tavily=None, run_number=0)
    assert SearchSource().fetch(ctx).status == "skipped"
    assert CareersSource().fetch(ctx).status == "skipped"


def test_card_text_includes_details_but_not_neighbours():
    html = (FIXTURES / "nested_cards.html").read_text()
    cands = {c.title: c for c in INTERNSHALA.parse(html, "https://internshala.com/internships/vlsi-internship/")}
    vlsi = cands["VLSI Intern"].snippet
    assert "₹12,000" in vlsi and "20 Jan" in vlsi and "Noida" in vlsi
    assert "Embedded" not in vlsi and "₹8,000" not in vlsi
