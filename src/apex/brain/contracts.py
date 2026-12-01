"""Versioned records exchanged by the adapter, the brain and its consumers.

Everything here is plain data with to_dict/from_dict so it can cross the wire, be replayed from
JSONL and be shown by the dashboard. Unknown values stay None; they are never coerced to 0 or
False. Entity keys are scoped to one snapshot; `tag` carries host identity when it is reliable.
"""
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional, Tuple

SNAPSHOT_SCHEMA = "apex.sketch/1"

GEOMETRY_KINDS = ("line", "circle", "arc", "point", "unknown")
ROLES = ("edge", "start", "end", "center", "point")
PHASES = ("committed", "editing")
CAUSES = ("commit", "undo", "redo", "edit_enter", "edit_exit", "check", "reconnect", "activate")

# Normalized constraint meanings. Native types that are not listed map to "unknown" and keep
# their native_type so capability checks can name them.
CONSTRAINT_KINDS = (
    "coincident", "horizontal", "vertical", "distance_x", "distance_y", "distance",
    "radius", "diameter", "point_on_object", "symmetric", "equal", "parallel",
    "perpendicular", "block", "angle", "tangent", "unknown",
)

# Special references that are not sketch geometry.
ORIGIN = "origin"
AXIS_H = "axis_h"
AXIS_V = "axis_v"


class ContractError(ValueError):
    """A record does not satisfy its contract."""


@dataclass(frozen=True)
class Scope:
    """Connection epoch, session-local document key and sketch key."""
    epoch: str
    document: str
    sketch: str

    def key(self) -> str:
        return "%s/%s/%s" % (self.epoch, self.document, self.sketch)

    def to_dict(self) -> Dict[str, str]:
        return {"epoch": self.epoch, "document": self.document, "sketch": self.sketch}

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "Scope":
        try:
            return cls(str(d["epoch"]), str(d["document"]), str(d["sketch"]))
        except (KeyError, TypeError) as exc:
            raise ContractError("scope needs epoch, document and sketch") from exc


@dataclass(frozen=True)
class Ref:
    """One ordered constraint reference: a geometry key and the role of the referenced part."""
    geometry: str
    role: str = "edge"

    def to_dict(self) -> Dict[str, str]:
        return {"geometry": self.geometry, "role": self.role}

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "Ref":
        role = d.get("role", "edge")
        if role not in ROLES:
            raise ContractError("unknown ref role %r" % role)
        return cls(str(d["geometry"]), role)


@dataclass
class Geometry:
    key: str
    kind: str
    params: Dict[str, Any] = field(default_factory=dict)
    construction: bool = False
    tag: Optional[str] = None

    def point(self, role: str) -> Optional[Tuple[float, float]]:
        p = self.params
        if self.kind == "line":
            return {"start": _xy(p.get("start")), "end": _xy(p.get("end")),
                    "center": _mid(p.get("start"), p.get("end"))}.get(role)
        if self.kind in ("circle", "arc") and role == "center":
            return _xy(p.get("center"))
        if self.kind == "point" and role in ("point", "start", "center"):
            return _xy(p.get("at"))
        return None

    def to_dict(self) -> Dict[str, Any]:
        return {"key": self.key, "kind": self.kind, "params": self.params,
                "construction": self.construction, "tag": self.tag}

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "Geometry":
        kind = d.get("kind", "unknown")
        if kind not in GEOMETRY_KINDS:
            kind = "unknown"
        g = cls(str(d["key"]), kind, dict(d.get("params") or {}), bool(d.get("construction", False)),
                d.get("tag"))
        _check_params(g)
        return g


@dataclass
class Constraint:
    key: str
    kind: str
    native_type: str
    refs: List[Ref] = field(default_factory=list)
    value: Optional[float] = None
    unit: Optional[str] = None
    driving: bool = True
    active: bool = True
    name: str = ""
    expression: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {"key": self.key, "kind": self.kind, "native_type": self.native_type,
                "refs": [r.to_dict() for r in self.refs], "value": self.value, "unit": self.unit,
                "driving": self.driving, "active": self.active, "name": self.name,
                "expression": self.expression}

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "Constraint":
        kind = d.get("kind", "unknown")
        if kind not in CONSTRAINT_KINDS:
            kind = "unknown"
        value = d.get("value")
        return cls(str(d["key"]), kind, str(d.get("native_type", kind)),
                   [Ref.from_dict(r) for r in d.get("refs", [])],
                   None if value is None else float(value), d.get("unit"),
                   bool(d.get("driving", True)), bool(d.get("active", True)),
                   str(d.get("name") or ""), d.get("expression"))


@dataclass
class SolverInfo:
    dof: Optional[int] = None
    fully_constrained: Optional[bool] = None
    conflicting: List[str] = field(default_factory=list)
    redundant: List[str] = field(default_factory=list)
    malformed: List[str] = field(default_factory=list)

    @property
    def status(self) -> str:
        if self.malformed:
            return "malformed"
        if self.conflicting:
            return "conflicting"
        if self.redundant:
            return "redundant"
        if self.dof is None and self.fully_constrained is None:
            return "unknown"
        return "ok"

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["status"] = self.status
        return d

    @classmethod
    def from_dict(cls, d: Optional[Dict[str, Any]]) -> "SolverInfo":
        d = d or {}
        dof = d.get("dof")
        fc = d.get("fully_constrained")
        return cls(None if dof is None else int(dof), None if fc is None else bool(fc),
                   [str(x) for x in d.get("conflicting", [])],
                   [str(x) for x in d.get("redundant", [])],
                   [str(x) for x in d.get("malformed", [])])


