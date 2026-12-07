import logging
import threading
from typing import Callable, List, Optional

from . import logs
from .bus import EventBus
from .files import FileSink, FileTailIngest
from .hub import Hub
from .presenter import OverlayPresenter
from .protocol import log_config_frame
from .schema import Event
from .walkthrough import Diagnosis, WalkthroughController

log = logging.getLogger("cangi.app")

Diagnoser = Callable[[Event], Optional[Diagnosis]]
MessageHandler = Callable[[dict], bool]
"""Receives a plugin control message ({"op": ...}). Returns True when it handled the message."""
EventListener = Callable[[Event], None]


class Pipeline:
    """Plugins -> bus -> listeners and diagnoser -> walkthrough controller -> overlay frames -> plugins.

    The pipeline only moves telemetry and overlay frames. Features built on top of it (the APEX
    brain, the LLM guide) attach through add_message_handler and add_event_listener.
    """

    def __init__(self, host: str = "127.0.0.1", port: int = 8765,
                 qcad_in: Optional[str] = None, qcad_out: Optional[str] = None,
                 diagnoser: Optional[Diagnoser] = None,
                 on_event: Optional[EventListener] = None,
                 tick_s: float = 0.1):
        self.bus = EventBus()
        self.controller = WalkthroughController()
        self.hub = Hub(self.bus, host, port, on_message=self._on_message, greeting=log_config_frame)
        sinks = [self.hub]
        if qcad_out:
            sinks.append(FileSink(qcad_out))
        self.presenter = OverlayPresenter(self.controller, sinks)
        self._tails: List[FileTailIngest] = []
        if qcad_in:
            self._tails.append(FileTailIngest(self.bus, "qcad", qcad_in))
        self._diagnoser = diagnoser
        self._handlers: List[MessageHandler] = []
        self._listeners: List[EventListener] = [on_event] if on_event else []
        self._tick_s = tick_s
        self._stop = threading.Event()
        self._ticker = None
        self.bus.subscribe(self._handle)

    def add_message_handler(self, handler: MessageHandler) -> None:
        self._handlers.append(handler)

    def add_event_listener(self, listener: EventListener) -> None:
        self._listeners.append(listener)

    def _on_message(self, message: dict) -> None:
        if message.get("op") == "log":
            logs.forward(message)
            return
        for handler in list(self._handlers):
            try:
                if handler(message):
                    return
            except Exception:
                log.exception("message handler failed")
                return
        log.debug("unhandled message op=%r", message.get("op"))

    def _handle(self, event: Event) -> None:
        for listener in list(self._listeners):
            listener(event)
        changed = self.controller.on_event(event)
        if self._diagnoser:
            diagnosis = self._diagnoser(event)
            if diagnosis:
                changed = self.controller.handle_diagnosis(diagnosis) or changed
        if changed:
            self.presenter.refresh()

    def _tick_loop(self) -> None:
        while not self._stop.wait(self._tick_s):
            if self.controller.tick():
                self.presenter.refresh()

    def start(self) -> None:
        self._stop.clear()
        self.bus.start()
        self.hub.start()
        for t in self._tails:
            t.start()
        self._ticker = threading.Thread(target=self._tick_loop, name="cangi-tick", daemon=True)
        self._ticker.start()

    def stop(self) -> None:
        self._stop.set()
        if self._ticker:
            self._ticker.join(timeout=2)
        for t in self._tails:
            t.stop()
        self.hub.stop()
        self.bus.stop()
