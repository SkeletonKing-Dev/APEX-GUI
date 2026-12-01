"""Declared intent: exercise requirements and explicit learner confirmations.

A declaration binds a relationship to a target in a scope. A newer declaration for the same scope
and target supersedes the older one. A declaration whose target no longer resolves is expired,
never silently re-targeted.
"""
import json
import threading
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

from ..contracts import Scope
from ..records import FIXED_LEFT, FREE, RELATIONS, UNKNOWN, IntentBelief, Relationship

ALL_HOLES = "all_holes"


class DeclarationError(ValueError):
    pass


@dataclass
class TaskDeclaration:
    relation: str
    target: str = ALL_HOLES
    distance_mm: Optional[float] = None
    document: Optional[str] = None
    sketch: Optional[str] = None
    trial_width_mm: Optional[float] = None
    trial_delta_mm: float = 20.0
    tolerance_mm: float = 0.01
    width_constraint: Optional[str] = None
    source: str = "exercise"       # "exercise" | "learner"
    exercise: str = ""
    title: str = ""
    seq: int = 0

    def __post_init__(self):
        if self.relation not in RELATIONS:
            raise DeclarationError("unknown relation %r" % self.relation)
        if self.tolerance_mm <= 0:
            raise DeclarationError("tolerance must be positive")

    def matches(self, scope: Scope) -> bool:
        return self.document in (None, scope.document) and self.sketch in (None, scope.sketch)

    def specificity(self) -> int:
        return (self.document is not None) + (self.sketch is not None) + 2 * (self.target != ALL_HOLES)

    def slot(self):
        return self.document, self.sketch, self.target

    def to_dict(self) -> Dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: Dict) -> "TaskDeclaration":
        known = {k: d[k] for k in cls.__dataclass_fields__ if k in d}
        try:
            return cls(**known)
        except TypeError as exc:
            raise DeclarationError(str(exc)) from exc


def load_exercise(path) -> TaskDeclaration:
    return TaskDeclaration.from_dict(json.loads(Path(path).read_text()))


class IntentStore:
    """Current declarations. Thread-safe; the service and the dashboard both write to it."""

    def __init__(self):
        self._lock = threading.Lock()
        self._decls: Dict[tuple, TaskDeclaration] = {}
        self._seq = 0

    def declare(self, decl: TaskDeclaration) -> TaskDeclaration:
        with self._lock:
            self._seq += 1
            decl.seq = self._seq
            self._decls[decl.slot()] = decl
            return decl

    def retract(self, document=None, sketch=None, target=ALL_HOLES) -> bool:
        with self._lock:
            return self._decls.pop((document, sketch, target), None) is not None

    def clear(self) -> None:
        with self._lock:
            self._decls.clear()

    def all(self) -> List[TaskDeclaration]:
        with self._lock:
            return sorted(self._decls.values(), key=lambda d: d.seq)

    def for_scope(self, scope: Scope) -> List[TaskDeclaration]:
        return [d for d in self.all() if d.matches(scope)]

    def lookup(self, scope: Scope, target: str) -> Optional[TaskDeclaration]:
        """Most specific declaration for this target; ties go to the newest."""
        candidates = [d for d in self.for_scope(scope) if d.target in (ALL_HOLES, target)]
        if not candidates:
            return None
        return max(candidates, key=lambda d: (d.specificity(), d.seq))

    def expired(self, scope: Scope, targets: List[str]) -> List[TaskDeclaration]:
        return [d for d in self.for_scope(scope) if d.target != ALL_HOLES and d.target not in targets]


def declared_belief(decl: Optional[TaskDeclaration], target: str) -> IntentBelief:
    if decl is None:
        return IntentBelief(target, "none", "unknown", None, flags=["no_declaration"])
    rel = Relationship(decl.relation, target, decl.distance_mm)
    evidence = ["%s declaration%s: %s" % (decl.source, (" (%s)" % decl.exercise) if decl.exercise else "",
                                          rel.text())]
    if decl.relation == UNKNOWN:
        return IntentBelief(target, "declared", "unknown", None, evidence=evidence)
    if not rel.complete:
        side = "left" if decl.relation == FIXED_LEFT else "right"
        return IntentBelief(target, "declared", "incomplete", rel, evidence=evidence,
                            flags=["missing_distance_from_%s" % side])
    status = "resolved"
    flags = ["deliberately_free"] if decl.relation == FREE else []
    return IntentBelief(target, "declared", status, rel, evidence=evidence, flags=flags)

