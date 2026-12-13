"""Source interface and the per-run context sources share."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from ..http import PoliteFetcher
from ..models import RawCandidate
from .tavily import TavilyClient


@dataclass
class SourceResult:
    candidates: list[RawCandidate] = field(default_factory=list)
    status: str = "ok"  # ok | skipped | fallback | error
    note: str = ""


@dataclass
class RunContext:
    fetcher: PoliteFetcher
    tavily: TavilyClient | None
    run_number: int
    fallbacks_used: int = 0


class Source(Protocol):
    name: str

    def fetch(self, ctx: RunContext) -> SourceResult: ...


def rotate(items: list, run_number: int, k: int) -> list:
    """Take k items starting at a window that advances every run."""
    if not items or k <= 0:
        return []
    start = (run_number * k) % len(items)
    return [items[(start + i) % len(items)] for i in range(min(k, len(items)))]
