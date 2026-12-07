"""Composition root: wires the cangi pipeline to the APEX features that are switched on."""
import logging
from typing import Callable, Optional

from cangi.app import Pipeline
from cangi.schema import Event
from cangi.walkthrough import Step

from .brain.service import STEP_PREFIX, DiagnosticService, ServiceConfig

log = logging.getLogger("apex.app")

from .guide.api import OFF_TEXT as GUIDE_OFF_TEXT


class ApexApp:
    """Owns the telemetry pipeline and the optional features attached to it."""

    def __init__(self, host: str = "127.0.0.1", port: int = 8765,
                 qcad_in: Optional[str] = None, qcad_out: Optional[str] = None,
                 chat=None, demo: bool = False,
                 on_event: Optional[Callable[[Event], None]] = None,
                 tick_s: float = 0.1, brain: bool = True,
                 brain_config: Optional[ServiceConfig] = None, inferrer=None,
                 record: Optional[str] = None, dashboard_port: Optional[int] = None,
                 knowledge=None, guide_backend: str = "", guide_level: str = "basic",
                 transcribe: Optional[Callable[[bytes], str]] = None):
        diagnoser = None
        if demo:
            from cangi.demo import demo_diagnoser
            diagnoser = demo_diagnoser
        self.pipeline = Pipeline(host=host, port=port, qcad_in=qcad_in, qcad_out=qcad_out,
                                 diagnoser=diagnoser, on_event=on_event, tick_s=tick_s)
        self.recorder = None
        self.brain = None
        if brain:
            if record:
                from .brain.replay import Recorder
                self.recorder = Recorder(record)
            self.brain = DiagnosticService(self._publish_diagnostics, brain_config, inferrer,
                                           recorder=self.recorder)
            self.pipeline.add_message_handler(self.brain.handle_message)
        self.guide = None
        if chat is not None:
            from .guide import GuideService
            context = None
            if self.brain is not None:
                from .brain.api import BrainAPI
                context = BrainAPI(self.brain).context_text
            self.guide = GuideService(chat, self.pipeline.controller, self.pipeline.presenter,
                                      knowledge=knowledge, backend=guide_backend, extra_context=context,
                                      level=guide_level, transcribe=transcribe)
            self.pipeline.add_event_listener(self.guide.on_event)
            self.pipeline.add_message_handler(self._guide_message)
        else:
            self.pipeline.add_message_handler(self._guide_off)
        self.pipeline.add_message_handler(self._cad_state)
        self.pipeline.add_message_handler(self._cad_commands)
        self.dashboard = None
        if dashboard_port is not None and self.brain is not None:
            from .brain.api import BrainAPI
            from .dashboard.server import Dashboard
            from .guide.api import DisabledGuide, GuideAPI
            guide_api = GuideAPI(self.guide) if self.guide else DisabledGuide()
            self.dashboard = Dashboard(BrainAPI(self.brain), port=dashboard_port, guide=guide_api)

    def _guide_message(self, message: dict) -> bool:
        if message.get("op") != "guide":
            return False
        self.guide.handle_message(message)
        return True

    def _cad_state(self, message: dict) -> bool:
        """Full CAD state from a plugin (on connect and after changes): context for the guide."""
        if message.get("op") != "cad_state":
            return False
        if self.guide is not None:
            self.guide.context.set_state(str(message.get("platform") or "freecad"), message.get("state"),
                                         str(message.get("reason") or "change"))
        return True

    def _cad_commands(self, message: dict) -> bool:
        """The commands a plugin's application has (on connect): the guide's tool list for it."""
        if message.get("op") != "cad_commands":
            return False
        if self.guide is not None:
            self.guide.set_commands(str(message.get("platform") or "freecad"), message)
        return True

    def _guide_off(self, message: dict) -> bool:
        if message.get("op") != "guide":
            return False
        if message.get("action") in ("ask", "ask_audio"):
            self.pipeline.presenter.refresh({"state": "error", "text": GUIDE_OFF_TEXT})
        return True

    def _publish_diagnostics(self, steps) -> None:
        objs = [Step(s["id"], s["kind"], s["priority"], s["lifetime_s"], s["payload"]) for s in steps]
        self.pipeline.controller.queue.replace_prefix(STEP_PREFIX, objs)
        self.pipeline.presenter.refresh()

    @property
    def hub_address(self):
        return self.pipeline.hub.address

    def start(self) -> None:
        if self.brain:
            self.brain.start()
        self.pipeline.start()
        if self.dashboard:
            self.dashboard.start()

    def stop(self) -> None:
        if self.dashboard:
            self.dashboard.stop()
        self.pipeline.stop()
        if self.brain:
            self.brain.stop()
        if self.recorder:
            self.recorder.close()
