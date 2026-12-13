"""Tavily web search: the main recall engine, plus site-restricted fallback searches."""
from __future__ import annotations

import httpx

from .. import config
from ..models import RawCandidate

TAVILY_URL = "https://api.tavily.com/search"


class BudgetExhausted(Exception):
    pass


class TavilyClient:
    """Thin REST client with a hard per-run search budget."""

    def __init__(self, api_key: str, budget: int, client: httpx.Client | None = None):
        self.api_key = api_key
        self.budget = budget
        self.used = 0
        self.client = client or httpx.Client(timeout=30)

    @property
    def remaining(self) -> int:
        return max(0, self.budget - self.used)

    def search(self, query: str, source: str, include_domains: list[str] | None = None,
               hints: dict | None = None) -> list[RawCandidate]:
        if self.remaining <= 0:
            raise BudgetExhausted(f"tavily budget of {self.budget} used up")
        self.used += 1
        body = {
            "query": query,
            "search_depth": "basic",
            "max_results": config.TAVILY_MAX_RESULTS,
            "include_answer": False,
        }
        if include_domains:
            body["include_domains"] = include_domains
        resp = self.client.post(
            TAVILY_URL, json=body, headers={"Authorization": f"Bearer {self.api_key}"}
        )
        resp.raise_for_status()
        out = []
        for r in resp.json().get("results", []):
            url = (r.get("url") or "").strip()
            if not url:
                continue
            out.append(RawCandidate(
                url=url,
                title=(r.get("title") or "").strip(),
                snippet=(r.get("content") or "").strip(),
                source=source,
                hints=dict(hints or {}),
            ))
        return out

    def close(self) -> None:
        self.client.close()


class SearchSource:
    """General keyword searches, rotated through config.SEARCH_QUERIES."""

    name = "tavily"

    def fetch(self, ctx):
        from .base import SourceResult, rotate

        if ctx.tavily is None:
            return SourceResult(status="skipped", note="TAVILY_API_KEY not set")
        queries = rotate(config.SEARCH_QUERIES, ctx.run_number, ctx.tavily.remaining)
        res = SourceResult()
        errors = []
        for q in queries:
            try:
                res.candidates.extend(ctx.tavily.search(q, source=self.name))
            except BudgetExhausted:
                break
            except httpx.HTTPError as exc:
                errors.append(f"{q!r}: {exc}")
        res.note = f"{len(queries)} queries" + (f"; errors: {errors}" if errors else "")
        if errors and not res.candidates:
            res.status = "error"
        return res
