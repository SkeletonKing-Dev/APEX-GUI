"""A simulated CAD host for presentations without FreeCAD.

It speaks the same protocol as the FreeCAD plugin (snapshot and focus messages) and changes the
plate sketch the way a learner would: load a demo fixture, change how the hole is constrained,
move the hole, resize the width, undo. A resize is solved with the sketch model, so the hole
moves exactly as the constraints dictate.
"""
import threading
from typing import Callable, Dict, List

from apex.brain.contracts import Scope
from apex.brain.fixtures import BY_ID
from apex.brain.sketch.model import SketchModel, UnsupportedSketch
from apex.brain.sketches import HOLE_MODES, rect_with_hole

WIDTH_KEY = "c9"
DEFAULTS = {"width": 80.0, "height": 50.0, "hole_x": 40.0, "hole_y": 25.0, "radius": 5.0,
            "hole_mode": "fixed_left", "hole_value": None, "phase": "committed"}


class SimHost:
    def __init__(self, send: Callable[[Dict], bool], scope: Scope = Scope("sim", "Studio", "Plate")):
        self.send = send
        self.scope = scope
        self.params = dict(DEFAULTS)
        self.revision = 0
        self.fixture = None
        self._undo: List[Dict] = []
        self._lock = threading.Lock()

    def snapshot(self, cause: str = "commit"):
        p = self.params
        return rect_with_hole(width=p["width"], height=p["height"], hole_x=p["hole_x"], hole_y=p["hole_y"],
                              radius=p["radius"], hole_mode=p["hole_mode"], hole_value=p["hole_value"],
                              scope=self.scope, revision=self.revision, phase=p["phase"], cause=cause,
                              label="Plate (simulated)")

    def _commit(self, cause: str = "commit", **changes) -> Dict:
        if cause != "undo":
            self._undo.append(dict(self.params))
            del self._undo[:-50]
        self.params.update(changes)
        self.revision += 1
        self.send({"op": "snapshot", "snapshot": self.snapshot(cause).to_dict()})
        return self.view()

    def focus(self) -> None:
        self.send({"op": "focus", "scope": self.scope.to_dict()})

    def view(self) -> Dict:
        return {"scope": self.scope.to_dict(), "revision": self.revision, "params": dict(self.params),
                "fixture": self.fixture, "can_undo": bool(self._undo), "modes": HOLE_MODES}

    # ----- learner actions ---------------------------------------------------------------------

    def load_fixture(self, fixture_id: str) -> Dict:
        fx = BY_ID[fixture_id]
        with self._lock:
            self.fixture = fixture_id
            self._undo.clear()
            self.focus()
            if fx.relation is None:
                self.send({"op": "diagnostic", "action": "clear_intent", "scope": self.scope.to_dict()})
            else:
                self.send({"op": "diagnostic", "action": "intent", "relation": fx.relation,
                           "distance_mm": fx.distance_mm, "trial_width_mm": 100.0, "source": "exercise",
                           "exercise": fx.id, "title": fx.title, "scope": self.scope.to_dict()})
            view = self._commit(**dict(DEFAULTS, hole_mode=fx.hole_mode, phase=fx.phase))
            self._undo.clear()
            return view

    def set_mode(self, mode: str) -> Dict:
        if mode not in HOLE_MODES:
            raise ValueError("unknown hole mode %r" % mode)
        with self._lock:
            p = self.params
            x = p["width"] / 2 if mode in ("expression_half", "symmetric") else p["hole_x"]
            return self._commit(hole_mode=mode, hole_x=x, hole_value=None, phase="committed")

    def move_hole(self, x: float) -> Dict:
        with self._lock:
            p = self.params
            if p["hole_mode"] in ("expression_half", "symmetric"):
                return self.view()       # position is driven by the width
            x = min(max(float(x), p["radius"]), p["width"] - p["radius"])
            value = None
            if p["hole_mode"] == "fixed_right":
                value = p["width"] - x
            elif p["hole_mode"] in ("fixed_left", "fixed_origin"):
                value = x
            return self._commit(hole_x=x, hole_value=value)

    def resize(self, width: float) -> Dict:
        """Change the Width datum and let the constraints decide where the hole goes."""
        with self._lock:
            width = float(width)
            snap = self.snapshot()
            try:
                model = SketchModel(snap, overrides={WIDTH_KEY: width})
                model.check()
                solved = model.solve()
            except UnsupportedSketch:
                return self.view()
            if not solved.converged:
                return self.view()
            cx = solved.x[model.var("g4", "cx")]
            p = self.params
            value = p["hole_value"]
            if p["hole_mode"] == "fixed_right" and value is None:
                value = p["width"] - p["hole_x"]
            return self._commit(width=width, hole_x=cx, hole_value=value)

    def finish_editing(self) -> Dict:
        with self._lock:
            return self._commit(phase="committed")

    def undo(self) -> Dict:
        with self._lock:
            if not self._undo:
                return self.view()
            previous = self._undo.pop()
            self.params = previous
            return self._commit(cause="undo")

    def check(self) -> Dict:
        with self._lock:
            self.send({"op": "diagnostic", "action": "check", "scope": self.scope.to_dict()})
            return self.view()
