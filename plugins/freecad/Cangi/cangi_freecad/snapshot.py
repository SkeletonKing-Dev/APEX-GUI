"""Read-only capture of a Sketcher sketch as an `apex.sketch/1` snapshot (plain dicts).

Call from the GUI thread. Nothing here modifies the document: no solve(), no recompute.
Geometry keys are g<index>, external geometry ext<k>, constraint keys c<index>; they are scoped to
one snapshot. Geometry Tag is passed through as host identity.
"""
import hashlib
import json
import time

SCHEMA = "apex.sketch/1"
GEO_UNDEF = -2000

KINDS = {
    "Coincident": "coincident", "Horizontal": "horizontal", "Vertical": "vertical",
    "DistanceX": "distance_x", "DistanceY": "distance_y", "Distance": "distance",
    "Radius": "radius", "Diameter": "diameter", "PointOnObject": "point_on_object",
    "Symmetric": "symmetric", "Equal": "equal", "Parallel": "parallel",
    "Perpendicular": "perpendicular", "Block": "block", "Angle": "angle", "Tangent": "tangent",
}
LENGTH = ("distance_x", "distance_y", "distance", "radius", "diameter")
ROLES = {0: "edge", 1: "start", 2: "end", 3: "center"}
CAPABILITIES = ["geometry", "constraints", "expressions", "dof", "solver_flags", "tags"]


def geo_key(geo_id, pos):
    """FreeCAD GeoId and PosId to (geometry key, role)."""
    if geo_id >= 0:
        return "g%d" % geo_id, ROLES.get(pos, "edge")
    if geo_id in (-1, -2):
        if pos in (1, 2, 3):
            return "origin", "point"
        return ("axis_h" if geo_id == -1 else "axis_v"), "edge"
    return "ext%d" % (-geo_id - 3), ROLES.get(pos, "edge")


def _xy(v):
    return [float(v.x), float(v.y)]


def geometry_record(key, geo, construction):
    name = type(geo).__name__
    tag = str(getattr(geo, "Tag", "")) or None
    if name == "LineSegment":
        kind, params = "line", {"start": _xy(geo.StartPoint), "end": _xy(geo.EndPoint)}
    elif name == "Circle":
        kind, params = "circle", {"center": _xy(geo.Center), "radius": float(geo.Radius)}
    elif name == "ArcOfCircle":
        kind, params = "arc", {"center": _xy(geo.Center), "radius": float(geo.Radius),
                               "start_angle": float(geo.FirstParameter),
                               "end_angle": float(geo.LastParameter)}
    elif name == "Point":
        kind, params = "point", {"at": [float(geo.X), float(geo.Y)]}
    else:
        kind, params = "unknown", {"native": name}
    return {"key": key, "kind": kind, "params": params, "construction": bool(construction), "tag": tag}


def _refs(c):
    out = []
    for geo_id, pos in ((c.First, c.FirstPos), (c.Second, c.SecondPos), (c.Third, c.ThirdPos)):
        if geo_id == GEO_UNDEF:
            continue
        g, role = geo_key(int(geo_id), int(pos))
        out.append({"geometry": g, "role": role})
    return out


def _expressions(sketch, names):
    """{constraint key: expression} from the ExpressionEngine, plus paths that were not understood."""
    out, unknown = {}, []
    for path, expr in getattr(sketch, "ExpressionEngine", []) or []:
        p = path.lstrip(".")
        key = None
        if p.startswith("Constraints[") and p.endswith("]"):
            key = "c%d" % int(p[len("Constraints["):-1])
        elif p.startswith("Constraints."):
            idx = names.get(p[len("Constraints."):])
            key = None if idx is None else "c%d" % idx
        if key is None:
            unknown.append(path)
        else:
            out[key] = expr
    return out, unknown


def constraint_records(sketch):
    names = {c.Name: i for i, c in enumerate(sketch.Constraints) if c.Name}
    exprs, unknown = _expressions(sketch, names)
    out = []
    for i, c in enumerate(sketch.Constraints):
        kind = KINDS.get(c.Type, "unknown")
        key = "c%d" % i
        if kind in LENGTH:
            value, unit = float(c.Value), "mm"
        elif kind == "angle":
            value, unit = float(c.Value), "rad"
        else:
            value, unit = None, None
        out.append({"key": key, "kind": kind, "native_type": c.Type, "refs": _refs(c),
                    "value": value, "unit": unit, "driving": bool(getattr(c, "Driving", True)),
                    "active": bool(getattr(c, "IsActive", True)), "name": c.Name or "",
                    "expression": exprs.get(key)})
    return out, unknown


