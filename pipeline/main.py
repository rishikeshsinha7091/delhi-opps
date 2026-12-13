"""Run the pipeline once: collect → prefilter → extract → merge → write.

    python -m pipeline.main              # real run (GITHUB_TOKEN or ANTHROPIC_API_KEY; TAVILY_API_KEY recommended)
    python -m pipeline.main --dry-run    # offline: fixture candidates, keyword extractor, writes to data-dryrun/
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import traceback
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import config, prefilter, runlog
from .extract import ClaudeExtractor, ExtractResult, Extractor, GitHubModelsExtractor, KeywordExtractor
from .http import PoliteFetcher
from .models import RawCandidate
from .normalize import content_hash, stable_id
from .sources.base import RunContext, SourceResult
from .sources.careers import CareersSource
from .sources.platforms import build_platform_sources
from .sources.tavily import SearchSource, TavilyClient
from .store import iso, load_json, load_listings, merge, parse_iso, today_ist, write_json_atomic, write_listings


def load_dotenv(path: Path) -> None:
    """Minimal .env support for local runs; real environment variables win."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, _, value = line.partition("=")
            if value.strip():
                os.environ.setdefault(key.strip(), value.strip())


def default_sources() -> list:
    # Order matters for the Tavily budget: platform fallbacks and careers first,
    # general search uses whatever is left.
    return [*build_platform_sources(), CareersSource(), SearchSource()]


def collect(sources, ctx: RunContext, log: runlog.RunLog) -> list[RawCandidate]:
    found: list[RawCandidate] = []
    for src in sources:
        t0 = time.monotonic()
        try:
            res: SourceResult = src.fetch(ctx)
        except Exception as exc:  # one broken source must never break the run
            res = SourceResult(status="error", note=f"{type(exc).__name__}: {exc}")
            log.errors.append(f"source {src.name} crashed: {traceback.format_exc(limit=3)}")
        log.sources.append(runlog.SourceLog(src.name, res.status, len(res.candidates), res.note,
                                            round(time.monotonic() - t0, 1)))
        found.extend(res.candidates)
    return found


def unique_by_id(cands: list[RawCandidate], log: runlog.RunLog) -> dict[str, RawCandidate]:
    out: dict[str, RawCandidate] = {}
    for c in cands:
        try:
            cid = stable_id(c.url)
        except ValueError:
            log.errors.append(f"bad url from {c.source}: {c.url!r}")
            continue
        prev = out.get(cid)
        # Prefer the richer record (structured sources usually carry hints).
        if prev is None or (len(c.snippet) + 50 * len(c.hints)) > (len(prev.snippet) + 50 * len(prev.hints)):
            out[cid] = c
    return out


