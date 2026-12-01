"""Rule 1: does a width change preserve the intended horizontal position of a hole?

Scope (first demonstrable release): an axis-aligned rectangle with circular holes in FreeCAD
Sketcher. For each hole with a checkable relationship (centred, or a fixed offset from the left or
right edge) the rule proposes a resize of the driving width dimension and the invariant to check
afterwards. The probe backend decides what actually happens.
"""
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from ..contracts import SketchSnapshot
from ..graph import ConstraintGraph, Driver, Hole, Rectangle, WidthParameter
from ..intent.declared import TaskDeclaration
from ..records import CENTERED, FIXED_LEFT, FIXED_RIGHT, ProbeRequest, Relationship, digest

RULE_ID = "hole_position.width_change"
RULE_VERSION = "1.0.0"
REQUIRES = ("geometry", "constraints")


def predicate_text(rel: Relationship) -> str:
    if rel.relation == CENTERED:
        return "abs(x_center - (x_left + x_right) / 2) <= tolerance_mm"
    if rel.relation == FIXED_LEFT:
        return "abs((x_center - x_left) - %g) <= tolerance_mm" % rel.distance_mm
    if rel.relation == FIXED_RIGHT:
        return "abs((x_right - x_center) - %g) <= tolerance_mm" % rel.distance_mm
    raise ValueError("relation %s is not checkable" % rel.relation)


def deviation(rel: Relationship, x_left: float, x_right: float, x_center: float) -> float:
    """Signed distance from where the relationship wants the centre to be (mm)."""
    if rel.relation == CENTERED:
        return x_center - (x_left + x_right) / 2.0
    if rel.relation == FIXED_LEFT:
        return (x_center - x_left) - rel.distance_mm
    if rel.relation == FIXED_RIGHT:
        return (x_right - x_center) - rel.distance_mm
    raise ValueError("relation %s is not checkable" % rel.relation)


def expected_center(rel: Relationship, x_left: float, x_right: float) -> float:
    if rel.relation == CENTERED:
        return (x_left + x_right) / 2.0
    if rel.relation == FIXED_LEFT:
        return x_left + rel.distance_mm
    return x_right - rel.distance_mm


@dataclass
class RuleContext:
    """Everything the rule resolved from one snapshot, or why it could not."""
    snapshot: SketchSnapshot
    graph: ConstraintGraph
    rectangle: Optional[Rectangle] = None
    holes: List[Hole] = field(default_factory=list)
    width: Optional[WidthParameter] = None
    preconditions: List[Dict] = field(default_factory=list)
    unsupported: List[str] = field(default_factory=list)

    @property
    def applicable(self) -> bool:
        return not self.unsupported

    def check(self, name: str, ok: bool, detail: str = "") -> bool:
        self.preconditions.append({"name": name, "ok": bool(ok), "detail": detail})
        return ok

    def drivers(self, hole: str) -> List[Driver]:
        return self.graph.drivers(hole, self.rectangle, self.width)

    def to_dict(self) -> Dict:
        return {"rule": RULE_ID, "version": RULE_VERSION, "applicable": self.applicable,
                "preconditions": self.preconditions, "unsupported": self.unsupported,
                "rectangle": self.rectangle.to_dict() if self.rectangle else None,
                "holes": [h.to_dict() for h in self.holes],
                "width": self.width.to_dict() if self.width else None}


def analyse(snapshot: SketchSnapshot, width_constraint: Optional[str] = None) -> RuleContext:
    graph = ConstraintGraph(snapshot)
    ctx = RuleContext(snapshot, graph)
    missing = [c for c in REQUIRES if c not in snapshot.capabilities]
    if not ctx.check("adapter capabilities", not missing, "missing: %s" % ", ".join(missing) if missing else ""):
        ctx.unsupported.append("adapter cannot supply " + ", ".join(missing))
        return ctx
    if not ctx.check("committed snapshot", snapshot.phase == "committed", snapshot.phase):
        ctx.unsupported.append("sketch is still being edited")
        return ctx
    if not ctx.check("complete snapshot", snapshot.complete, ", ".join(snapshot.missing)):
        ctx.unsupported.append("snapshot is incomplete: " + ", ".join(snapshot.missing))
        return ctx
    status = snapshot.solver.status
    if not ctx.check("solver state", status in ("ok", "unknown"), status):
        ctx.unsupported.append("sketch solver reports %s constraints" % status)
        return ctx
    rects = graph.rectangles()
    if not ctx.check("rectangle", len(rects) == 1, "%d found" % len(rects)):
        ctx.unsupported.append("expected one axis-aligned rectangle, found %d" % len(rects))
        return ctx
    ctx.rectangle = rects[0]
    ctx.holes = graph.holes(ctx.rectangle)
    if not ctx.check("holes", bool(ctx.holes), "%d inside the rectangle" % len(ctx.holes)):
        ctx.unsupported.append("no hole inside the rectangle")
        return ctx
    params = graph.width_parameters(ctx.rectangle)
    if width_constraint:
        named = [p for p in params if width_constraint in (p.name, p.constraint)]
        params = named
    editable = [p for p in params if p.editable]
    detail = (", ".join("%s (%s)" % (p.name or p.constraint, p.form) for p in params)
              or "no driving dimension sets the width")
    if not ctx.check("driving width dimension", bool(editable), detail):
        ctx.unsupported.append("no editable driving width dimension"
                               + (" named %s" % width_constraint if width_constraint else ""))
        return ctx
    ctx.width = editable[0]
    return ctx


def trial_width(ctx: RuleContext, decl: Optional[TaskDeclaration]) -> float:
    width = ctx.rectangle.width
    if decl and decl.trial_width_mm and abs(decl.trial_width_mm - width) > 1e-9:
        return float(decl.trial_width_mm)
    return width + (decl.trial_delta_mm if decl else 20.0)


def plan_probe(ctx: RuleContext, hole: Hole, rel: Relationship, decl: Optional[TaskDeclaration],
               backend: str = "analytic") -> ProbeRequest:
    if not rel.checkable:
        raise ValueError("relationship %s is not checkable" % rel.relation)
    to = trial_width(ctx, decl)
    sign = 1.0 if ctx.width.value >= 0 else -1.0
    edit = {"constraint": ctx.width.constraint, "name": ctx.width.name or ctx.width.constraint,
            "from": ctx.width.value, "to": sign * abs(to), "width_from": ctx.rectangle.width,
            "width_to": abs(to), "unit": "mm"}
    tolerance = decl.tolerance_mm if decl else 0.01
    snap = ctx.snapshot
    return ProbeRequest(snap.scope, snap.revision, RULE_ID, RULE_VERSION, hole.key, rel, edit,
                        {"predicate": predicate_text(rel), "tolerance_mm": tolerance},
                        backend, 2.0,
                        digest([g.to_dict() for g in snap.geometry] + [c.to_dict() for c in snap.constraints]))
