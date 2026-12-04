"""Public, JSON-only facade over the brain for user interfaces.

UIs (the local dashboard today, perhaps a richer FreeCAD dock later) depend on this module only.
Every method takes and returns plain JSON-compatible data, so a UI can move process or transport
without touching the brain.
"""
from typing import Callable, Dict, List, Optional

from . import exercises
from .check import run_fixtures
from .contracts import Scope
from .fixtures import DEMO_FIXTURES
from .graph import ConstraintGraph
from .service import DiagnosticService


class BrainAPI:
    def __init__(self, service: DiagnosticService):
        self.service = service

    # ----- live state ------------------------------------------------------------------------

    def state(self) -> Dict:
        view = self.service.snapshot_state()
        focus = self.service.state.focus
        view["view"] = self.scope_view(focus.to_dict()) if focus else None
        return view

    def scope_view(self, scope: Dict) -> Optional[Dict]:
        s = Scope.from_dict(scope)
        snap = self.service.state.latest(s)
        if snap is None:
            return None
        traces = [t for t in self.service.traces
                  if t["scope"]["document"] == s.document and t["scope"]["sketch"] == s.sketch]
        timeline = {}
        inferrer = self.service.inferrer
        if inferrer is not None and hasattr(inferrer, "timeline_for"):
            for hole in (traces[-1]["diagnosis"]["evaluations"] if traces else []):
                timeline[hole["target"]] = inferrer.timeline_for(s.key(), hole["target"])
        return {"scope": s.to_dict(), "snapshot": snap.to_dict(), "graph": ConstraintGraph(snap).to_dict(),
                "history": [a.to_dict() for a in self.service.state.history(s, continuous_only=False)][-40:],
                "trace": traces[-1] if traces else None, "intent_timeline": timeline,
                "intent_view": self.service.intent_view(s)}

    def context_text(self) -> str:
        """One or two lines about the active sketch for the guide's prompt (empty when none)."""
        focus = self.service.state.focus
        if focus is None:
            return ""
        snap = self.service.state.latest(focus)
        view = self.service.intent_view(focus) or {}
        parts = ["APEX: the learner is editing sketch %s in document %s" % (focus.sketch, focus.document)]
        if view.get("holes"):
            parts.append("%d hole(s); %s" % (len(view["holes"]), view.get("headline", "")))
        shown = self.service.policy.active(focus)
        if shown is not None:
            parts.append("current APEX hint: %s %s" % (shown.hint.get("title", ""), shown.hint.get("text", "")))
        if snap is not None and snap.solver.dof is not None:
            parts.append("%s degrees of freedom" % snap.solver.dof)
        return ". ".join(parts) + "."

    def traces(self, limit: int = 30) -> List[Dict]:
        return list(self.service.traces)[-limit:]

    def subscribe(self, listener: Callable[[Dict], None]) -> None:
        self.service.subscribe(listener)

    # ----- requests ----------------------------------------------------------------------------

    def send(self, message: Dict) -> bool:
        """Forward a protocol message (diagnostic actions, or snapshots from a simulated host)."""
        return self.service.handle_message(message)

    def settings(self, use_inferred: Optional[bool] = None,
                 allow_inferred_warnings: Optional[bool] = None) -> Dict:
        if use_inferred is not None:
            self.service.config.use_inferred = bool(use_inferred)
        if allow_inferred_warnings is not None:
            self.service.config.policy.allow_inferred_warnings = bool(allow_inferred_warnings)
        if use_inferred is not None or allow_inferred_warnings is not None:
            self.service.recheck_all()
        return self.service.snapshot_state()

    # ----- reference material ------------------------------------------------------------------

    def fixtures(self) -> List[Dict]:
        return [f.to_dict() for f in DEMO_FIXTURES]

    def run_fixtures(self, backend: str = "analytic") -> List[Dict]:
        rows = run_fixtures(backend)
        return [{k: r[k] for k in ("fixture", "outcome", "auto", "on_request", "finding", "pass")} for r in rows]

    def exercises(self) -> Dict:
        return exercises.available()

    def model_card(self) -> Optional[Dict]:
        inferrer = self.service.inferrer
        return inferrer.describe() if inferrer is not None and hasattr(inferrer, "describe") else None