def run(data_dir: Path, sources, extractor: Extractor, tavily: TavilyClient | None,
        fetcher: PoliteFetcher, now: datetime | None = None, dry_run: bool = False) -> runlog.RunLog:
    now = now or datetime.now(timezone.utc)
    listings_path = data_dir / "listings.json"
    cache_path = data_dir / "extract_cache.json"
    latest_path = data_dir / "runs" / "latest.json"
    history_path = data_dir / "runs" / "history.jsonl"

    run_number = runlog.read_last_run_number(latest_path) + 1
    log = runlog.RunLog(run_id=now.strftime("%Y%m%dT%H%M%SZ"), run_number=run_number,
                        started_at=iso(now), dry_run=dry_run)

    previous = load_listings(listings_path)
    cache: dict[str, dict] = load_json(cache_path, {})

    ctx = RunContext(fetcher=fetcher, tavily=tavily, run_number=run_number)
    raw = collect(sources, ctx, log)
    by_id = unique_by_id(raw, log)

    passed = {cid: c for cid, c in by_id.items() if prefilter.passes(c)}
    todo, cache_hits = [], 0
    for cid, c in passed.items():
        h = content_hash(c.title, c.snippet)
        entry = cache.get(cid)
        if entry and entry.get("hash") == h:
            cache_hits += 1
            entry["last_seen"] = iso(now)
        else:
            todo.append(c)
    todo = prefilter.prioritise(todo)
    send, deferred = todo[: config.LLM_MAX_CANDIDATES_PER_RUN], todo[config.LLM_MAX_CANDIDATES_PER_RUN:]

    result = None
    if send:
        try:
            result = extractor.extract(send, today_ist(now))
        except Exception as exc:  # a broken LLM step must not lose the run log
            result = ExtractResult(errors=[f"extractor crashed: {type(exc).__name__}: {exc}"])
            log.errors.append(traceback.format_exc(limit=4))
    fresh = result.listings if result else []
    if result:
        for c in send:
            cid = stable_id(c.url)
            if cid in result.processed_ids:
                cache[cid] = {"hash": content_hash(c.title, c.snippet),
                              "relevant": result.processed_ids[cid], "last_seen": iso(now)}
        log.llm = {**result.usage.to_dict(), "errors": result.errors}
        log.errors.extend(f"llm: {e}" for e in result.errors)

    items, merge_stats = merge(previous, fresh, by_id.keys(), now)

    cutoff = now - timedelta(days=config.EXTRACT_CACHE_TTL_DAYS)
    cache = {k: v for k, v in cache.items() if parse_iso(v["last_seen"]) >= cutoff}

    log.counts = {
        "candidates_raw": len(raw),
        "unique": len(by_id),
        "after_prefilter": len(passed),
        "cache_skipped": cache_hits,
        "sent_to_llm": len(send),
        "deferred_by_cap": len(deferred),
        "extracted_relevant": len(fresh),
        "published": len(items),
    }
    log.merge = merge_stats
    log.http_requests = fetcher.requests_made
    log.tavily_searches = tavily.used if tavily else 0

    statuses = [s.status for s in log.sources]
    llm_fatal = bool(result and any("authentication" in e for e in result.errors))
    if llm_fatal or (statuses and all(s == "error" for s in statuses)):
        log.outcome = "failed"
    elif log.errors or any(s in ("error", "skipped") for s in statuses):
        log.outcome = "degraded"

    if log.outcome != "failed":
        write_listings(listings_path, items, now, log.run_id)
        write_json_atomic(cache_path, dict(sorted(cache.items())))
    log.finish(iso(datetime.now(timezone.utc)) if not dry_run else iso(now))
    runlog.save(log, latest_path, history_path, config.RUN_HISTORY_KEEP)
    return log


# ---------- dry run ----------

class FixtureSource:
    def __init__(self, name: str, candidates: list[RawCandidate]):
        self.name, self._c = name, candidates

    def fetch(self, ctx):
        return SourceResult(candidates=list(self._c), note="fixture")


class BrokenSource:
    name = "broken-demo"

    def fetch(self, ctx):
        raise RuntimeError("simulated source failure (dry run)")


def dry_run_sources() -> list:
    path = config.ROOT / "tests" / "fixtures" / "dry_run_candidates.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    by_source: dict[str, list[RawCandidate]] = {}
    for d in data:
        by_source.setdefault(d["source"], []).append(RawCandidate(**d))
    return [FixtureSource(n, c) for n, c in by_source.items()] + [BrokenSource()]


def choose_extractor() -> Extractor | None:
    """Claude if a paid key is configured, else free GitHub Models, else nothing."""
    if os.environ.get("ANTHROPIC_API_KEY"):
        return ClaudeExtractor()
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        return GitHubModelsExtractor(token)
    return None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true", help="offline run with fixtures and no API calls")
    ap.add_argument("--data-dir", type=Path, help="output directory (default: data/, or data-dryrun/ with --dry-run)")
    args = ap.parse_args(argv)

    load_dotenv(config.ROOT / ".env")
    fetcher = PoliteFetcher()
    tavily = None
    try:
        if args.dry_run:
            data_dir = args.data_dir or config.ROOT / "data-dryrun"
            log = run(data_dir, dry_run_sources(), KeywordExtractor(), None, fetcher, dry_run=True)
        else:
            extractor = choose_extractor()
            if extractor is None:
                print("ERROR: no LLM credentials. In GitHub Actions GITHUB_TOKEN is provided automatically "
                      "(free GitHub Models); locally set GITHUB_TOKEN or ANTHROPIC_API_KEY in .env.",
                      file=sys.stderr)
                return 2
            key = os.environ.get("TAVILY_API_KEY")
            tavily = TavilyClient(key, config.TAVILY_BUDGET_PER_RUN) if key else None
            data_dir = args.data_dir or config.DATA_DIR
            log = run(data_dir, default_sources(), extractor, tavily, fetcher)
    finally:
        fetcher.close()
        if tavily:
            tavily.close()

    print(json.dumps({k: log.to_dict()[k] for k in ("run_id", "outcome", "counts", "merge", "llm")},
                     indent=2, ensure_ascii=False))
    for s in log.sources:
        print(f"  {s.name:<22} {s.status:<9} {s.found:>4}  {s.note[:110]}")
    return 1 if log.outcome == "failed" else 0


if __name__ == "__main__":
    sys.exit(main())
