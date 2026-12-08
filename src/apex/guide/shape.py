"""Describe a sketch's geometry in words the model can use: outline, corners, size, centre, origin.

Small models place a "centred" hole at the sketch origin even when the origin is a corner of the
shape. Giving the outline's corners, bounding box and centroid, and saying where the origin is
relative to the shape, lets the plan use real coordinates.

shape: the "shape" list a plugin sends per sketch (see cangi_freecad.cadstate), sketch mm:
  {"kind": "line", "start": [x, y], "end": [x, y]}, {"kind": "circle", "center": [x, y], "radius": r},
  {"kind": "arc", "center": [x, y], "radius": r, ...}, {"kind": "point", "at": [x, y]}; optional
  "construction": true.
"""
from typing import Dict, List, Optional, Sequence, Tuple

TOL = 1e-3
NAMES = {3: "triangle", 4: "quadrilateral", 5: "pentagon", 6: "hexagon"}
MAX_CORNERS = 12

Point = Tuple[float, float]


def _f(v: float) -> str:
    return "%g" % round(v, 2)


def _p(p: Point) -> str:
    return "(%s, %s)" % (_f(p[0]), _f(p[1]))


def _same(a: Point, b: Point) -> bool:
    return abs(a[0] - b[0]) <= TOL and abs(a[1] - b[1]) <= TOL


def closed_loop(lines: Sequence[Tuple[Point, Point]]) -> Optional[List[Point]]:
    """Corners in order when the lines form exactly one closed loop, else None."""
    if len(lines) < 3:
        return None
    remaining = list(lines[1:])
    corners = [lines[0][0]]
    current = lines[0][1]
    while remaining:
        for i, (a, b) in enumerate(remaining):
            if _same(a, current) or _same(b, current):
                corners.append(current)
                current = b if _same(a, current) else a
                remaining.pop(i)
                break
        else:
            return None
    return corners if _same(current, corners[0]) else None


def _merge_collinear(corners: List[Point]) -> List[Point]:
    out = []
    n = len(corners)
    for i in range(n):
        a, b, c = corners[i - 1], corners[i], corners[(i + 1) % n]
        if abs((b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])) > TOL:
            out.append(b)
    return out


def centroid(corners: Sequence[Point]) -> Point:
    """Area centroid of a simple polygon (vertex average if it has no area)."""
    a = cx = cy = 0.0
    for i in range(len(corners)):
        x0, y0 = corners[i]
        x1, y1 = corners[(i + 1) % len(corners)]
        cross = x0 * y1 - x1 * y0
        a += cross
        cx += (x0 + x1) * cross
        cy += (y0 + y1) * cross
    if abs(a) < 1e-9:
        return (sum(p[0] for p in corners) / len(corners), sum(p[1] for p in corners) / len(corners))
    return (cx / (3 * a), cy / (3 * a))


def _on_segment(p: Point, a: Point, b: Point) -> bool:
    cross = (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])
    if abs(cross) > TOL * max(1.0, abs(b[0] - a[0]) + abs(b[1] - a[1])):
        return False
    return min(a[0], b[0]) - TOL <= p[0] <= max(a[0], b[0]) + TOL and \
        min(a[1], b[1]) - TOL <= p[1] <= max(a[1], b[1]) + TOL


def _inside(p: Point, corners: Sequence[Point]) -> bool:
    inside = False
    for i in range(len(corners)):
        (x0, y0), (x1, y1) = corners[i], corners[(i + 1) % len(corners)]
        if (y0 > p[1]) != (y1 > p[1]) and p[0] < x0 + (p[1] - y0) * (x1 - x0) / (y1 - y0):
            inside = not inside
    return inside


def origin_relation(corners: Sequence[Point]) -> str:
    o = (0.0, 0.0)
    if any(_same(o, c) for c in corners):
        return "a corner of the outline"
    if any(_on_segment(o, corners[i], corners[(i + 1) % len(corners)]) for i in range(len(corners))):
        return "on an edge of the outline"
    return "inside the outline" if _inside(o, corners) else "outside the outline"


