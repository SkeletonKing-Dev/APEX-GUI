"""Typed constraint and dependency graph built from one accepted snapshot.

The graph keeps three things apart: what the geometry looks like (a hole that appears centred),
what the constraints enforce (a 40 mm dimension from the left edge), and which values depend on
others (an expression bound to the width). Intent is not recorded here; see apex.brain.intent.
"""
import math
from dataclasses import asdict, dataclass, field
from itertools import combinations
from typing import Dict, List, Optional

from .contracts import AXIS_H, AXIS_V, ORIGIN, Constraint, Geometry, Ref, SketchSnapshot
from .sketch import expressions

LENGTH_KINDS = ("distance_x", "distance", "distance_y")


@dataclass
class Rectangle:
    left: str
    right: str
    bottom: str
    top: str
    x_left: float
    x_right: float
    y_bottom: float
    y_top: float
    corners_constrained: int = 0
    orientation_constrained: int = 0

    @property
    def width(self) -> float:
        return self.x_right - self.x_left

    @property
    def height(self) -> float:
        return self.y_top - self.y_bottom

    def edges(self) -> List[str]:
        return [self.left, self.right, self.bottom, self.top]

    def to_dict(self) -> Dict:
        d = asdict(self)
        d["width"] = self.width
        d["height"] = self.height
        return d


@dataclass
class Hole:
    key: str
    center: List[float]
    radius: float

    def to_dict(self) -> Dict:
        return asdict(self)


@dataclass
class WidthParameter:
    constraint: str
    name: str
    value: float
    form: str
    editable: bool

    def to_dict(self) -> Dict:
        return asdict(self)


@dataclass
class Driver:
    """A driving constraint that touches a target point, described for features and hints."""
    constraint: str
    kind: str
    axis: str
    reference: str
    value: Optional[float]
    expression: Optional[str] = None
    depends_on_width: bool = False
    detail: Dict = field(default_factory=dict)

    def to_dict(self) -> Dict:
        return asdict(self)


