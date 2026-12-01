"""Reasoning records: intent beliefs, probe requests and results, findings and decisions.

Each record carries the scope and revision it was computed for, so stale work can be rejected at
publication and again at render time.
"""
import hashlib
import json
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional

from .contracts import Scope

CENTERED = "centered_between_sides"
FIXED_LEFT = "fixed_offset_from_left"
FIXED_RIGHT = "fixed_offset_from_right"
FREE = "free_position"
UNKNOWN = "unknown"
RELATIONS = (CENTERED, FIXED_LEFT, FIXED_RIGHT, FREE, UNKNOWN)
CHECKABLE = (CENTERED, FIXED_LEFT, FIXED_RIGHT)

RELATION_TEXT = {
    CENTERED: "stay centred between the left and right edges",
    FIXED_LEFT: "stay a fixed distance from the left edge",
    FIXED_RIGHT: "stay a fixed distance from the right edge",
    FREE: "be free to move",
    UNKNOWN: "(intent unknown)",
}

OUTCOMES = ("preserved", "violated", "possible_violation", "inconclusive")
ACTIONS = ("warn", "clarify", "show_on_request", "silent", "clear")


def digest(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


@dataclass(frozen=True)
class Relationship:
    """A design relationship on one target. Fixed offsets need their distance to be complete."""
    relation: str
    target: str
    distance_mm: Optional[float] = None

    @property
    def complete(self) -> bool:
        if self.relation in (FIXED_LEFT, FIXED_RIGHT):
            return self.distance_mm is not None
        return self.relation in RELATIONS

    @property
    def checkable(self) -> bool:
        return self.relation in CHECKABLE and self.complete

    def text(self) -> str:
        if self.relation in (FIXED_LEFT, FIXED_RIGHT) and self.distance_mm is not None:
            side = "left" if self.relation == FIXED_LEFT else "right"
            return "stay %g mm from the %s edge" % (self.distance_mm, side)
        return RELATION_TEXT.get(self.relation, self.relation)

    def to_dict(self) -> Dict:
        return asdict(self)


@dataclass
class IntentBelief:
    target: str
    source: str  # "declared" | "inferred" | "none"
    status: str  # "resolved" | "ambiguous" | "unknown" | "incomplete" | "expired"
    relationship: Optional[Relationship] = None
    probabilities: Optional[Dict[str, float]] = None
    margin: Optional[float] = None
    evidence: List[str] = field(default_factory=list)
    flags: List[str] = field(default_factory=list)
    model_version: Optional[str] = None

    @property
    def relation(self) -> str:
        return self.relationship.relation if self.relationship else UNKNOWN

    def to_dict(self) -> Dict:
        d = asdict(self)
        d["relation"] = self.relation
        return d


@dataclass
class ProbeRequest:
    scope: Scope
    revision: int
    rule: str
    rule_version: str
    target: str
    relationship: Relationship
    edit: Dict[str, Any]          # {"constraint", "name", "from", "to", "unit"}
    invariant: Dict[str, Any]     # {"predicate", "tolerance_mm"}
    backend: str = "analytic"
    budget_s: float = 2.0
    input_digest: str = ""

    @property
    def id(self) -> str:
        return digest([self.scope.key(), self.revision, self.rule, self.rule_version, self.target,
                       self.relationship.to_dict(), self.edit, self.input_digest])

    def to_dict(self) -> Dict:
        d = asdict(self)
        d["scope"] = self.scope.to_dict()
        d["id"] = self.id
        return d


@dataclass
class ProbeResult:
    request_id: str
    backend: str
    backend_version: str
    outcome: str
    baseline_ok: bool
    before: Dict[str, Any] = field(default_factory=dict)
    after: Dict[str, Any] = field(default_factory=dict)
    witness: Optional[Dict[str, Any]] = None
    residual: Optional[float] = None
    elapsed_s: float = 0.0
    reason: str = ""
    notes: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict:
        return asdict(self)


@dataclass
class Finding:
    scope: Scope
    revision: int
    rule: str
    rule_version: str
    target: str
    status: str
    intent_source: str
    relationship: Relationship
    facts: List[str]
    probe: Dict[str, Any]
    anchor: Dict[str, Any]
    hint: Dict[str, Any]

    @property
    def id(self) -> str:
        return digest([self.scope.key(), self.revision, self.rule, self.target, self.status])

    @property
    def equivalence(self) -> str:
        """Same rule, target, consequence: used for dismissal and cooldown across revisions."""
        after = self.probe.get("after", {})
        return digest([self.scope.document, self.scope.sketch, self.rule, self.target, self.status,
                       self.relationship.to_dict(), round(after.get("deviation_mm", 0.0), 3)])

    def to_dict(self) -> Dict:
        d = asdict(self)
        d["scope"] = self.scope.to_dict()
        d["id"] = self.id
        return d


@dataclass
class InterventionDecision:
    scope: Scope
    revision: int
    action: str
    reason: str
    target: Optional[str] = None
    finding_id: Optional[str] = None
    previous_finding_id: Optional[str] = None
    expiry_s: Optional[float] = None
    message: str = ""

    def to_dict(self) -> Dict:
        d = asdict(self)
        d["scope"] = self.scope.to_dict()
        return d
