"""Intervention policy: the only component that decides whether anything is shown.

Decision table (plan, "Intervention policy and feedback"):
  unsupported / stale / missing data / unfinished edit  -> silent; on request explain what is missing
  intent unknown or ambiguous                            -> silent; on request offer a clarification
  declared intent + verified violation or witness       -> warn (one finding per sketch, deduplicated)
  declared intent + no verified outcome                  -> show on request only
  inferred intent above the confidence gate + witness   -> warn (EXPERIMENTAL, on by default since
                                                            2026-12; set allow_inferred_warnings=False
                                                            for the plan's declared-only behaviour)
  inferred intent below the gate                         -> show on request
  free position, preserved, valid alternative            -> silent, clearing an earlier finding
"""
import threading
import time
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Tuple

from . import explain
from .contracts import Scope
from .diagnose import Diagnosis, TargetEvaluation
from .records import Finding, InterventionDecision

GRADE = {"violated": 2, "possible_violation": 1}


@dataclass
class PolicyConfig:
    allow_inferred_warnings: bool = True
    inferred_min_probability: float = 0.85
    inferred_min_margin: float = 0.3
    cooldown_s: float = 20.0
    finding_expiry_s: Optional[float] = None


@dataclass
class _ScopeState:
    active: Optional[Finding] = None
    dismissed: Dict[str, float] = field(default_factory=dict)  # equivalence -> time
    cleared: Dict[str, float] = field(default_factory=dict)    # equivalence -> time