class ConstraintGraph:
    def __init__(self, snapshot: SketchSnapshot, tol: float = 1e-4):
        self.snapshot = snapshot
        self.tol = tol
        self.geometry: Dict[str, Geometry] = snapshot.geometry_by_key()
        self.constraints: Dict[str, Constraint] = snapshot.constraint_by_key()
        self._by_name = {c.name: c.key for c in snapshot.constraints if c.name}

    # ----- structure -------------------------------------------------------------------------

    def lines(self, construction: bool = False) -> List[Geometry]:
        return [g for g in self.snapshot.geometry
                if g.kind == "line" and g.construction == construction and not g.key.startswith("ext")]

    def rectangles(self) -> List[Rectangle]:
        horiz, vert = [], []
        for g in self.lines():
            (x1, y1), (x2, y2) = g.point("start"), g.point("end")
            length = math.hypot(x2 - x1, y2 - y1)
            if length <= self.tol:
                continue
            if abs(y2 - y1) <= self.tol * max(1.0, length):
                horiz.append(g)
            elif abs(x2 - x1) <= self.tol * max(1.0, length):
                vert.append(g)
        found = []
        for h1, h2 in combinations(horiz, 2):
            bottom, top = sorted((h1, h2), key=lambda g: g.point("start")[1])
            for v1, v2 in combinations(vert, 2):
                left, right = sorted((v1, v2), key=lambda g: g.point("start")[0])
                rect = self._as_rectangle(left, right, bottom, top)
                if rect:
                    found.append(rect)
        return found

    def _as_rectangle(self, left, right, bottom, top) -> Optional[Rectangle]:
        xl, xr = left.point("start")[0], right.point("start")[0]
        yb, yt = bottom.point("start")[1], top.point("start")[1]
        if xr - xl <= self.tol or yt - yb <= self.tol:
            return None
        corners = [(xl, yb), (xr, yb), (xr, yt), (xl, yt)]
        ends = {g.key: [g.point("start"), g.point("end")] for g in (left, right, bottom, top)}
        for cx, cy in corners:
            touching = sum(1 for pts in ends.values()
                           for (px, py) in pts if abs(px - cx) <= self.tol and abs(py - cy) <= self.tol)
            if touching < 2:
                return None
        keys = {left.key, right.key, bottom.key, top.key}
        corners_constrained = sum(1 for c in self.snapshot.constraints
                                  if c.kind == "coincident" and c.driving
                                  and {r.geometry for r in c.refs} <= keys and len({r.geometry for r in c.refs}) == 2)
        orient = sum(1 for c in self.snapshot.constraints if c.kind in ("horizontal", "vertical")
                     and c.driving and len(c.refs) == 1 and c.refs[0].geometry in keys)
        return Rectangle(left.key, right.key, bottom.key, top.key, xl, xr, yb, yt,
                         corners_constrained, orient)

    def holes(self, rect: Rectangle) -> List[Hole]:
        out = []
        for g in self.snapshot.geometry:
            if g.kind != "circle" or g.construction or g.key.startswith("ext"):
                continue
            cx, cy = g.point("center")
            if rect.x_left < cx < rect.x_right and rect.y_bottom < cy < rect.y_top:
                out.append(Hole(g.key, [cx, cy], float(g.params["radius"])))
        return out

    # ----- parameters and drivers ------------------------------------------------------------

    def ref_point(self, ref: Ref):
        if ref.geometry == ORIGIN or (ref.geometry in (AXIS_H, AXIS_V) and ref.role != "edge"):
            return 0.0, 0.0
        g = self.geometry.get(ref.geometry)
        return g.point(ref.role) if g else None

    def width_parameters(self, rect: Rectangle) -> List[WidthParameter]:
        """Driving constraints whose datum sets the rectangle's horizontal size."""
        out = []
        rect_keys = set(rect.edges())
        for c in self.snapshot.constraints:
            if not (c.driving and c.active) or c.kind not in ("distance_x", "distance") or c.value is None:
                continue
            form = None
            if len(c.refs) == 1 and c.refs[0].role == "edge" and c.refs[0].geometry in (rect.bottom, rect.top):
                form = "edge_length"
            elif len(c.refs) == 2 and all(r.role != "edge" for r in c.refs):
                pts = [self.ref_point(r) for r in c.refs]
                on_rect = all(r.geometry in rect_keys for r in c.refs)
                if on_rect and None not in pts:
                    xs = sorted(p[0] for p in pts)
                    if abs(xs[0] - rect.x_left) <= self.tol and abs(xs[1] - rect.x_right) <= self.tol:
                        same_y = abs(pts[0][1] - pts[1][1]) <= self.tol
                        if c.kind == "distance_x" or same_y:
                            form = "edge_points"
            elif (len(c.refs) == 1 and c.kind == "distance_x" and c.refs[0].geometry in rect_keys
                  and abs(rect.x_left) <= self.tol):
                p = self.ref_point(c.refs[0])
                if p and abs(p[0] - rect.x_right) <= self.tol:
                    form = "right_from_origin"
            if form and abs(abs(c.value) - rect.width) <= max(self.tol, 1e-6 * rect.width):
                out.append(WidthParameter(c.key, c.name, float(c.value), form, not c.expression))
        out.sort(key=lambda p: (not p.editable, p.name.lower() != "width",
                                ["edge_length", "edge_points", "right_from_origin"].index(p.form)))
        return out

    def dependents(self, key: str) -> List[str]:
        target = self.constraints[key]
        out = []
        for c in self.snapshot.constraints:
            if not c.expression:
                continue
            try:
                refs = expressions.references(c.expression)
            except expressions.ExpressionError:
                continue
            if (target.name and target.name in refs) or ("#" + key[1:]) in refs:
                out.append(c.key)
        return out

    def classify_reference(self, ref: Ref, rect: Optional[Rectangle]) -> str:
        if ref.geometry == ORIGIN or (ref.geometry in (AXIS_H, AXIS_V)):
            return "origin"
        if rect is None:
            return "other"
        if ref.geometry == rect.left:
            return "left_edge"
        if ref.geometry == rect.right:
            return "right_edge"
        if ref.geometry in (rect.top, rect.bottom):
            p = self.ref_point(ref)
            if p and abs(p[0] - rect.x_left) <= self.tol:
                return "left_edge"
            if p and abs(p[0] - rect.x_right) <= self.tol:
                return "right_edge"
            return "horizontal_edge"
        return "other"

    def drivers(self, target: str, rect: Optional[Rectangle] = None,
                width: Optional[WidthParameter] = None) -> List[Driver]:
        width_dependents = set(self.dependents(width.constraint)) if width else set()
        out = []
        for c in self.snapshot.constraints:
            if not (c.driving and c.active):
                continue
            touching = [r for r in c.refs if r.geometry == target and r.role in ("center", "edge")]
            if not touching:
                continue
            others = [r for r in c.refs if r.geometry != target]
            if not others:
                ref_kind = "origin" if c.kind in ("distance_x", "distance_y") else "self"
            elif c.kind == "distance_y":
                ref_kind = self._classify_vertical(others[0], rect)
            else:
                ref_kind = self.classify_reference(others[0], rect)
            if c.kind == "distance_x":
                axis = "x"
            elif c.kind == "distance_y":
                axis = "y"
            elif c.kind in ("radius", "diameter"):
                axis = "size"
            elif c.kind in ("coincident", "symmetric", "block"):
                axis = "xy"
            elif c.kind in ("distance", "point_on_object"):
                axis = "mixed"
            else:
                axis = "other"
            if c.kind == "symmetric":
                ref_kind = "midpoint" if self._symmetric_spans_width(c, rect) else "symmetric"
            out.append(Driver(c.key, c.kind, axis, ref_kind, c.value, c.expression,
                              c.key in width_dependents, {"name": c.name}))
        return out

    def _classify_vertical(self, ref: Ref, rect: Optional[Rectangle]) -> str:
        if ref.geometry in (ORIGIN, AXIS_H, AXIS_V):
            return "origin"
        p = self.ref_point(ref)
        if rect is not None and p is not None:
            if abs(p[1] - rect.y_bottom) <= self.tol:
                return "bottom_edge"
            if abs(p[1] - rect.y_top) <= self.tol:
                return "top_edge"
        return "other"

    def _symmetric_spans_width(self, c: Constraint, rect: Optional[Rectangle]) -> bool:
        if rect is None or len(c.refs) != 3:
            return False
        kinds = {self.classify_reference(r, rect) for r in c.refs[:2]}
        return kinds == {"left_edge", "right_edge"}

    # ----- views -----------------------------------------------------------------------------

    def describe(self, key: str, rect: Optional[Rectangle] = None, holes=()) -> str:
        if rect:
            names = {rect.left: "left edge", rect.right: "right edge", rect.bottom: "bottom edge",
                     rect.top: "top edge"}
            if key in names:
                return names[key]
        if key in {h.key for h in holes}:
            return "hole"
        g = self.geometry.get(key)
        return ("%s %s" % (g.kind, key)) if g else key

    def to_dict(self) -> Dict:
        rects = self.rectangles()
        rect = rects[0] if rects else None
        holes = self.holes(rect) if rect else []
        nodes, edges = [], []
        special = set()
        for g in self.snapshot.geometry:
            nodes.append({"id": g.key, "group": "geometry", "kind": g.kind,
                          "label": self.describe(g.key, rect, holes), "construction": g.construction})
        for c in self.snapshot.constraints:
            label = c.name or c.native_type
            if c.value is not None and c.kind in LENGTH_KINDS + ("radius", "diameter"):
                label = "%s = %g mm" % (label, round(c.value, 4))
            nodes.append({"id": c.key, "group": "constraint", "kind": c.kind, "label": label,
                          "driving": c.driving, "expression": c.expression})
            for i, r in enumerate(c.refs):
                if r.geometry in (ORIGIN, AXIS_H, AXIS_V):
                    special.add(r.geometry)
                edges.append({"source": c.key, "target": r.geometry, "role": r.role, "order": i})
        for c in self.snapshot.constraints:
            if c.expression:
                try:
                    for ref in expressions.references(c.expression):
                        dep = self._by_name.get(ref) if not ref.startswith("#") else "c" + ref[1:]
                        if dep:
                            edges.append({"source": c.key, "target": dep, "role": "depends_on", "order": 0})
                except expressions.ExpressionError:
                    pass
        for s in sorted(special):
            nodes.append({"id": s, "group": "reference", "kind": s, "label": s.replace("_", " ")})
        return {"nodes": nodes, "edges": edges,
                "rectangle": rect.to_dict() if rect else None,
                "holes": [h.to_dict() for h in holes]}
