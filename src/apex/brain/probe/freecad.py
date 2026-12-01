"""FreeCAD probe backend: the same edit on a detached copy inside a separate freecadcmd process.

Slower than the analytic backend (a process start per probe), so it is used for verification
(`apex verify`) and when explicitly selected. The user's live document is never involved.
"""
import time

from ..contracts import ContractError, SketchSnapshot
from ..records import ProbeRequest, ProbeResult
from .analytic import measure

BACKEND = "freecad"


def evaluate(request: ProbeRequest, snapshot: SketchSnapshot, left: str, right: str,
             timeout_s: float = 120.0) -> ProbeResult:
    from ...hosts.freecad.runner import FreeCADUnavailable, run_job
    t0 = time.perf_counter()

    def done(outcome, reason="", version="", **kw):
        return ProbeResult(request.id, BACKEND, version, outcome, kw.pop("baseline_ok", False),
                           elapsed_s=time.perf_counter() - t0, reason=reason, **kw)

    edit = request.edit
    job = {"job": "probe", "snapshot": snapshot.to_dict(),
           "edit": {"constraint": edit["constraint"], "value": edit["to"]}, "pin": None}
    try:
        first = run_job(job, timeout_s)
    except FreeCADUnavailable as exc:
        return done("inconclusive", "FreeCAD unavailable: %s" % exc)
    version = first.get("host_version", "")
    if not first.get("ok"):
        return done("inconclusive", first.get("reason", "worker failed"), version)
    try:
        base = SketchSnapshot.from_dict(first["baseline"])
        edited = SketchSnapshot.from_dict(first["edited"])
    except ContractError as exc:
        return done("inconclusive", "worker returned an invalid snapshot: %s" % exc, version)
    if base.solver.status != "ok":
        return done("inconclusive", "baseline solver status %s" % base.solver.status, version)
    before = measure({g.key: g.params for g in base.geometry}, request, left, right)
    if first["solve_status"] != 0 or edited.solver.status != "ok":
        return done("inconclusive", "edited sketch did not solve in FreeCAD", version,
                    baseline_ok=True, before=before)
    after_geo = {g.key: g.params for g in edited.geometry}
    after = measure(after_geo, request, left, right)
    if abs(after["width"] - edit["width_to"]) > 1e-6:
        return done("inconclusive", "the edit did not change the width as proposed", version,
                    baseline_ok=True, before=before, after=after)
    dof = edited.solver.dof

    def movable(x):
        """Whether FreeCAD still solves with the centre pinned at x (the centre is not determined)."""
        job["pin"] = {"geometry": request.target, "axis": "x", "value": x}
        res = run_job(job, timeout_s)
        w = (res.get("witness") or {}) if res.get("ok") else {}
        if w.get("solve_status") != 0:
            return None
        snap = SketchSnapshot.from_dict(w["snapshot"])
        return snap if snap.solver.status == "ok" else None

    if not after["holds"]:
        determined = dof == 0 or movable(after["expected_x"]) is None
        after["center_x_determined"] = determined
        return done("violated" if determined else "possible_violation", "", version, baseline_ok=True,
                    before=before, after=after,
                    witness={"kind": "solved" if determined else "alternate_feasible", "measure": after,
                             "geometry": {k: after_geo[k] for k in (left, right, request.target)}})
    after["center_x_determined"] = True if dof == 0 else None
    if dof == 0:
        return done("preserved", "", version, baseline_ok=True, before=before, after=after)
    shift = max(0.25 * after["width"], 10 * request.invariant["tolerance_mm"])
    target_x = after["expected_x"] + shift
    w_snap = movable(target_x)
    if w_snap is not None:
        after["center_x_determined"] = False
        w_geo = {g.key: g.params for g in w_snap.geometry}
        return done("possible_violation", "", version, baseline_ok=True, before=before, after=after,
                    witness={"kind": "alternate_feasible", "pinned_x": target_x,
                             "measure": measure(w_geo, request, left, right),
                             "geometry": {k: w_geo[k] for k in (left, right, request.target)}})
    after["center_x_determined"] = True
    return done("preserved", "pinning the centre conflicts with the sketch; the remaining DoF is elsewhere",
                version, baseline_ok=True, before=before, after=after)
