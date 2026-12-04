"""Diagnostic service: scoped, revisioned, stale-safe orchestration of the brain.

Messages in (from plugins, the dashboard or a replay):
  {"op": "snapshot", "snapshot": {...}}                     committed sketch state
  {"op": "focus", "scope": {"epoch","document","sketch"}}   active sketch (sketch None = none)
  {"op": "scope_closed", "scope": {...}}                    document or sketch closed
  {"op": "diagnostic", "action": "intent" | "clear_intent" | "check" | "dismiss" | "feedback", ...}
  {"op": "rendered", "finding_id", "seq", "t_ns"}           HUD render acknowledgement

Out: HUD steps through a publish callback (always for exactly one scope), and trace records
for observers such as the dashboard. The steps are at most one finding, an optional short message,
and an "intent" step saying which intent the brain is using for the active sketch. One evaluation is pending per scope; the newest revision
wins. Results are dropped if the revision or the declared intent changed while they ran.
"""
import logging
import queue
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Callable, Deque, Dict, List, Optional

from . import diagnose, explain
from .contracts import ContractError, Scope, SketchSnapshot
from .intent.declared import ALL_HOLES, DeclarationError, IntentStore, TaskDeclaration, declared_belief
from .intent.summary import summarize
from .policy import InterventionPolicy, PolicyConfig
from .records import Finding, IntentBelief, InterventionDecision, ProbeResult
from .state import StateStore

log = logging.getLogger("apex.brain")

STEP_PREFIX = "diag:"
WARN_LIFETIME_S = 3600.0
MESSAGE_LIFETIME_S = 25.0

Publish = Callable[[List[dict]], None]
"""Replace every diagnostic HUD step with this list (dicts in cangi Step shape)."""
Listener = Callable[[dict], None]


class Inferrer:
    """Interface for the learned intent model (see apex.brain.intent.learned)."""
    version = "none"

    def observe(self, snapshot: SketchSnapshot, history: list, gap: bool = False) -> None:
        """Called once for every accepted committed snapshot, in order."""

    def belief(self, snapshot: SketchSnapshot, target: str, history: list) -> IntentBelief:
        raise NotImplementedError


@dataclass
class Job:
    scope: Scope
    revision: int
    on_request: bool
    trigger: str
    received_ns: int
    intent_version: int
    capture_ns: int = 0


@dataclass
class ServiceConfig:
    backend: str = "analytic"
    feedback_level: str = explain.DEFAULT_LEVEL
    use_inferred: bool = True
    policy: PolicyConfig = field(default_factory=PolicyConfig)
    max_traces: int = 100


