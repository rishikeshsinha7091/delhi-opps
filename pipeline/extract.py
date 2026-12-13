"""Relevance filtering and field extraction with an LLM.

Two backends share one prompt, one JSON schema and one validator:
- GitHubModelsExtractor (default, free): GitHub Models via the workflow's own
  GITHUB_TOKEN, no extra account or key.
- ClaudeExtractor (optional upgrade): Claude Haiku 5.5, used when an
  ANTHROPIC_API_KEY is set.

Candidates go to the model in small batches. Structured outputs guarantee the
reply is JSON matching EXTRACTION_SCHEMA, so there is no free-text parsing.
Whatever the model says is still validated here: the link and ID always come
from the candidate URL, never from the model.
"""
from __future__ import annotations

import json
import time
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
    provider: str = ""
    model: str = ""
    requests: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    price_in: float = 0.0  # USD per million tokens; 0 for free providers
    price_out: float = 0.0

    @property
    def est_cost_usd(self) -> float:
        return round(
            (self.input_tokens + 1.25 * self.cache_write_tokens + 0.1 * self.cache_read_tokens) / 1e6 * self.price_in
            + self.output_tokens / 1e6 * self.price_out, 5)

    def to_dict(self) -> dict:
        d = {k: v for k, v in self.__dict__.items() if not k.startswith("price_")}
        return {**d, "est_cost_usd": self.est_cost_usd}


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
        out = ExtractResult(usage=Usage(provider="anthropic", model=config.MODEL,
                                        price_in=PRICE_IN, price_out=PRICE_OUT))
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


class GitHubModelsExtractor:
    """Free extraction through GitHub Models (OpenAI-compatible chat completions).

    In GitHub Actions the workflow's own GITHUB_TOKEN works as the key, as long as
    the workflow grants `permissions: models: read`. The free tier is rate limited
    (per minute and per day), so requests are spaced out and a rate-limit reply
    stops the step for this run: the remaining items stay uncached and are retried
    on the next run.
    """

    def __init__(self, token: str, model: str | None = None, client=None,
                 min_interval: float | None = None, sleep=time.sleep):
        import httpx

        self._httpx = httpx
        self.token = token
        self.model = model or config.GITHUB_MODEL
        self.client = client or httpx.Client(timeout=90)
        self.min_interval = config.GITHUB_MODELS_MIN_INTERVAL_S if min_interval is None else min_interval
        self._sleep = sleep
        self.api_version: str | None = None  # settled by the first request that gets a JSON reply

    def _headers(self, version: str) -> dict:
        h = {"Authorization": f"Bearer {self.token}", "Accept": "application/vnd.github+json"}
        if version:
            h["X-GitHub-Api-Version"] = version
        return h

    def _post(self, body: dict):
        """POST once; on the first call, try each configured API version until one gives JSON."""
        versions = [self.api_version] if self.api_version is not None else config.GITHUB_MODELS_API_VERSIONS
        resp = None
        for i, version in enumerate(versions):
            if i:
                self._sleep(self.min_interval)
            resp = self.client.post(config.GITHUB_MODELS_URL, headers=self._headers(version), json=body)
            if resp.status_code in (401, 403, 429) or _is_json(resp):
                if self.api_version is None and _is_json(resp) and resp.status_code < 400:
                    self.api_version = version
                return resp
        return resp

    def extract(self, cands: list[RawCandidate], today: date) -> ExtractResult:
        out = ExtractResult(usage=Usage(provider="github-models", model=self.model))
        for n, start in enumerate(range(0, len(cands), config.LLM_BATCH_SIZE)):
            batch = cands[start: start + config.LLM_BATCH_SIZE]
            if n:
                self._sleep(self.min_interval)
            try:
                resp = self._post(self._body(batch, today))
            except self._httpx.HTTPError as exc:
                out.errors.append(f"batch {n}: {type(exc).__name__}: {exc}")
                continue
            if resp.status_code in (401, 403):
                out.errors.append(
                    f"authentication failed, stopping LLM step: HTTP {resp.status_code} "
                    f"(does the workflow have `permissions: models: read`?) {resp.text[:200]}")
                break
            if resp.status_code == 429:
                left = len(cands) - start
                out.errors.append(f"rate limited by GitHub Models; {left} items deferred to next run: {resp.text[:200]}")
                break
            if resp.status_code >= 400:
                out.errors.append(f"batch {n}: HTTP {resp.status_code}: {resp.text[:300]}")
                continue
            try:
                data = resp.json() if resp.status_code == 200 else None
            except ValueError:
                data = None
            if not isinstance(data, dict):
                # Redirects, empty bodies, HTML pages: the endpoint itself is wrong or changed.
                # Every batch would fail the same way, so stop and record what came back.
                out.errors.append(
                    f"unexpected reply from GitHub Models, stopping LLM step: HTTP {resp.status_code}, "
                    f"content-type={resp.headers.get('content-type')!r}, "
                    f"location={resp.headers.get('location')!r}, body={resp.text[:300]!r}")
                break
            self._read(batch, data, out, n)
        return out

    def _body(self, batch: list[RawCandidate], today: date) -> dict:
        return {
            "model": self.model,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": render_batch(batch, today)},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "extraction", "strict": True, "schema": EXTRACTION_SCHEMA},
            },
            "temperature": 0,
            "max_tokens": 3000,
        }

    def _read(self, batch: list[RawCandidate], data: dict, out: ExtractResult, n: int) -> None:
        u = data.get("usage") or {}
        out.usage.requests += 1
        out.usage.input_tokens += u.get("prompt_tokens") or 0
        out.usage.output_tokens += u.get("completion_tokens") or 0
        try:
            choice = data["choices"][0]
            message = choice["message"]
        except (KeyError, IndexError, TypeError):
            out.errors.append(f"batch {n}: unexpected response shape")
            return
        if message.get("refusal") or choice.get("finish_reason") not in ("stop", None):
            out.errors.append(f"batch {n}: finish_reason={choice.get('finish_reason')}; "
                              f"{len(batch)} items deferred")
            return
        try:
            results = json.loads(message.get("content") or "").get("results", [])
        except (json.JSONDecodeError, AttributeError):
            out.errors.append(f"batch {n}: reply was not valid JSON; {len(batch)} items deferred")
            return
        apply_results(batch, results, out)


def _is_json(resp) -> bool:
    try:
        return isinstance(resp.json(), dict)
    except ValueError:
        return False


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
