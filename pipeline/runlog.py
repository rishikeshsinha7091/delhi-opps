"""Per-run log: what each source did, counts at each stage, LLM usage, errors."""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .store import write_json_atomic


@dataclass
class SourceLog:
    name: str
    status: str
    found: int
    note: str
    duration_s: float


@dataclass
class RunLog:
    run_id: str
    run_number: int
    started_at: str
    dry_run: bool = False
    finished_at: str = ""
    duration_s: float = 0.0
    sources: list[SourceLog] = field(default_factory=list)
    counts: dict[str, int] = field(default_factory=dict)
    llm: dict[str, Any] = field(default_factory=dict)
    merge: dict[str, int] = field(default_factory=dict)
    http_requests: int = 0
    tavily_searches: int = 0
    errors: list[str] = field(default_factory=list)
    outcome: str = "ok"  # ok | degraded | failed
    _t0: float = field(default_factory=time.monotonic, repr=False)

    def finish(self, finished_at: str) -> None:
        self.finished_at = finished_at
        self.duration_s = round(time.monotonic() - self._t0, 1)

    def to_dict(self) -> dict[str, Any]:
        d = {k: v for k, v in self.__dict__.items() if not k.startswith("_")}
        d["sources"] = [s.__dict__ for s in self.sources]
        return d


def read_last_run_number(latest_path: Path) -> int:
    try:
        return int(json.loads(latest_path.read_text(encoding="utf-8")).get("run_number", 0))
    except (FileNotFoundError, ValueError, json.JSONDecodeError):
        return 0


def save(log: RunLog, latest_path: Path, history_path: Path, keep: int) -> None:
    record = log.to_dict()
    write_json_atomic(latest_path, record)
    lines = history_path.read_text(encoding="utf-8").splitlines() if history_path.exists() else []
    lines.append(json.dumps(record, ensure_ascii=False))
    history_path.parent.mkdir(parents=True, exist_ok=True)
    history_path.write_text("\n".join(lines[-keep:]) + "\n", encoding="utf-8")
