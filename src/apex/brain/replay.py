"""Opt-in local replay: record service inputs and decisions as JSONL, replay them deterministically.

A recording holds three kinds of lines:
  {"config": {...}}                                      how the live brain was configured (first line)
  {"t_ns": ..., "message": {...}}                        an input message (snapshot, focus, intent, ...)
  {"t_ns": ..., "decision": {...}, "outcomes": {...}}    what the service decided for one evaluation

Replaying feeds the input messages to a fresh synchronous service and compares its decisions with
the recorded ones, which makes a live demo reproducible from the saved evidence.
"""
import json
import threading
from pathlib import Path
from typing import Dict, Iterable, List, Optional

from .policy import PolicyConfig
from .service import DiagnosticService, ServiceConfig


class Recorder:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._file = open(self.path, "a", encoding="utf-8")

    def __call__(self, record: dict) -> None:
        line = json.dumps(record, separators=(",", ":"), default=str)
        with self._lock:
            self._file.write(line + "\n")
            self._file.flush()

    def close(self) -> None:
        with self._lock:
            self._file.close()


def read(path) -> List[dict]:
    return [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]


def _key(decision: Optional[dict], outcomes: Dict) -> tuple:
    if decision is None:
        return ("stale",)
    return (decision["scope"]["document"], decision["scope"]["sketch"], decision["revision"],
            decision["action"], tuple(sorted(outcomes.items())))


def _from_header(records: List[dict]):
    """Service config and learned model matching the recording's config header (if any)."""
    header = next((r["config"] for r in records if "config" in r), None)
    if header is None:
        return None, None, None
    config = ServiceConfig(backend=header.get("backend", "analytic"), use_inferred=header.get("use_inferred", True),
                           policy=PolicyConfig(allow_inferred_warnings=header.get("allow_inferred_warnings", False)))
    inferrer = None
    if header.get("inferrer"):
        from .intent.learned import LearnedInferrer
        inferrer = LearnedInferrer.load(variant=header.get("intent_variant") or "temporal")
        if inferrer is not None and inferrer.version != header["inferrer"]:
            return config, None, "recorded with intent model %s, but %s is installed" % (
                header["inferrer"], inferrer.version)
        if inferrer is None:
            return config, None, "recorded with intent model %s, which is not installed" % header["inferrer"]
    return config, inferrer, None


def replay(records: Iterable[dict], config: Optional[ServiceConfig] = None, inferrer=None) -> Dict:
    """Run recorded inputs through a fresh service. Returns replayed and recorded decision keys.

    Without an explicit config the recording's header decides (same policy and intent model).
    Recordings made before the header existed replay with the default declared-only setup.
    """
    records = list(records)
    warning = None
    if config is None and inferrer is None:
        config, inferrer, warning = _from_header(records)
    if config is None:
        config = ServiceConfig(policy=PolicyConfig(allow_inferred_warnings=False))
    replayed: List[tuple] = []
    service = DiagnosticService(lambda steps: None, config, inferrer=inferrer,
                                synchronous=True,
                                recorder=lambda r: replayed.append(_key(r["decision"], r["outcomes"]))
                                if "decision" in r else None)
    for r in records:
        if "message" in r:
            service.handle_message(r["message"])
    recorded = [_key(r["decision"], r["outcomes"]) for r in records if "decision" in r]
    live = [k for k in recorded if k != ("stale",)]
    again = [k for k in replayed if k != ("stale",)]
    # Live runs coalesce revisions (newest wins), so the replay may evaluate more revisions than
    # were recorded. Every recorded decision must be reproduced.
    missing = [k for k in live if k not in set(again)]
    return {"recorded": live, "replayed": again, "missing": missing, "match": not missing,
            "stale_recorded": len(recorded) - len(live), "warning": warning}
