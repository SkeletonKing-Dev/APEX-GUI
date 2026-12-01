"""Analytic probe backend: reproduce the edit on a detached numeric model of the sketch.

Steps: rebuild the supported constraint subset; verify the baseline reproduces the captured
geometry; apply the datum edit and solve from the baseline; check the invariant. If the solved
outcome keeps the invariant but the target coordinate is not determined by the constraints, build a
second feasible witness at the same edited value that breaks it ("can move"). Anything outside the
verified subset is inconclusive, never a warning.
"""
import time
from typing import Dict, List

from ..contracts import SketchSnapshot
from ..records import ProbeRequest, ProbeResult
from ..rules.hole_position import deviation, expected_center
from ..sketch.model import RESIDUAL_TOL, SketchModel, UnsupportedSketch

BACKEND = "analytic"
VERSION = "1.0.0"
BASELINE_TOL = 1e-6  # mm, captured geometry vs solved baseline


def measure(geometry: Dict[str, Dict], request: ProbeRequest, left: str, right: str) -> Dict:
    """Predicate inputs and value for one geometry state. geometry maps key -> params."""
    x_left = geometry[left]["start"][0]
    x_right = geometry[right]["start"][0]
    x_center = geometry[request.target]["center"][0]
    rel = request.relationship
    dev = deviation(rel, x_left, x_right, x_center)
    return {"x_left": x_left, "x_right": x_right, "width": x_right - x_left, "x_center": x_center,
            "midpoint": (x_left + x_right) / 2.0, "offset_left": x_center - x_left,
            "offset_right": x_right - x_center, "expected_x": expected_center(rel, x_left, x_right),
            "deviation_mm": dev, "holds": abs(dev) <= request.invariant["tolerance_mm"]}


def params(geometry) -> Dict[str, Dict]:
    return {g.key: g.params for g in geometry}


def evaluate(request: ProbeRequest, snapshot: SketchSnapshot, left: str, right: str) -> ProbeResult:
    t0 = time.perf_counter()
    notes: List[str] = []

    def done(outcome: str, reason: str = "", **kw) -> ProbeResult:
        return ProbeResult(request.id, BACKEND, VERSION, outcome, kw.pop("baseline_ok", False),
                           elapsed_s=time.perf_counter() - t0, reason=reason, notes=notes, **kw)

    if snapshot.revision != request.revision or snapshot.scope != request.scope:
        return done("inconclusive", "stale: snapshot does not match the request")
    try:
        base_model = SketchModel(snapshot)
        base_model.check()
    except UnsupportedSketch as exc:
        return done("inconclusive", "unsupported: " + "; ".join(exc.reasons))

    baseline = base_model.solve()
    drift = max((abs(a - b) for a, b in zip(baseline.x, base_model.x0)), default=0.0)
    if not baseline.converged:
        return done("inconclusive", "baseline infeasible (residual %.3g)" % baseline.residual)
    if drift > BASELINE_TOL * base_model.scale + 1e-9:
        return done("inconclusive", "baseline does not reproduce the captured geometry (%.3g mm)" % drift)
    before = measure(params(base_model.geometry_at(baseline.x)), request, left, right)

    edit = request.edit
    try:
        model = SketchModel(snapshot, overrides={edit["constraint"]: edit["to"]})
        model.check()
    except UnsupportedSketch as exc:
        return done("inconclusive", "unsupported after edit: " + "; ".join(exc.reasons),
                    baseline_ok=True, before=before)
    dependents = model.depends_on(edit["constraint"])
    if dependents:
        notes.append("datums recomputed from the edit: " + ", ".join(dependents))
    solved = model.solve(x0=baseline.x)
    if not solved.converged:
        return done("inconclusive", "edited sketch did not solve (residual %.3g)" % solved.residual,
                    baseline_ok=True, before=before, residual=solved.residual)
    after_geo = params(model.geometry_at(solved.x))
    after = measure(after_geo, request, left, right)
    if abs(after["width"] - edit["width_to"]) > 1e-6:
        return done("inconclusive", "the edit did not change the width as proposed",
                    baseline_ok=True, before=before, after=after, residual=solved.residual)

    cx = model.var(request.target, "cx")
    determined = model.is_determined(solved.x, cx)
    after["center_x_determined"] = determined
    if not after["holds"]:
        # A determined centre gives a reproducible outcome. A free centre only shows one of many
        # feasible positions, so it supports "can move", not "will move".
        if not determined:
            notes.append("centre x is not determined; the solved position is one feasible outcome")
        return done("violated" if determined else "possible_violation", baseline_ok=True,
                    before=before, after=after, residual=solved.residual,
                    witness={"kind": "solved" if determined else "alternate_feasible",
                             "measure": after,
                             "geometry": _subset(after_geo, request, left, right)})
    if determined:
        return done("preserved", baseline_ok=True, before=before, after=after, residual=solved.residual)

    # The solve kept the relationship, but nothing holds the centre: look for a feasible state at
    # the same edited value that breaks it.
    shift = max(0.25 * after["width"], 10 * request.invariant["tolerance_mm"])
    radius = after_geo[request.target].get("radius", 0.0)
    room_right = after["x_right"] - radius - after["expected_x"]
    target_x = after["expected_x"] + (shift if room_right >= shift else -shift)
    witness = model.solve(x0=solved.x, pins=[(cx, target_x)])
    original = model.constraint_residuals(witness.x)
    worst = max(original.values(), default=0.0)
    if not witness.converged or worst > RESIDUAL_TOL * model.scale:
        notes.append("centre is not determined but no witness was found (residual %.3g)" % worst)
        return done("inconclusive", "free coordinate without a verified witness", baseline_ok=True,
                    before=before, after=after, residual=solved.residual)
    w_geo = params(model.geometry_at(witness.x))
    w_measure = measure(w_geo, request, left, right)
    return done("possible_violation", baseline_ok=True, before=before, after=after,
                residual=worst,
                witness={"kind": "alternate_feasible", "pinned_x": target_x, "measure": w_measure,
                         "geometry": _subset(w_geo, request, left, right)})


def _subset(geo: Dict[str, Dict], request: ProbeRequest, left: str, right: str) -> Dict[str, Dict]:
    return {k: geo[k] for k in (left, right, request.target) if k in geo}