class InterventionPolicy:
    def __init__(self, config: Optional[PolicyConfig] = None, clock: Callable[[], float] = time.monotonic):
        self.config = config or PolicyConfig()
        self._clock = clock
        self._lock = threading.Lock()
        self._scopes: Dict[Tuple[str, str], _ScopeState] = {}

    @staticmethod
    def _key(scope: Scope) -> Tuple[str, str]:
        # Dismissals survive reconnects (new epoch) for the same document and sketch.
        return scope.document, scope.sketch

    def _state(self, scope: Scope) -> _ScopeState:
        return self._scopes.setdefault(self._key(scope), _ScopeState())

    def active(self, scope: Scope) -> Optional[Finding]:
        with self._lock:
            st = self._scopes.get(self._key(scope))
            return st.active if st else None

    # ----- decisions -------------------------------------------------------------------------

    def decide(self, diagnosis: Diagnosis, on_request: bool = False) -> Tuple[InterventionDecision, Optional[Finding]]:
        """on_request: a learner-requested check (ignores dismissal and cooldown)."""
        snap = diagnosis.snapshot
        # Undo and redo deliberately restore a state; they are not flapping.
        deliberate = on_request or snap.cause in ("undo", "redo")
        scope, rev = snap.scope, snap.revision
        with self._lock:
            st = self._state(scope)
            previous = st.active

            def decision(action, reason, finding=None, message="", target=None):
                return InterventionDecision(scope, rev, action, reason, target or (finding.target if finding else None),
                                            finding.id if finding else None,
                                            previous.id if previous else None,
                                            self.config.finding_expiry_s, message)

            def clear_or(action, reason, message=""):
                if previous is not None:
                    st.active = None
                    st.cleared[previous.equivalence] = self._clock()
                    return decision("clear", reason, message=message), None
                return decision(action, reason, message=message), None

            ctx = diagnosis.context
            if not ctx.applicable:
                reason = "unsupported: " + "; ".join(ctx.unsupported)
                return clear_or("show_on_request" if on_request else "silent", reason,
                                explain.inconclusive("; ".join(ctx.unsupported)) if on_request else "")

            warnable: List[Tuple[TargetEvaluation, Finding]] = []
            requestable: List[TargetEvaluation] = []
            for ev in diagnosis.evaluations:
                if ev.finding is None:
                    continue
                if self._may_warn(ev):
                    warnable.append((ev, ev.finding))
                else:
                    requestable.append(ev)

            now = self._clock()
            candidates = []
            for ev, f in warnable:
                eq = f.equivalence
                if not on_request and eq in st.dismissed:
                    continue
                if (not deliberate and previous is None and eq in st.cleared
                        and now - st.cleared[eq] < self.config.cooldown_s):
                    continue
                candidates.append((ev, f))
            if candidates:
                ev, best = max(candidates, key=lambda p: (GRADE.get(p[1].status, 0), p[1].target == (previous.target if previous else None), p[1].target))
                if previous is not None and previous.equivalence == best.equivalence:
                    st.active = best
                    return decision("warn", "unchanged finding refreshed for revision %d" % rev, best), best
                st.active = best
                st.dismissed.pop(best.equivalence, None)
                reason = "%s intent and a %s result for %s" % (ev.belief.source, best.status.replace("_", " "), best.target)
                return decision("warn", reason, best), best

            if warnable:
                return clear_or("silent", "finding was dismissed or is cooling down")
            if requestable:
                ev = requestable[0]
                msg = "%s (intent inferred, p=%.2f; not shown automatically)" % (
                    ev.finding.hint["text"], max((ev.belief.probabilities or {}).values() or [0.0]))
                if on_request:
                    return clear_or("show_on_request", "inferred intent below the warning gate", msg)
                return clear_or("silent", "inferred intent below the warning gate")

            unknown = [ev for ev in diagnosis.evaluations if ev.status in ("no_intent", "expired")]
            probed = [ev for ev in diagnosis.evaluations if ev.status == "probed"]
            inconclusive = [ev for ev in probed if ev.result.outcome == "inconclusive"]
            if on_request:
                if inconclusive:
                    return clear_or("show_on_request", "probe inconclusive",
                                    explain.inconclusive(inconclusive[0].result.reason))
                if unknown:
                    ev = unknown[0]
                    rect = ctx.rectangle
                    offset = ev.center[0] - rect.x_left if (ev.center and rect) else None
                    return clear_or("clarify", "intent unknown for %s" % ev.target,
                                    explain.clarification("hole", offset))
                if probed:
                    ev = probed[0]
                    return clear_or("show_on_request", "relationship preserved",
                                    explain.confirmation(ev.belief.relationship, ev.result))
                free = [ev for ev in diagnosis.evaluations if ev.status == "not_checkable"]
                if free:
                    return clear_or("show_on_request", free[0].note,
                                    "Nothing to check: %s for %s." % (free[0].note, free[0].target))
            if inconclusive:
                return clear_or("silent", "probe inconclusive: " + inconclusive[0].result.reason)
            if unknown:
                return clear_or("silent", "intent unknown; clarification available on request")
            if probed:
                return clear_or("silent", "relationship preserved under the tested edit")
            return clear_or("silent", "nothing to check (free position or incomplete intent)")

    def _may_warn(self, ev: TargetEvaluation) -> bool:
        b = ev.belief
        if b.source == "declared":
            return True
        if b.source == "inferred" and self.config.allow_inferred_warnings:
            p = max((b.probabilities or {}).values() or [0.0])
            return (p >= self.config.inferred_min_probability and (b.margin or 0.0) >= self.config.inferred_min_margin
                    and "unsupported_context" not in b.flags)
        return False

    # ----- user and lifecycle events ---------------------------------------------------------

    def dismiss(self, scope: Scope, finding_id: Optional[str] = None) -> Optional[InterventionDecision]:
        with self._lock:
            st = self._state(scope)
            if st.active is None or (finding_id and st.active.id != finding_id):
                return None
            f = st.active
            st.active = None
            st.dismissed[f.equivalence] = self._clock()
            return InterventionDecision(scope, f.revision, "clear", "dismissed by the learner", f.target,
                                        None, f.id)

    def invalidate(self, scope: Scope, reason: str) -> Optional[InterventionDecision]:
        """Scope closed, reconnected or identity lost: drop the active finding.

        This is lifecycle, not changed evidence, so it does not start the flapping cooldown.
        """
        with self._lock:
            st = self._scopes.get(self._key(scope))
            if st is None or st.active is None:
                return None
            f = st.active
            st.active = None
            return InterventionDecision(scope, f.revision, "clear", reason, f.target, None, f.id)

    def reset(self) -> None:
        with self._lock:
            self._scopes.clear()
