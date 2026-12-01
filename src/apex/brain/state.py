"""State reducer: one coherent, revisioned view per sketch scope.

Snapshots replace state atomically. Duplicates and older revisions are rejected; a revision jump
is a gap (temporal continuity is lost, structural checks still run); a new connection epoch for the
same document and sketch is a resynchronisation. Semantic actions are derived by diffing the
accepted snapshot against the previous one and from the adapter's capture cause.
"""
import threading
from collections import deque
from dataclasses import dataclass, field
from typing import Deque, Dict, List, Optional, Tuple

from .contracts import Constraint, Scope, SemanticAction, SketchSnapshot

HISTORY = 200
CAUSE_ACTION = {"undo": "undo", "redo": "redo", "edit_enter": "edit_entered", "edit_exit": "edit_exited",
                "check": "check_requested", "reconnect": "resync"}


@dataclass
class Accepted:
    accepted: bool
    reason: str
    snapshot: Optional[SketchSnapshot] = None
    actions: List[SemanticAction] = field(default_factory=list)
    gap: bool = False
    resync: bool = False
    superseded: Optional[Scope] = None


@dataclass
class ScopeState:
    scope: Scope
    snapshot: SketchSnapshot
    history: Deque[SemanticAction] = field(default_factory=lambda: deque(maxlen=HISTORY))
    seq: int = 0
    continuity_from: int = 0   # revision since which the action history is continuous


def _moved(a, b, tol: float = 1e-6) -> bool:
    for key in set(a) | set(b):
        va, vb = a.get(key), b.get(key)
        if isinstance(va, (list, tuple)) and isinstance(vb, (list, tuple)):
            if any(abs(float(x) - float(y)) > tol for x, y in zip(va, vb)):
                return True
        elif isinstance(va, (int, float)) and isinstance(vb, (int, float)):
            if abs(va - vb) > tol:
                return True
        elif va != vb:
            return True
    return False


