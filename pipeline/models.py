"""Data shapes shared across the pipeline."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

LISTING_TYPES = ("internship", "hackathon", "event")
MODES = ("onsite", "remote", "hybrid")
DOMAINS = ("vlsi", "embedded", "edge_ai", "semiconductor_other")


@dataclass
class RawCandidate:
    """Something a source found that might be a relevant opportunity."""

    url: str
    title: str
    snippet: str = ""
    source: str = ""
    # Optional hints a structured source already knows (org, location, deadline...).
    hints: dict[str, Any] = field(default_factory=dict)


@dataclass
class Listing:
    """One extracted, relevant opportunity, as written to listings.json."""

    id: str
    title: str
    org: str | None
    type: str
    location: str | None
    mode: str | None
    deadline: str | None  # YYYY-MM-DD
    stipend: str | None
    link: str
    summary: str
    domain: str
    relevance: int
    source: str
    first_seen: str = ""
    last_seen: str = ""
    is_new: bool = False
    # "ai" = checked and extracted by an LLM; "keyword" = rough keyword-only match, not yet AI-checked
    checked_by: str = "ai"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Listing":
        known = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in d.items() if k in known})
