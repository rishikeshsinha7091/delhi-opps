"""Semiconductor company career sites, reached through site-restricted search.

Most of these sites are JavaScript single-page apps (Workday, Eightfold,
Phenom) and many disallow crawlers, so we don't scrape them. Instead, a few
companies per run (rotated) get a search restricted to their careers domains.
"""
from __future__ import annotations

import httpx

from .. import config
from .base import RunContext, SourceResult, rotate
from .tavily import BudgetExhausted


class CareersSource:
    name = "careers"

    def fetch(self, ctx: RunContext) -> SourceResult:
        if ctx.tavily is None:
            return SourceResult(status="skipped", note="TAVILY_API_KEY not set")
        companies = rotate(list(config.CAREER_SITES), ctx.run_number,
                           config.TAVILY_CAREER_COMPANIES_PER_RUN)
        res = SourceResult()
        errors = []
        for company in companies:
            try:
                res.candidates.extend(ctx.tavily.search(
                    config.CAREER_QUERY.format(company=company),
                    source=f"careers:{company}",
                    include_domains=config.CAREER_SITES[company],
                    hints={"org": company, "type": "internship"},
                ))
            except BudgetExhausted:
                break
            except httpx.HTTPError as exc:
                errors.append(f"{company}: {exc}")
        res.note = f"companies this run: {companies}" + (f"; errors: {errors}" if errors else "")
        if errors and not res.candidates:
            res.status = "error"
        return res
