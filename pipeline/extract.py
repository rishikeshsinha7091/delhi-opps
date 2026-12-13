"""Relevance filtering and field extraction with Claude Haiku 5.5.

Candidates go to the model in small batches. Structured outputs
(`output_config.format`) guarantee the reply is JSON matching EXTRACTION_SCHEMA,
so there is no free-text parsing. Whatever the model says is still validated
here: the link and ID always come from the candidate URL, never from the model.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date
from typing import Protocol

from . import config
from .models import DOMAINS, LISTING_TYPES, MODES, Listing, RawCandidate
from .normalize import stable_id

SYSTEM_PROMPT = """You screen opportunity listings for one specific student and extract structured fields.

The student: 3rd-year B.Tech Electronics & Communication (ECE) at NSUT, Delhi. Interests in priority order:
1. VLSI (RTL design, verification/UVM, physical design, DFT, analog/mixed-signal, FPGA, EDA)
2. Embedded systems and firmware (microcontrollers, RTOS, IoT)
3. Edge AI / TinyML on hardware
4. Other semiconductor roles
They want internships for summer 2027 (also off-cycle or part-time ones open to students now), plus hackathons and events (workshops, conferences, contests) a student can attend. Location: Delhi-NCR (Delhi, Noida, Gurugram, Ghaziabad, Faridabad) is best; remote and pan-India programmes open to students are also good; onsite roles elsewhere in India (e.g. Bangalore, Hyderabad) are acceptable but less relevant.

For each candidate decide `relevant`:
- true only if it is a specific, currently open opportunity (one posting, hackathon or event) in the domains above that an undergraduate student can apply to or attend.
- false for: generic listing/search pages, news articles, blog posts, courses that are only paid training, roles needing graduated or experienced candidates (full-time, "X+ years"), software-only roles unrelated to hardware, opportunities clearly outside India that aren't remote, and anything whose deadline or event date has clearly passed relative to today's date given in the message. Put a short reason in `reject_reason`.