def _indices(values):
    return ["c%d" % (int(n) - 1) for n in (values or [])]


def solver_record(sketch):
    dof = getattr(sketch, "DoF", None)
    return {"dof": None if dof is None else int(dof),
            "fully_constrained": getattr(sketch, "FullyConstrained", None),
            "conflicting": _indices(getattr(sketch, "ConflictingConstraints", [])),
            "redundant": _indices(getattr(sketch, "RedundantConstraints", [])),
            "malformed": _indices(getattr(sketch, "MalformedConstraints", []))}


def placement_record(sketch):
    try:
        placement = sketch.getGlobalPlacement()
    except Exception:
        placement = sketch.Placement
    return [float(v) for v in placement.toMatrix().A]


def content(sketch):
    """Geometry, constraints and what could not be captured. No identity or timing."""
    missing = []
    geometry = []
    for i, geo in enumerate(sketch.Geometry):
        try:
            construction = sketch.getConstruction(i)
        except Exception:
            construction = False
            missing.append("construction_flag")
        geometry.append(geometry_record("g%d" % i, geo, construction))
    external = list(getattr(sketch, "ExternalGeo", None) or [])[2:]
    for k, geo in enumerate(external):
        geometry.append(geometry_record("ext%d" % k, geo, True))
    constraints, unknown = constraint_records(sketch)
    if unknown:
        missing.append("expressions:" + ",".join(unknown))
    return {"geometry": geometry, "constraints": constraints, "missing": missing}


def digest(body):
    raw = json.dumps([body["geometry"], body["constraints"]], sort_keys=True, separators=(",", ":"))
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()


def capture(sketch, epoch, document, revision, action_seq, host_version, phase="committed",
            cause="commit", body=None):
    body = body or content(sketch)
    return {
        "schema": SCHEMA, "platform": "freecad", "host_version": host_version,
        "scope": {"epoch": epoch, "document": document, "sketch": sketch.Name},
        "revision": revision, "action_seq": action_seq, "captured_ns": time.monotonic_ns(),
        "phase": phase, "cause": cause, "label": getattr(sketch, "Label", sketch.Name),
        "units": "mm", "placement": placement_record(sketch),
        "geometry": body["geometry"], "constraints": body["constraints"],
        "solver": solver_record(sketch), "capabilities": list(CAPABILITIES),
        "complete": not any(m.startswith("expressions") for m in body["missing"]),
        "missing": body["missing"],
    }


class SnapshotTracker:
    """Per-sketch revision counters. Emits a snapshot only when content changed or a cause demands it.

    Revisions are monotonic per (document, sketch) for the plugin's lifetime; the epoch changes on
    every (re)connection so the brain can tell a resynchronization from a gap.
    """

    ALWAYS = ("check", "undo", "redo", "edit_enter", "edit_exit", "reconnect", "activate")

    def __init__(self, send, host_version, epoch_prefix=None):
        self.send = send
        self.host_version = host_version
        self.prefix = epoch_prefix or "%x" % (time.time_ns() & 0xFFFFFFFF)
        self.connection = 0
        self.seq = 0
        self._revision = {}
        self._digest = {}

    @property
    def epoch(self):
        return "%s.%d" % (self.prefix, self.connection)

    def revision_of(self, document, sketch_name):
        return self._revision.get((document, sketch_name))

    def reconnected(self):
        self.connection += 1
        self._digest.clear()

    def observe(self, sketch, document, phase="committed", cause="commit"):
        """Capture and send if needed. Returns the snapshot dict or None."""
        body = content(sketch)
        key = (document, sketch.Name)
        d = digest(body)
        if self._digest.get(key) == d and cause not in self.ALWAYS:
            return None
        self._digest[key] = d
        self._revision[key] = self._revision.get(key, 0) + 1
        self.seq += 1
        snap = capture(sketch, self.epoch, document, self._revision[key], self.seq,
                       self.host_version, phase, cause, body)
        self.send({"op": "snapshot", "snapshot": snap})
        return snap

    def closed(self, document, sketch_name=None):
        for key in [k for k in self._digest if k[0] == document and sketch_name in (None, k[1])]:
            del self._digest[key]
        self.send({"op": "scope_closed", "scope": {"epoch": self.epoch, "document": document,
                                                    "sketch": sketch_name}})