def _outline_name(corners: Sequence[Point]) -> str:
    if len(corners) == 4:
        xs, ys = sorted({round(p[0], 3) for p in corners}), sorted({round(p[1], 3) for p in corners})
        if len(xs) == 2 and len(ys) == 2:
            return "rectangle %s x %s mm" % (_f(xs[1] - xs[0]), _f(ys[1] - ys[0]))
    return NAMES.get(len(corners), "polygon with %d corners" % len(corners))


def describe(shape: Sequence[Dict]) -> List[str]:
    """Lines of text about one sketch's geometry (empty when there is none)."""
    real = [e for e in shape if not e.get("construction")]
    lines = [(tuple(e["start"]), tuple(e["end"])) for e in real if e.get("kind") == "line"]
    circles = [e for e in real if e.get("kind") == "circle"]
    arcs = [e for e in real if e.get("kind") == "arc"]
    points: List[Point] = [p for seg in lines for p in seg]
    for e in circles + arcs:
        (x, y), r = e["center"], e["radius"]
        points += [(x - r, y - r), (x + r, y + r)] if e["kind"] == "circle" else [(x, y)]
    out = []
    loop = closed_loop(lines) if lines and not arcs else None
    if loop:
        corners = _merge_collinear(loop) or loop
        c = centroid(corners)
        shown = ", ".join(_p(p) for p in corners[:MAX_CORNERS]) + (", ..." if len(corners) > MAX_CORNERS else "")
        out.append("outline: closed %s, corners %s" % (_outline_name(corners), shown))
        out.append("centre of the outline (centroid): %s; the sketch origin (0, 0) is %s"
                   % (_p(c), origin_relation(corners)))
    elif lines:
        segs = "; ".join("%s to %s" % (_p(a), _p(b)) for a, b in lines[:8]) + ("; ..." if len(lines) > 8 else "")
        out.append("%d line%s, not a single closed outline: %s" % (len(lines), "" if len(lines) == 1 else "s", segs))
    for e in circles[:8]:
        out.append("circle: centre %s, radius %s mm" % (_p(tuple(e["center"])), _f(e["radius"])))
    for e in arcs[:8]:
        out.append("arc: centre %s, radius %s mm" % (_p(tuple(e["center"])), _f(e["radius"])))
    if points:
        xs, ys = [p[0] for p in points], [p[1] for p in points]
        out.append("extent: x %s to %s, y %s to %s mm (middle of that box %s)"
                   % (_f(min(xs)), _f(max(xs)), _f(min(ys)), _f(max(ys)),
                      _p(((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2))))
    construction = len(shape) - len(real)
    if construction:
        out.append("%d construction element%s (not part of the shape)" % (construction, "" if construction == 1 else "s"))
    return out


# ----- constraints ------------------------------------------------------------------------------
# The plugin sends each constraint as {"i", "type", "refs": [[element, role]], "value", "name",
# "expression", "reference", "inactive"} (see cangi_freecad.cadstate). The lines below name each one as
# FreeCAD's Constraints list does (its name, else Constraint<i+1>), so the guide can say which one to
# double-click and edit instead of adding a constraint the sketch has no room for.

MAX_CONSTRAINT_LINES = 60
TYPE_WORDS = {
    "Coincident": "Coincident", "PointOnObject": "Point on object", "Horizontal": "Horizontal",
    "Vertical": "Vertical", "Parallel": "Parallel", "Perpendicular": "Perpendicular", "Tangent": "Tangent",
    "Equal": "Equal", "Symmetric": "Symmetric", "Block": "Block", "Distance": "Distance",
    "DistanceX": "Horizontal distance", "DistanceY": "Vertical distance", "Radius": "Radius",
    "Diameter": "Diameter", "Angle": "Angle", "InternalAlignment": "Internal alignment",
}
UNITS = {"Distance": "mm", "DistanceX": "mm", "DistanceY": "mm", "Radius": "mm", "Diameter": "mm",
         "Angle": "deg"}


def constraint_label(c: Dict) -> str:
    """The name FreeCAD shows in the sketch's Constraints list."""
    return c.get("name") or "Constraint%d" % (int(c.get("i", 0)) + 1)


def _ref_text(ref: Sequence, shape: Sequence[Dict]) -> str:
    element, role = (list(ref) + ["", ""])[:2]
    if element == "origin":
        return "the origin (0, 0)"
    if element == "axis_h":
        return "the horizontal axis"
    if element == "axis_v":
        return "the vertical axis"
    if str(element).startswith("ext"):
        return "external geometry %s" % element[3:]
    try:
        e = shape[int(str(element)[1:])]
    except (ValueError, IndexError):
        return "element %s" % element
    kind = e.get("kind", "element")
    extra = " (construction)" if e.get("construction") else ""
    if kind == "line":
        if role == "start":
            return "point %s%s" % (_p(tuple(e["start"])), extra)
        if role == "end":
            return "point %s%s" % (_p(tuple(e["end"])), extra)
        return "line %s-%s%s" % (_p(tuple(e["start"])), _p(tuple(e["end"])), extra)
    if kind in ("circle", "arc") and "center" in e:
        if role == "center":
            return "%s centre %s%s" % (kind, _p(tuple(e["center"])), extra)
        return "%s at %s r %s%s" % (kind, _p(tuple(e["center"])), _f(e["radius"]), extra)
    if kind == "point" and "at" in e:
        return "point %s%s" % (_p(tuple(e["at"])), extra)
    return "%s %s%s" % (kind, role, extra) if role and role != "edge" else kind + extra


def _constraint_text(c: Dict, shape: Sequence[Dict], conflicting, redundant) -> str:
    kind = c.get("type", "")
    refs = [_ref_text(r, shape) for r in c.get("refs") or []]
    if kind == "Coincident" and len(refs) == 2 and refs[0] == refs[1]:
        what = "at " + refs[0]
    elif kind == "Symmetric" and len(refs) == 3:
        what = "%s and %s about %s" % tuple(refs)
    elif kind in UNITS and len(refs) == 2:
        what = "from %s to %s" % tuple(refs)
    elif kind in UNITS and len(refs) == 1:
        what = "of %s" % refs[0]
    else:
        what = ", ".join(refs)
    text = "%s: %s%s" % (constraint_label(c), TYPE_WORDS.get(kind, kind), " " + what if what else "")
    if "value" in c:
        text += " = %s %s" % (_f(c["value"]), UNITS.get(kind, ""))
    if c.get("expression"):
        text += ", set by formula =%s" % c["expression"].lstrip("=")
    flags = [w for w, on in (("reference only, does not drive", c.get("reference")),
                             ("turned off", c.get("inactive")),
                             ("CONFLICTING", c.get("i") in conflicting),
                             ("REDUNDANT", c.get("i") in redundant)) if on]
    return text.rstrip() + (" (%s)" % ", ".join(flags) if flags else "")


def describe_constraints(props: Dict) -> List[str]:
    """Lines about one sketch's constraints (empty when the plugin sent none)."""
    constraints = props.get("constraint_list") or []
    if not constraints:
        return []
    shape = props.get("shape") or []
    conflicting, redundant = set(props.get("conflicting") or []), set(props.get("redundant") or [])
    out = ["constraints (as named in the Constraints list):"]
    out += ["  " + _constraint_text(c, shape, conflicting, redundant) for c in constraints[:MAX_CONSTRAINT_LINES]]
    more = int(props.get("constraints") or len(constraints)) - min(len(constraints), MAX_CONSTRAINT_LINES)
    if more > 0:
        out.append("  ... %d more not listed" % more)
    return out