Extraction rules (for relevant items; for rejected ones you may leave fields null):
- Use only facts present in the candidate text. Never invent; unknown means null.
- `type`: internship, hackathon or event.
- `mode`: onsite, remote or hybrid; null if not stated.
- `location`: city/region as stated (e.g. "Noida", "Bangalore", "Pan-India", "Remote").
- `deadline`: application or registration deadline as YYYY-MM-DD. Resolve partial dates using today's date (e.g. "15 Jan" means the next 15 January). Null if not stated.
- `stipend`: as stated, e.g. "₹15,000/month", "Unpaid", or prize pool for hackathons; null if not stated.
- `summary`: one or two plain sentences, max 300 characters, on what it is and who can apply.
- `domain`: vlsi, embedded, edge_ai or semiconductor_other.
- `relevance`: 0-100 for this student. Rough guide: VLSI in Delhi-NCR or remote, open to 3rd-years for summer 2027: 85-100; embedded/edge AI in Delhi-NCR or remote: 65-85; relevant but elsewhere onsite or loosely matching: 40-65; below 40 means a weak match.
Return one result per candidate, using its candidate_index."""

_NULLABLE_STR = {"anyOf": [{"type": "string"}, {"type": "null"}]}

EXTRACTION_SCHEMA = {
    "type": "object",
    "properties": {
        "results": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "candidate_index": {"type": "integer"},
                    "relevant": {"type": "boolean"},
                    "reject_reason": _NULLABLE_STR,
                    "title": _NULLABLE_STR,
                    "org": _NULLABLE_STR,
                    "type": {"anyOf": [{"type": "string", "enum": list(LISTING_TYPES)}, {"type": "null"}]},
                    "location": _NULLABLE_STR,
                    "mode": {"anyOf": [{"type": "string", "enum": list(MODES)}, {"type": "null"}]},
                    "deadline": _NULLABLE_STR,
                    "stipend": _NULLABLE_STR,
                    "summary": _NULLABLE_STR,
                    "domain": {"anyOf": [{"type": "string", "enum": list(DOMAINS)}, {"type": "null"}]},
                    "relevance": {"type": "integer"},
                },
                "required": ["candidate_index", "relevant", "reject_reason", "title", "org", "type",
                             "location", "mode", "deadline", "stipend", "summary", "domain", "relevance"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["results"],
    "additionalProperties": False,
}

# Haiku 5.5 list prices (USD per million tokens), for the run log's cost estimate.
PRICE_IN, PRICE_OUT = 0.10, 0.50


@dataclass
class Usage:
    requests: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0

    @property
    def est_cost_usd(self) -> float:
        return round(
            (self.input_tokens + 1.25 * self.cache_write_tokens + 0.1 * self.cache_read_tokens) / 1e6 * PRICE_IN
            + self.output_tokens / 1e6 * PRICE_OUT, 5)

    def to_dict(self) -> dict:
        return {**self.__dict__, "est_cost_usd": self.est_cost_usd}


@dataclass
class ExtractResult:
    listings: list[Listing] = field(default_factory=list)
    processed_ids: dict[str, bool] = field(default_factory=dict)  # id -> relevant?
    errors: list[str] = field(default_factory=list)
    usage: Usage = field(default_factory=Usage)


class Extractor(Protocol):
    def extract(self, cands: list[RawCandidate], today: date) -> ExtractResult: ...


def render_batch(cands: list[RawCandidate], today: date) -> str:
    lines = [f"Today's date: {today.isoformat()}", "", "Candidates:"]
    for i, c in enumerate(cands):
        item = {"candidate_index": i, "url": c.url, "title": c.title,
                "text": (c.snippet or "")[: config.LLM_TEXT_CHARS], "source": c.source}
        if c.hints:
            item["known"] = c.hints
        lines.append(json.dumps(item, ensure_ascii=False))
    return "\n".join(lines)


def to_listing(c: RawCandidate, r: dict) -> Listing | None:
    """Validate one model result against its candidate. None if unusable or not relevant."""
    if not r.get("relevant"):
        return None
    ltype = r.get("type") or c.hints.get("type")
    if ltype not in LISTING_TYPES:
        return None
    deadline = r.get("deadline")
    try:
        deadline = date.fromisoformat(deadline).isoformat() if deadline else None
    except (TypeError, ValueError):
        deadline = None
    mode = r.get("mode") if r.get("mode") in MODES else None
    domain = r.get("domain") if r.get("domain") in DOMAINS else "semiconductor_other"
    relevance = max(0, min(100, int(r.get("relevance") or 0)))
    if relevance < config.MIN_RELEVANCE:
        return None
    return Listing(
        id=stable_id(c.url),
        title=(r.get("title") or c.title or "Untitled")[:200],
        org=r.get("org") or c.hints.get("org"),
        type=ltype,
        location=r.get("location"),
        mode=mode,
        deadline=deadline,
        stipend=r.get("stipend"),
        link=c.url,
        summary=(r.get("summary") or "")[:300],
        domain=domain,
        relevance=relevance,
        source=c.source,
    )


class ClaudeExtractor:
    def __init__(self, client=None):
        import anthropic

        self._anthropic = anthropic
        self.client = client or anthropic.Anthropic(max_retries=2)

    def extract(self, cands: list[RawCandidate], today: date) -> ExtractResult:
        out = ExtractResult()
        for start in range(0, len(cands), config.LLM_BATCH_SIZE):
            batch = cands[start: start + config.LLM_BATCH_SIZE]
            try:
                self._run_batch(batch, today, out)
            except self._anthropic.AuthenticationError as exc:
                out.errors.append(f"authentication failed, stopping LLM step: {exc}")
                break
            except self._anthropic.APIError as exc:
                # Rate limits, overload, connection problems: skip this batch, retry next run.
                out.errors.append(f"batch {start // config.LLM_BATCH_SIZE}: {type(exc).__name__}: {exc}")
        return out

    def _run_batch(self, batch: list[RawCandidate], today: date, out: ExtractResult) -> None:
        resp = self.client.messages.create(
            model=config.MODEL,
            max_tokens=8000,
            # Stable system prompt first; caching applies once it exceeds the model's minimum prefix.
            system=[{"type": "text", "text": SYSTEM_PROMPT, "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": render_batch(batch, today)}],
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": EXTRACTION_SCHEMA}},
        )
        u = resp.usage
        out.usage.requests += 1
        out.usage.input_tokens += u.input_tokens or 0
        out.usage.output_tokens += u.output_tokens or 0
        out.usage.cache_read_tokens += getattr(u, "cache_read_input_tokens", 0) or 0
        out.usage.cache_write_tokens += getattr(u, "cache_creation_input_tokens", 0) or 0

        if resp.stop_reason != "end_turn":
            # refusal / max_tokens: nothing trustworthy to read; leave uncached so it is retried.
            out.errors.append(f"batch stopped with stop_reason={resp.stop_reason}; {len(batch)} items deferred")
            return
        text = next((b.text for b in resp.content if b.type == "text"), "")
        apply_results(batch, json.loads(text).get("results", []), out)


def apply_results(batch: list[RawCandidate], results: list[dict], out: ExtractResult) -> None:
    for r in results:
        idx = r.get("candidate_index")
        if not isinstance(idx, int) or not 0 <= idx < len(batch):
            continue
        c = batch[idx]
        listing = to_listing(c, r)
        out.processed_ids[stable_id(c.url)] = listing is not None
        if listing:
            out.listings.append(listing)


class KeywordExtractor:
    """Offline stand-in for --dry-run: no network, no cost, rough results."""

    def extract(self, cands: list[RawCandidate], today: date) -> ExtractResult:
        from .prefilter import keyword_score

        out = ExtractResult()
        results = []
        for i, c in enumerate(cands):
            text = f"{c.title} {c.snippet}".lower()
            ltype = c.hints.get("type") or ("hackathon" if "hackathon" in text else
                                             "event" if any(w in text for w in ("workshop", "conference", "summit")) else
                                             "internship")
            score = keyword_score(c)
            results.append({
                "candidate_index": i, "relevant": score > 0, "title": c.title, "org": c.hints.get("org"),
                "type": ltype, "location": None, "mode": "remote" if "remote" in text or "work from home" in text else None,
                "deadline": None, "stipend": None, "summary": c.snippet[:300],
                "domain": "vlsi" if score >= 3 else "embedded", "relevance": min(100, 40 + 10 * score),
            })
        apply_results(cands, results, out)
        return out
