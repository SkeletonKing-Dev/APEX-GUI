"""Composition root: wires the cangi pipeline to the APEX features that are switched on."""
import logging
from typing import Callable, Optional

from cangi.app import Pipeline
from cangi.schema import Event

log = logging.getLogger("apex.app")

GUIDE_OFF_TEXT = "Guide is off. Start apex run with --guide."


class ApexApp:
    """Owns the telemetry pipeline and the optional features attached to it."""

    def __init__(self, host: str = "127.0.0.1", port: int = 8765,
                 qcad_in: Optional[str] = None, qcad_out: Optional[str] = None,
                 chat=None, demo: bool = False,
                 on_event: Optional[Callable[[Event], None]] = None,
                 tick_s: float = 0.1):
        diagnoser = None
        if demo:
            from cangi.demo import demo_diagnoser
            diagnoser = demo_diagnoser
        self.pipeline = Pipeline(host=host, port=port, qcad_in=qcad_in, qcad_out=qcad_out,
                                 diagnoser=diagnoser, on_event=on_event, tick_s=tick_s)
        self.guide = None
        if chat is not None:
            from .guide import GuideService
            self.guide = GuideService(chat, self.pipeline.controller, self.pipeline.presenter)
            self.pipeline.add_event_listener(self.guide.on_event)
            self.pipeline.add_message_handler(self._guide_message)
        else:
            self.pipeline.add_message_handler(self._guide_off)

    def _guide_message(self, message: dict) -> bool:
        if message.get("op") != "guide":
            return False
        self.guide.handle_message(message)
        return True

    def _guide_off(self, message: dict) -> bool:
        if message.get("op") != "guide":
            return False
        if message.get("action") == "ask":
            self.pipeline.presenter.refresh({"state": "error", "text": GUIDE_OFF_TEXT})
        return True

    @property
    def hub_address(self):
        return self.pipeline.hub.address

    def start(self) -> None:
        self.pipeline.start()

    def stop(self) -> None:
        self.pipeline.stop()