@dataclass
class SketchSnapshot:
    platform: str
    host_version: str
    scope: Scope
    revision: int
    action_seq: int
    captured_ns: int
    phase: str = "committed"
    cause: str = "commit"
    label: str = ""
    units: str = "mm"
    placement: Optional[List[float]] = None
    geometry: List[Geometry] = field(default_factory=list)
    constraints: List[Constraint] = field(default_factory=list)
    solver: SolverInfo = field(default_factory=SolverInfo)
    capabilities: List[str] = field(default_factory=list)
    complete: bool = True
    missing: List[str] = field(default_factory=list)
    schema: str = SNAPSHOT_SCHEMA

    def geometry_by_key(self) -> Dict[str, Geometry]:
        return {g.key: g for g in self.geometry}

    def constraint_by_key(self) -> Dict[str, Constraint]:
        return {c.key: c for c in self.constraints}

    def to_dict(self) -> Dict[str, Any]:
        return {"schema": self.schema, "platform": self.platform, "host_version": self.host_version,
                "scope": self.scope.to_dict(), "revision": self.revision,
                "action_seq": self.action_seq, "captured_ns": self.captured_ns,
                "phase": self.phase, "cause": self.cause, "label": self.label, "units": self.units,
                "placement": self.placement,
                "geometry": [g.to_dict() for g in self.geometry],
                "constraints": [c.to_dict() for c in self.constraints],
                "solver": self.solver.to_dict(), "capabilities": list(self.capabilities),
                "complete": self.complete, "missing": list(self.missing)}

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "SketchSnapshot":
        if not isinstance(d, dict):
            raise ContractError("snapshot must be an object")
        schema = d.get("schema")
        if schema != SNAPSHOT_SCHEMA:
            raise ContractError("unsupported snapshot schema %r (expected %s)" % (schema, SNAPSHOT_SCHEMA))
        try:
            snap = cls(
                platform=str(d["platform"]), host_version=str(d.get("host_version", "")),
                scope=Scope.from_dict(d["scope"]), revision=int(d["revision"]),
                action_seq=int(d.get("action_seq", d["revision"])),
                captured_ns=int(d.get("captured_ns", 0)),
                phase=str(d.get("phase", "committed")), cause=str(d.get("cause", "commit")),
                label=str(d.get("label", "")), units=str(d.get("units", "mm")),
                placement=d.get("placement"),
                geometry=[Geometry.from_dict(g) for g in d.get("geometry", [])],
                constraints=[Constraint.from_dict(c) for c in d.get("constraints", [])],
                solver=SolverInfo.from_dict(d.get("solver")),
                capabilities=[str(c) for c in d.get("capabilities", [])],
                complete=bool(d.get("complete", True)),
                missing=[str(m) for m in d.get("missing", [])])
        except ContractError:
            raise
        except (KeyError, TypeError, ValueError) as exc:
            raise ContractError("malformed snapshot: %s" % exc) from exc
        snap.validate()
        return snap

    def validate(self) -> None:
        if self.phase not in PHASES:
            raise ContractError("unknown phase %r" % self.phase)
        if self.cause not in CAUSES:
            raise ContractError("unknown cause %r" % self.cause)
        if self.units != "mm":
            raise ContractError("snapshot units must be canonical mm, got %r" % self.units)
        if self.revision < 0:
            raise ContractError("negative revision")
        if self.placement is not None and len(self.placement) != 16:
            raise ContractError("placement must be a 4x4 row-major matrix")
        keys = [g.key for g in self.geometry]
        if len(set(keys)) != len(keys):
            raise ContractError("duplicate geometry keys")
        known = set(keys) | {ORIGIN, AXIS_H, AXIS_V}
        ckeys = [c.key for c in self.constraints]
        if len(set(ckeys)) != len(ckeys):
            raise ContractError("duplicate constraint keys")
        for c in self.constraints:
            for r in c.refs:
                if r.geometry not in known and not r.geometry.startswith("ext"):
                    raise ContractError("constraint %s references unknown geometry %s" % (c.key, r.geometry))


ACTION_CATEGORIES = (
    "geometry_added", "geometry_removed", "geometry_changed", "constraint_added", "constraint_removed",
    "constraint_changed", "edit_entered", "edit_exited", "undo", "redo", "check_requested",
    "resync", "gap",
)


@dataclass
class SemanticAction:
    scope: Scope
    seq: int
    category: str
    revision: int
    entities: List[str] = field(default_factory=list)
    detail: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {"scope": self.scope.to_dict(), "seq": self.seq, "category": self.category,
                "revision": self.revision, "entities": list(self.entities), "detail": self.detail}


def _xy(v) -> Optional[Tuple[float, float]]:
    if v is None:
        return None
    return float(v[0]), float(v[1])


def _mid(a, b) -> Optional[Tuple[float, float]]:
    if a is None or b is None:
        return None
    return (float(a[0]) + float(b[0])) / 2.0, (float(a[1]) + float(b[1])) / 2.0


_REQUIRED_PARAMS = {"line": ("start", "end"), "circle": ("center", "radius"),
                    "arc": ("center", "radius", "start_angle", "end_angle"), "point": ("at",)}


def _check_params(g: Geometry) -> None:
    for name in _REQUIRED_PARAMS.get(g.kind, ()):
        if name not in g.params:
            raise ContractError("%s %s is missing %s" % (g.kind, g.key, name))