class DiagnosticService:
    def __init__(self, publish: Publish, config: Optional[ServiceConfig] = None,
                 inferrer: Optional[Inferrer] = None, synchronous: bool = False,
                 recorder: Optional[Callable[[dict], None]] = None):
        self.config = config or ServiceConfig()
        self.publish = publish
        self.inferrer = inferrer
        self.state = StateStore()
        self.intents = IntentStore()
        self.policy = InterventionPolicy(self.config.policy)
        self.synchronous = synchronous
        self._recorder = recorder
        self._listeners: List[Listener] = []
        self._lock = threading.RLock()
        self._pending: Dict[tuple, Job] = {}
        self._wake: "queue.Queue[tuple]" = queue.Queue()
        self._intent_version = 0
        self._shown: Optional[Finding] = None
        self._shown_at_ns = 0
        self._message: Optional[InterventionDecision] = None
        self._message_until = 0.0
        self._intent_views: Dict[tuple, dict] = {}
        self.last_steps: List[dict] = []
        self.traces: Deque[dict] = deque(maxlen=self.config.max_traces)
        self.render_acks: Deque[dict] = deque(maxlen=200)
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._trace_seq = 0
        if recorder:
            recorder({"config": self.describe_config()})

    # ----- lifecycle ---------------------------------------------------------------------------

    def start(self) -> None:
        if self.synchronous or self._thread:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="apex-brain", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.put(None)
        if self._thread:
            self._thread.join(timeout=3)
            self._thread = None

    def subscribe(self, listener: Listener) -> None:
        self._listeners.append(listener)

    def _emit(self, record: dict) -> None:
        for fn in list(self._listeners):
            try:
                fn(record)
            except Exception:
                log.exception("trace listener failed")

    # ----- messages ----------------------------------------------------------------------------

    def handle_message(self, message: dict) -> bool:
        op = message.get("op")
        if op not in ("snapshot", "focus", "scope_closed", "diagnostic", "rendered"):
            return False
        received = time.monotonic_ns()
        if self._recorder and op != "rendered":
            self._recorder({"t_ns": received, "message": message})
        try:
            if op == "snapshot":
                self._on_snapshot(message.get("snapshot"), received)
            elif op == "focus":
                self._on_focus(message.get("scope"))
            elif op == "scope_closed":
                self._on_closed(message.get("scope") or {})
            elif op == "diagnostic":
                self._on_diagnostic(message, received)
            else:
                self._on_rendered(message, received)
        except (ContractError, DeclarationError) as exc:
            log.warning("rejected %s message: %s", op, exc)
            self._emit({"type": "rejected", "op": op, "reason": str(exc)})
        return True

    def _on_snapshot(self, raw, received: int) -> None:
        snap = SketchSnapshot.from_dict(raw)
        result = self.state.accept(snap)
        self._emit({"type": "snapshot", "scope": snap.scope.to_dict(), "revision": snap.revision,
                    "accepted": result.accepted, "reason": result.reason, "cause": snap.cause,
                    "phase": snap.phase, "actions": [a.to_dict() for a in result.actions]})
        if not result.accepted:
            return
        if result.superseded is not None:
            self._invalidate(result.superseded, "reconnected; waiting for fresh state")
        if self.inferrer is not None:
            try:
                self.inferrer.observe(snap, self.state.history(snap.scope), gap=result.gap or result.resync)
            except Exception:
                log.exception("intent model update failed")
        if self.state.focus is None or self._same_sketch(self.state.focus, snap.scope):
            self.state.set_focus(snap.scope)
        self._submit(Job(snap.scope, snap.revision, snap.cause == "check", snap.cause, received,
                         self._intent_version, snap.captured_ns))

    def _on_focus(self, raw) -> None:
        if not raw or not raw.get("sketch"):
            self.state.set_focus(None)
            self._message = None
            self._render(None)
            self._emit({"type": "focus", "scope": None})
            return
        scope = Scope.from_dict(raw)
        self.state.set_focus(scope)
        self._emit({"type": "focus", "scope": scope.to_dict()})
        self._render(self.policy.active(scope))

    def _on_closed(self, raw) -> None:
        document, sketch = raw.get("document"), raw.get("sketch")
        if not document:
            return
        for scope in self.state.close(document, sketch):
            self._invalidate(scope, "document or sketch closed")
        for key in [k for k in self._intent_views if k[0] == document and sketch in (None, k[1])]:
            del self._intent_views[key]
        with self._lock:
            for key in [k for k in self._pending if k[0] == document and sketch in (None, k[1])]:
                del self._pending[key]
        self._emit({"type": "closed", "document": document, "sketch": sketch})

    def _on_diagnostic(self, msg: dict, received: int) -> None:
        action = msg.get("action")
        scope = Scope.from_dict(msg["scope"]) if msg.get("scope") else self.state.focus
        if action == "intent":
            decl = TaskDeclaration(
                msg["relation"], target=msg.get("target", ALL_HOLES), distance_mm=msg.get("distance_mm"),
                document=scope.document if (scope and msg.get("scoped", True)) else None,
                sketch=scope.sketch if (scope and msg.get("scoped", True)) else None,
                trial_width_mm=msg.get("trial_width_mm"), source=msg.get("source", "learner"),
                exercise=msg.get("exercise", ""), title=msg.get("title", ""),
                width_constraint=msg.get("width_constraint"))
            self.declare(decl)
        elif action == "clear_intent":
            self.intents.clear()
            self._bump_intent()
        elif action == "check" and scope is not None:
            snap = self.state.latest(scope)
            if snap is not None:
                self._submit(Job(scope, snap.revision, True, "check", received, self._intent_version,
                                 snap.captured_ns))
        elif action == "dismiss" and scope is not None:
            decision = self.policy.dismiss(scope, msg.get("finding_id"))
            if decision:
                self._render(None)
                self._emit({"type": "decision", "decision": decision.to_dict()})
        elif action == "feedback":
            level = msg.get("level")
            if level in explain.LEVELS:
                self.config.feedback_level = level
                self._render(self._shown)
                self._emit({"type": "settings", "feedback_level": level})

    def _on_rendered(self, msg: dict, received: int) -> None:
        ack = {"finding_id": msg.get("finding_id"), "seq": msg.get("seq"), "t_ns": msg.get("t_ns"),
               "received_ns": received}
        if self._shown and msg.get("finding_id") == self._shown.id and msg.get("t_ns"):
            ack["publish_to_render_ms"] = (int(msg["t_ns"]) - self._shown_at_ns) / 1e6
        self.render_acks.append(ack)
        self._emit({"type": "rendered", **ack})

    # ----- intent ------------------------------------------------------------------------------

    def declare(self, decl: TaskDeclaration) -> TaskDeclaration:
        decl = self.intents.declare(decl)
        self._bump_intent()
        return decl

    def _bump_intent(self) -> None:
        with self._lock:
            self._intent_version += 1
        self._emit({"type": "intents", "declarations": [d.to_dict() for d in self.intents.all()]})
        self.recheck_all("intent_changed")

    def recheck_all(self, trigger: str = "settings_changed") -> None:
        """Re-evaluate the latest revision of every sketch (after an intent or settings change)."""
        for scope in self.state.scopes():
            snap = self.state.latest(scope)
            if snap is not None:
                self._submit(Job(scope, snap.revision, False, trigger, time.monotonic_ns(),
                                 self._intent_version, snap.captured_ns))

    def belief_for(self, snap: SketchSnapshot, target: str) -> IntentBelief:
        decl = self.intents.lookup(snap.scope, target)
        if decl is not None:
            return declared_belief(decl, target)
        if self.inferrer is not None and self.config.use_inferred:
            return self.inferrer.belief(snap, target, self.state.history(snap.scope))
        return declared_belief(None, target)

    # ----- evaluation --------------------------------------------------------------------------

    def _submit(self, job: Job) -> None:
        key = (job.scope.document, job.scope.sketch)
        with self._lock:
            prev = self._pending.get(key)
            if prev is not None and prev.revision == job.revision:
                job.on_request = job.on_request or prev.on_request
            self._pending[key] = job
        if self.synchronous:
            self._drain()
        else:
            self._wake.put(key)

    def _run(self) -> None:
        while not self._stop.is_set():
            key = self._wake.get()
            if key is None:
                continue
            self._drain()

    def _drain(self) -> None:
        while True:
            with self._lock:
                if not self._pending:
                    return
                key = next(iter(self._pending))
                job = self._pending.pop(key)
            try:
                self._evaluate(job)
            except Exception:
                log.exception("evaluation failed")

    def _evaluate(self, job: Job) -> None:
        t_start = time.monotonic_ns()
        snap = self.state.latest(job.scope)
        if snap is None:
            return
        if snap.revision != job.revision:
            job.revision = snap.revision          # newest revision takes priority
        diag = diagnose.run(snap, lambda t: self.belief_for(snap, t),
                            lambda t: self.intents.lookup(snap.scope, t),
                            backend=self.config.backend, level=self.config.feedback_level,
                            width_constraint=self._width_constraint(snap))
        t_diag = time.monotonic_ns()
        stale = None
        if not self.state.is_current(job.scope, job.revision):
            stale = "a newer revision arrived while evaluating"
        elif job.intent_version != self._intent_version:
            stale = "the declared intent changed while evaluating"
        if stale:
            self._trace(job, diag, None, None, t_start, t_diag, stale)
            return
        decision, finding = self.policy.decide(diag, on_request=job.on_request)
        focused = self.state.focus is None or self._same_sketch(self.state.focus, job.scope)
        view = summarize(diag, self.intents.lookup(snap.scope, ALL_HOLES),
                         self.config.policy.allow_inferred_warnings)
        key = (job.scope.document, job.scope.sketch)
        changed = self._intent_views.get(key) != view
        self._intent_views[key] = view
        if focused:
            if decision.action in ("warn", "clear"):
                self._render(finding)
            elif decision.action in ("clarify", "show_on_request") and decision.message:
                self._render(self.policy.active(job.scope), message=decision)
            elif changed:
                self._render(self._shown, keep_message=True)
        if changed:
            self._emit({"type": "intent_view", **view})
        self._trace(job, diag, decision, finding, t_start, t_diag, None, focused)

    def _width_constraint(self, snap: SketchSnapshot) -> Optional[str]:
        for d in self.intents.for_scope(snap.scope):
            if d.width_constraint:
                return d.width_constraint
        return None

    def _invalidate(self, scope: Scope, reason: str) -> None:
        decision = self.policy.invalidate(scope, reason)
        if self._shown is not None and self._same_sketch(self._shown.scope, scope):
            self._render(None)
        if decision:
            self._emit({"type": "decision", "decision": decision.to_dict()})

    # ----- HUD output --------------------------------------------------------------------------

    @staticmethod
    def _same_sketch(a: Scope, b: Scope) -> bool:
        return a.document == b.document and a.sketch == b.sketch

    def intent_view(self, scope: Optional[Scope]) -> Optional[dict]:
        if scope is None:
            return None
        return self._intent_views.get((scope.document, scope.sketch))

    def _render(self, finding: Optional[Finding], message: Optional[InterventionDecision] = None,
                keep_message: bool = False) -> None:
        """Publish the complete diagnostic step set: at most one finding, an optional message and
        the intent in use for the active sketch. keep_message re-sends a still-current message."""
        now = time.monotonic()
        if message is not None:
            self._message, self._message_until = message, now + MESSAGE_LIFETIME_S
        elif not keep_message or now >= self._message_until:
            self._message = None
        message = self._message
        steps = []
        if finding is not None:
            hint = finding.hint
            if hint.get("level") != self.config.feedback_level:
                hint = explain.hint(finding.relationship, ProbeResult(**finding.probe), self.config.feedback_level)
                finding.hint = hint
            route = dict(finding.scope.to_dict(), revision=finding.revision)
            steps.append({"id": STEP_PREFIX + "region", "kind": "region", "priority": 9,
                          "lifetime_s": WARN_LIFETIME_S,
                          "payload": {"space": "sketch", "center": finding.anchor["center"],
                                      "radius": finding.anchor["radius"], "text": hint["title"],
                                      "scope": route, "finding_id": finding.id}})
            steps.append({"id": STEP_PREFIX + "panel", "kind": "panel", "priority": 6,
                          "lifetime_s": WARN_LIFETIME_S,
                          "payload": {"lines": [hint["title"], hint["text"]], "scope": route,
                                      "finding_id": finding.id, "dismissable": True,
                                      "status": finding.status}})
        if message is not None:
            route = dict(message.scope.to_dict(), revision=message.revision)
            steps.append({"id": STEP_PREFIX + "message", "kind": "panel", "priority": 5,
                          "lifetime_s": MESSAGE_LIFETIME_S,
                          "payload": {"lines": [message.message], "scope": route,
                                      "action": message.action}})
        focus = self.state.focus
        view = self.intent_view(focus)
        if view is not None:
            route = {"epoch": focus.epoch, "document": focus.document, "sketch": focus.sketch}
            steps.append({"id": STEP_PREFIX + "intent", "kind": "intent", "priority": 1,
                          "lifetime_s": WARN_LIFETIME_S, "payload": dict(view, scope=route)})
        self._shown = finding
        self._shown_at_ns = time.monotonic_ns()
        self.last_steps = steps
        self.publish(steps)
        self._emit({"type": "hud", "steps": steps, "finding_id": finding.id if finding else None,
                    "t_ns": self._shown_at_ns})

    # ----- traces ------------------------------------------------------------------------------

    def _trace(self, job: Job, diag: diagnose.Diagnosis, decision: Optional[InterventionDecision],
               finding: Optional[Finding], t_start: int, t_diag: int, stale: Optional[str],
               focused: bool = False) -> None:
        t_end = time.monotonic_ns()
        self._trace_seq += 1
        timings = dict(diag.timings_ms)
        timings["queue"] = (t_start - job.received_ns) / 1e6
        timings["diagnose"] = (t_diag - t_start) / 1e6
        timings["policy_and_publish"] = (t_end - t_diag) / 1e6
        timings["receive_to_decision"] = (t_end - job.received_ns) / 1e6
        if job.capture_ns and job.scope.epoch != "sim":
            timings["capture_to_decision"] = (t_end - job.capture_ns) / 1e6
        record = {"type": "trace", "seq": self._trace_seq, "scope": job.scope.to_dict(),
                  "revision": job.revision, "trigger": job.trigger, "on_request": job.on_request,
                  "stale": stale, "focused": focused, "timings_ms": timings,
                  "diagnosis": diag.to_dict(),
                  "decision": decision.to_dict() if decision else None,
                  "finding": finding.to_dict() if finding else None,
                  "beliefs": {e.target: e.belief.to_dict() for e in diag.evaluations}}
        self.traces.append(record)
        if self._recorder:
            self._recorder({"t_ns": t_end, "decision": record["decision"], "stale": stale,
                            "scope": record["scope"], "revision": job.revision,
                            "outcomes": {e.target: (e.result.outcome if e.result else e.status)
                                         for e in diag.evaluations}})
        self._emit(record)

    def describe_config(self) -> dict:
        """What a replay needs to rebuild an equivalent brain."""
        return {"backend": self.config.backend, "use_inferred": self.config.use_inferred,
                "allow_inferred_warnings": self.config.policy.allow_inferred_warnings,
                "inferrer": getattr(self.inferrer, "version", None) if self.inferrer else None,
                "intent_variant": getattr(self.inferrer, "variant", None) if self.inferrer else None}

    def snapshot_state(self) -> dict:
        """Current view for dashboards: scopes, focus, intents, active findings, settings."""
        scopes = []
        for scope in self.state.scopes():
            snap = self.state.latest(scope)
            active = self.policy.active(scope)
            scopes.append({"scope": scope.to_dict(), "revision": snap.revision if snap else None,
                           "label": snap.label if snap else "", "platform": snap.platform if snap else "",
                           "active_finding": active.to_dict() if active else None})
        return {"scopes": scopes, "focus": self.state.focus.to_dict() if self.state.focus else None,
                "declarations": [d.to_dict() for d in self.intents.all()],
                "feedback_level": self.config.feedback_level, "backend": self.config.backend,
                "inferrer": getattr(self.inferrer, "version", None) if self.inferrer else None,
                "use_inferred": self.config.use_inferred,
                "allow_inferred_warnings": self.config.policy.allow_inferred_warnings,
                "shown_finding": self._shown.id if self._shown else None,
                "intent_view": self.intent_view(self.state.focus),
                "hud_steps": list(self.last_steps)}