class StateStore:
    def __init__(self):
        self._lock = threading.Lock()
        self._scopes: Dict[Tuple[str, str], ScopeState] = {}
        self.focus: Optional[Scope] = None
        self.rejected = 0

    @staticmethod
    def _key(scope: Scope) -> Tuple[str, str]:
        return scope.document, scope.sketch

    def accept(self, snap: SketchSnapshot) -> Accepted:
        with self._lock:
            key = self._key(snap.scope)
            st = self._scopes.get(key)
            if st is not None and st.scope.epoch == snap.scope.epoch and snap.revision <= st.snapshot.revision:
                self.rejected += 1
                return Accepted(False, "stale or duplicate revision %d (have %d)" % (snap.revision, st.snapshot.revision))
            if st is None or st.scope.epoch != snap.scope.epoch:
                superseded = st.scope if st is not None else None
                st = ScopeState(snap.scope, snap, continuity_from=snap.revision)
                self._scopes[key] = st
                actions = [self._action(st, "resync", snap, detail={"cause": snap.cause})] if superseded else []
                actions += self._cause_actions(st, snap)
                return Accepted(True, "resync" if superseded else "first snapshot", snap, actions,
                                resync=superseded is not None, superseded=superseded)
            gap = snap.revision != st.snapshot.revision + 1
            previous = st.snapshot
            st.snapshot = snap
            actions = []
            if gap:
                st.continuity_from = snap.revision
                actions.append(self._action(st, "gap", snap, detail={"from": previous.revision, "to": snap.revision}))
            actions += self._cause_actions(st, snap)
            actions += self._diff(st, previous, snap)
            return Accepted(True, "gap" if gap else "next revision", snap, actions, gap=gap)

    def _action(self, st: ScopeState, category: str, snap: SketchSnapshot, entities=(), detail=None) -> SemanticAction:
        st.seq += 1
        a = SemanticAction(snap.scope, st.seq, category, snap.revision, list(entities), dict(detail or {}))
        st.history.append(a)
        return a

    def _cause_actions(self, st: ScopeState, snap: SketchSnapshot) -> List[SemanticAction]:
        cat = CAUSE_ACTION.get(snap.cause)
        return [self._action(st, cat, snap)] if cat else []

    def _diff(self, st: ScopeState, old: SketchSnapshot, new: SketchSnapshot) -> List[SemanticAction]:
        out = []

        def ident(g):
            return g.tag or g.key
        old_g = {ident(g): g for g in old.geometry}
        new_g = {ident(g): g for g in new.geometry}
        for k in new_g.keys() - old_g.keys():
            g = new_g[k]
            out.append(self._action(st, "geometry_added", new, [g.key], {"kind": g.kind, "construction": g.construction}))
        for k in old_g.keys() - new_g.keys():
            g = old_g[k]
            out.append(self._action(st, "geometry_removed", new, [g.key], {"kind": g.kind}))
        for k in old_g.keys() & new_g.keys():
            a, b = old_g[k], new_g[k]
            if a.kind == b.kind and _moved(a.params, b.params):
                out.append(self._action(st, "geometry_changed", new, [b.key], {"kind": b.kind}))

        def sig(c: Constraint):
            return (c.native_type, tuple((r.geometry, r.role) for r in c.refs))
        old_c: Dict[tuple, List[Constraint]] = {}
        for c in old.constraints:
            old_c.setdefault(sig(c), []).append(c)
        for c in new.constraints:
            bucket = old_c.get(sig(c))
            if bucket:
                prev = bucket.pop(0)
                changes = {}
                if prev.value != c.value:
                    changes["value"] = [prev.value, c.value]
                if prev.expression != c.expression:
                    changes["expression"] = [prev.expression, c.expression]
                if prev.driving != c.driving:
                    changes["driving"] = [prev.driving, c.driving]
                if prev.name != c.name:
                    changes["name"] = [prev.name, c.name]
                if changes:
                    out.append(self._action(st, "constraint_changed", new, [c.key] + [r.geometry for r in c.refs],
                                            dict(changes, kind=c.kind, name=c.name)))
            else:
                out.append(self._action(st, "constraint_added", new, [c.key] + [r.geometry for r in c.refs],
                                        {"kind": c.kind, "name": c.name, "value": c.value,
                                         "expression": c.expression}))
        for bucket in old_c.values():
            for c in bucket:
                out.append(self._action(st, "constraint_removed", new, [c.key] + [r.geometry for r in c.refs],
                                        {"kind": c.kind, "name": c.name}))
        return out

    # ----- queries and lifecycle -------------------------------------------------------------

    def get(self, scope: Scope) -> Optional[ScopeState]:
        with self._lock:
            st = self._scopes.get(self._key(scope))
            return st if st is not None and st.scope.epoch == scope.epoch else None

    def latest(self, scope: Scope) -> Optional[SketchSnapshot]:
        st = self.get(scope)
        return st.snapshot if st else None

    def is_current(self, scope: Scope, revision: int) -> bool:
        st = self.get(scope)
        return st is not None and st.snapshot.revision == revision

    def history(self, scope: Scope, continuous_only: bool = True) -> List[SemanticAction]:
        st = self.get(scope)
        if st is None:
            return []
        acts = list(st.history)
        if continuous_only:
            acts = [a for a in acts if a.revision >= st.continuity_from]
        return acts

    def close(self, document: str, sketch: Optional[str] = None) -> List[Scope]:
        with self._lock:
            gone = [k for k in self._scopes if k[0] == document and sketch in (None, k[1])]
            scopes = [self._scopes.pop(k).scope for k in gone]
            if self.focus and self._key(self.focus) in gone:
                self.focus = None
            return scopes

    def set_focus(self, scope: Optional[Scope]) -> None:
        with self._lock:
            self.focus = scope

    def scopes(self) -> List[Scope]:
        with self._lock:
            return [st.scope for st in self._scopes.values()]
