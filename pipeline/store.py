"""Cross-run state: dedupe, first_seen/last_seen, "new" flag, expiry, persistence."""
from __future__ import annotations

import json
import os
import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

from .models import Listing

IST = timezone(timedelta(hours=5, minutes=30))

# Items without a deadline are dropped once not seen again for this long.
NO_DEADLINE_MAX_UNSEEN_DAYS = 21
# Items with a future deadline are still dropped if the source stopped showing them for this long.
WITH_DEADLINE_MAX_UNSEEN_DAYS = 45


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def parse_iso(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def today_ist(now: datetime) -> date:
    return now.astimezone(IST).date()


def parse_deadline(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def is_expired(item: Listing, now: datetime) -> bool:
    """True if the item should no longer be shown."""
    deadline = parse_deadline(item.deadline)
    if deadline is not None and deadline < today_ist(now):
        return True
    if not item.last_seen:
        return False
    unseen = now - parse_iso(item.last_seen)
    limit = WITH_DEADLINE_MAX_UNSEEN_DAYS if deadline else NO_DEADLINE_MAX_UNSEEN_DAYS
    return unseen > timedelta(days=limit)


def merge(
    previous: Iterable[Listing],
    fresh: Iterable[Listing],
    seen_ids: Iterable[str],
    now: datetime,
) -> tuple[list[Listing], dict[str, int]]:
    """Combine last run's listings with this run's results.

    previous:  listings from the last listings.json
    fresh:     listings extracted by the LLM this run (new or changed content)
    seen_ids:  every candidate ID a source returned this run, including ones
               skipped by the extract cache because their content was unchanged
    """
    stamp = iso(now)
    by_id: dict[str, Listing] = {}
    for item in previous:
        item.is_new = False
        by_id[item.id] = item

    seen = set(seen_ids)
    stats = {"new": 0, "updated": 0, "seen_again": 0, "expired": 0}

    for item in fresh:
        old = by_id.get(item.id)
        if old is None:
            item.first_seen = stamp
            item.is_new = True
            stats["new"] += 1
        else:
            item.first_seen = old.first_seen or stamp
            item.is_new = False
            stats["updated"] += 1
        item.last_seen = stamp
        by_id[item.id] = item
        seen.discard(item.id)

    for sid in seen:
        if sid in by_id:
            by_id[sid].last_seen = stamp
            stats["seen_again"] += 1

    kept: list[Listing] = []
    for item in by_id.values():
        if is_expired(item, now):
            stats["expired"] += 1
        else:
            kept.append(item)

    kept.sort(key=_sort_key)
    return kept, stats


def _sort_key(item: Listing) -> tuple:
    deadline = parse_deadline(item.deadline)
    unverified = item.checked_by != "ai"  # AI-checked listings first, then keyword-only matches
    return (unverified, -int(item.relevance or 0), deadline or date.max, item.title.lower())


# ---------- persistence ----------

def load_listings(path: Path) -> list[Listing]:
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    return [Listing.from_dict(d) for d in data.get("items", [])]


def write_listings(path: Path, items: list[Listing], now: datetime, run_id: str) -> None:
    payload = {
        "schema_version": 1,
        "generated_at": iso(now),
        "run_id": run_id,
        "count": len(items),
        "new_count": sum(1 for i in items if i.is_new),
        "items": [i.to_dict() for i in items],
    }
    write_json_atomic(path, payload)


def load_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return default


def write_json_atomic(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
