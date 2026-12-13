"""Free keyword prefilter and prioritisation, run before any paid LLM call."""
from __future__ import annotations

import re

from . import config
from .models import RawCandidate

_VLSI_TERMS = {"vlsi", "rtl", "verilog", "systemverilog", "asic", "fpga", "dft", "physical design",
               "analog", "mixed signal", "mixed-signal", "uvm", "semiconductor", "tapeout", "silicon"}


def _pattern(words: list[str]) -> re.Pattern:
    alts = sorted((re.escape(w) for w in words), key=len, reverse=True)
    return re.compile(r"(?<![a-z0-9])(" + "|".join(alts) + r")(?![a-z0-9])", re.IGNORECASE)


_INCLUDE = _pattern(config.INCLUDE_KEYWORDS)
_EXCLUDE = _pattern(config.EXCLUDE_KEYWORDS)


def keyword_score(c: RawCandidate) -> int:
    hits = {m.group(1).lower() for m in _INCLUDE.finditer(f"{c.title} {c.snippet}")}
    return sum(3 if h in _VLSI_TERMS else 1 for h in hits)


def passes(c: RawCandidate) -> bool:
    if _EXCLUDE.search(c.title):
        return False
    # Structured sources (platform category pages, career sites) are already on-topic.
    if c.source.startswith("careers:") or c.source in ("internshala",):
        return True
    return keyword_score(c) > 0


def prioritise(cands: list[RawCandidate]) -> list[RawCandidate]:
    """Most promising first, so the per-run LLM cap drops the weakest candidates."""
    def key(c: RawCandidate):
        from_search = c.source == "tavily" or c.source.endswith("(search)")
        return (1 if from_search else 0, -keyword_score(c))
    return sorted(cands, key=key)
