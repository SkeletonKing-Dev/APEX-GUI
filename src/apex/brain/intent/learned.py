"""Live learned intent: the trained artifact applied to committed snapshots of each sketch.

One temporal belief is kept per (scope, target) and updated once per committed revision. A
revision gap, a new epoch or lost identity resets it to the prior. The output is an IntentBelief
with calibrated probabilities and margin; whether it may drive a warning is the policy's decision
(off by default).
"""
import json
import threading
from pathlib import Path
from typing import Dict, Optional, Tuple

from ..contracts import SketchSnapshot
from ..graph import ConstraintGraph
from ..records import FIXED_LEFT, IntentBelief, Relationship
from . import model as M
from .features import extract, vector
from .train import DEFAULT_ARTIFACT

EVIDENCE_TEXT = {
    "geo_centered": "the hole currently sits on the midpoint (weak cue)",
    "con_x_from_left": "a dimension fixes the hole from the left edge",
    "con_x_value_is_half": "that dimension equals half the width",
    "con_x_tracks_width": "the hole is tied to the width",
    "con_x_free": "nothing fixes the hole horizontally",
    "hist_recentered": "after a resize the hole was moved back to the midpoint",
    "hist_kept_offset": "after a resize the hole kept its distance from the left edge",
    "hist_dragged": "the hole was dragged without a constraint",
    "hist_x_removed": "a horizontal constraint on the hole was removed",
}


class LearnedInferrer:
    def __init__(self, artifact: Dict, variant: str = "temporal"):
        self.artifact = artifact
        self.version = artifact["version"]
        self.variant = variant
        self.classes = artifact["classes"]
        self.model = M.SoftmaxModel(artifact["classes"], artifact["features"], artifact["weights"])
        self.filter = M.TemporalFilter(artifact["prior"], artifact["temporal"]["stay"])
        cfg = artifact[variant]
        self.temperature = cfg["temperature"]
        self.gate = cfg["gate"]
        self._lock = threading.Lock()
        self._state: Dict[Tuple, Tuple[int, list]] = {}
        self.timeline: Dict[Tuple, list] = {}

    @classmethod
    def load(cls, path=DEFAULT_ARTIFACT, variant: str = "temporal") -> Optional["LearnedInferrer"]:
        path = Path(path)
        if not path.exists():
            return None
        return cls(json.loads(path.read_text()), variant)

    def observe(self, snapshot: SketchSnapshot, history: list, gap: bool = False) -> None:
        """Update every hole's temporal belief once for this committed revision."""
        graph = ConstraintGraph(snapshot)
        rects = graph.rectangles()
        if len(rects) != 1:
            return
        for hole in graph.holes(rects[0]):
            self._update(snapshot, hole.key, history, graph, gap)

    def _update(self, snapshot, target, history, graph, gap=False):
        f = extract(snapshot, target, history, graph)
        if f is None:
            return None
        static = self.model.proba(vector(f))
        key = (snapshot.scope.key(), target)
        with self._lock:
            prev = self._state.get(key)
            if prev is not None and snapshot.revision == prev[0]:
                if prev[2] == f:
                    return prev
                prev = None   # same revision, different content: a different sketch state, resync
            if self.variant == "static":
                raw = static
            elif prev is None or gap or snapshot.revision != prev[0] + 1:
                raw = self.filter.step(self.filter.start(), static)   # first, gap or resync
            else:
                raw = self.filter.step(prev[1], static)
            entry = (snapshot.revision, raw, f)
            self._state[key] = entry
            line = self.timeline.setdefault(key, [])
            line.append({"revision": snapshot.revision, "static": dict(zip(self.classes, static)),
                         "p": dict(zip(self.classes, M.temper(raw, self.temperature)))})
            del line[:-50]
            return entry

    def belief(self, snapshot: SketchSnapshot, target: str, history: list) -> IntentBelief:
        graph = ConstraintGraph(snapshot)
        entry = self._update(snapshot, target, history, graph)
        if entry is None:
            return IntentBelief(target, "inferred", "unknown", None, flags=["unsupported_context"],
                                model_version=self.version)
        _, raw, f = entry
        p = M.temper(raw, self.temperature)
        chosen, top, margin = M.decide(p, self.gate["min_p"], self.gate["min_margin"])
        probs = dict(zip(self.classes, p))
        evidence = [EVIDENCE_TEXT[k] for k, v in f.items() if v >= 0.5 and k in EVIDENCE_TEXT]
        flags = ["synthetic_training_data"]
        if f["hist_mask"] == 0:
            flags.append("no_history")
        if chosen is None:
            return IntentBelief(target, "inferred", "ambiguous", None, probs, margin, evidence,
                                flags + ["below_gate"], self.version)
        relation = self.classes[chosen]
        distance = None
        if relation == FIXED_LEFT:
            rect = graph.rectangles()[0]
            hole = next(h for h in graph.holes(rect) if h.key == target)
            distance = round(hole.center[0] - rect.x_left, 3)
        return IntentBelief(target, "inferred", "resolved", Relationship(relation, target, distance), probs,
                            margin, evidence, flags, self.version)

    def timeline_for(self, scope_key: str, target: str) -> list:
        with self._lock:
            return list(self.timeline.get((scope_key, target), []))

    def reset(self) -> None:
        with self._lock:
            self._state.clear()
            self.timeline.clear()

    def describe(self) -> Dict:
        a = self.artifact
        return {"version": self.version, "variant": self.variant, "data": a["data"], "classes": self.classes,
                "features": a["features"], "weights": a["weights"], "gate": self.gate,
                "temperature": self.temperature, "stay": a["temporal"]["stay"],
                "evaluation": a["evaluation"], "splits": a["splits"], "target_risk": a["target_risk"]}

