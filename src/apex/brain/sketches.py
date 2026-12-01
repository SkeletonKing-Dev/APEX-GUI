"""Builders for the rectangle-with-hole sketches used by exercises, fixtures and the dashboard.

The layout matches what the FreeCAD adapter produces for the same sketch (geometry g0..g4,
constraints c0..), so a built snapshot can be replayed into FreeCAD for cross-checking.

    g0 bottom (0,0)->(W,0)   g1 right (W,0)->(W,H)   g2 top (W,H)->(0,H)   g3 left (0,H)->(0,0)
    g4 hole circle
"""
import time
from typing import List, Optional

from .contracts import ORIGIN, Constraint, Geometry, Ref, Scope, SketchSnapshot, SolverInfo

HOLE_MODES = {
    "fixed_left": "hole centre dimensioned from the left edge",
    "fixed_origin": "hole centre dimensioned from the sketch origin",
    "fixed_right": "hole centre dimensioned from the right edge",
    "expression_half": "hole centre bound to Width / 2 by an expression",
    "symmetric": "hole centre symmetric between opposite corners (centred in x and y)",
    "free": "hole centre x left unconstrained",
}

DEFAULT_SCOPE = Scope("sim", "Exercise", "Sketch")


def rect_with_hole(width: float = 80.0, height: float = 50.0, hole_x: float = 40.0,
                   hole_y: float = 25.0, radius: float = 5.0, hole_mode: str = "fixed_left",
                   hole_value: Optional[float] = None, scope: Scope = DEFAULT_SCOPE,
                   revision: int = 1, phase: str = "committed", cause: str = "commit",
                   platform: str = "sim", label: str = "Sketch", with_solver: bool = True,
                   drop_constraints: List[str] = (), with_hole: bool = True) -> SketchSnapshot:
    """A rectangle anchored at the origin with one hole, constrained according to hole_mode.

    hole_value overrides the datum of the hole's x dimension (defaults to the value that matches
    hole_x for that mode). drop_constraints removes constraints by key after building, which is
    how fixtures model an unfinished sketch.
    """
    if hole_mode not in HOLE_MODES:
        raise ValueError("unknown hole_mode %r" % hole_mode)
    W, H = float(width), float(height)
    geometry = [
        Geometry("g0", "line", {"start": [0.0, 0.0], "end": [W, 0.0]}, tag="bottom"),
        Geometry("g1", "line", {"start": [W, 0.0], "end": [W, H]}, tag="right"),
        Geometry("g2", "line", {"start": [W, H], "end": [0.0, H]}, tag="top"),
        Geometry("g3", "line", {"start": [0.0, H], "end": [0.0, 0.0]}, tag="left"),
        Geometry("g4", "circle", {"center": [float(hole_x), float(hole_y)], "radius": float(radius)},
                 tag="hole"),
    ]
    cons: List[Constraint] = []

    def add(kind, native, refs, value=None, name="", expression=None, unit=None):
        key = "c%d" % len(cons)
        cons.append(Constraint(key, kind, native, [Ref(g, r) for g, r in refs],
                               None if value is None else float(value),
                               unit or ("mm" if value is not None else None),
                               True, True, name, expression))
        return key

    for i in range(4):
        add("coincident", "Coincident", [("g%d" % i, "end"), ("g%d" % ((i + 1) % 4), "start")])
    add("horizontal", "Horizontal", [("g0", "edge")])
    add("horizontal", "Horizontal", [("g2", "edge")])
    add("vertical", "Vertical", [("g1", "edge")])
    add("vertical", "Vertical", [("g3", "edge")])
    add("coincident", "Coincident", [("g0", "start"), (ORIGIN, "point")])
    add("distance_x", "DistanceX", [("g0", "start"), ("g0", "end")], W, name="Width")
    add("distance_y", "DistanceY", [("g1", "start"), ("g1", "end")], H, name="Height")
    if hole_mode == "fixed_left":
        add("distance_x", "DistanceX", [("g0", "start"), ("g4", "center")],
            hole_x if hole_value is None else hole_value, name="HoleX")
    elif hole_mode == "fixed_origin":
        add("distance_x", "DistanceX", [("g4", "center")],
            hole_x if hole_value is None else hole_value, name="HoleX")
    elif hole_mode == "fixed_right":
        add("distance_x", "DistanceX", [("g4", "center"), ("g0", "end")],
            (W - hole_x) if hole_value is None else hole_value, name="HoleX")
    elif hole_mode == "expression_half":
        add("distance_x", "DistanceX", [("g0", "start"), ("g4", "center")], W / 2.0, name="HoleX",
            expression=".Constraints.Width / 2")
    elif hole_mode == "symmetric":
        add("symmetric", "Symmetric", [("g0", "start"), ("g1", "end"), ("g4", "center")])
    if hole_mode != "symmetric":
        add("distance_y", "DistanceY", [("g0", "start"), ("g4", "center")], hole_y, name="HoleY")
    add("radius", "Radius", [("g4", "edge")], radius, name="HoleR")
    cons = [c for c in cons if c.key not in set(drop_constraints)]
    if not with_hole:
        geometry = geometry[:4]
        cons = [c for c in cons if all(r.geometry != "g4" for r in c.refs)]

    snap = SketchSnapshot(platform=platform, host_version="apex-sim", scope=scope, revision=revision,
                          action_seq=revision, captured_ns=time.monotonic_ns(), phase=phase,
                          cause=cause, label=label, geometry=geometry, constraints=cons,
                          capabilities=["geometry", "constraints", "expressions", "dof"])
    if with_solver:
        snap.solver = solver_info(snap)
    return snap


def solver_info(snap: SketchSnapshot) -> SolverInfo:
    """DoF computed by the analytic model, standing in for host solver metadata in simulations."""
    from .sketch.model import SketchModel, UnsupportedSketch
    try:
        model = SketchModel(snap)
        model.check()
        dof = model.dof()
    except UnsupportedSketch:
        return SolverInfo()
    return SolverInfo(dof=dof, fully_constrained=dof == 0)
