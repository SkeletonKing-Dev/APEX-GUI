import json
import logging
import socketserver
import threading
import itertools
from typing import Callable, Dict, Optional, Set, Tuple

from .bus import EventBus
from .protocol import encode

log = logging.getLogger("cangi.hub")


class _Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


class _Client:
    def __init__(self, sock):
        self.sock = sock
        self._lock = threading.Lock()
        self.platform: Optional[str] = None     # from the client's first line that names one
        self.last_active = 0                    # order of its last line other than a log line (0: none yet)

    def send(self, data: bytes) -> bool:
        with self._lock:
            try:
                self.sock.sendall(data)
                return True
            except OSError:
                return False


class Hub:
    """TCP endpoint for plugins. Reads events into the bus and broadcasts overlay frames to every client."""

    def __init__(self, bus: EventBus, host: str = "127.0.0.1", port: int = 8765,
                 on_message: Optional[Callable[[dict], None]] = None,
                 greeting: Optional[Callable[[], Optional[dict]]] = None):
        """greeting() returns a message sent to every client when it connects (e.g. its log level)."""
        self.bus = bus
        self._on_message = on_message
        self._greeting = greeting
        self._clients: Set[_Client] = set()
        self._lock = threading.Lock()
        self._last: Optional[bytes] = None
        self._serving = False
        self._activity = itertools.count(1)     # orders activity exactly; a clock can tick too coarsely (Windows)
        hub = self

        class Handler(socketserver.StreamRequestHandler):
            def handle(self):
                hub._serve(self.request, self.rfile)

        self._server = _Server((host, port), Handler)

    @property
    def address(self) -> Tuple[str, int]:
        return self._server.server_address[:2]

    def start(self) -> None:
        self._serving = True
        threading.Thread(target=self._server.serve_forever, name="cangi-hub", daemon=True).start()

    def stop(self) -> None:
        if self._serving:
            self._server.shutdown()
            self._serving = False
        self._server.server_close()

    def send(self, frame: dict) -> None:
        data = encode(frame)
        with self._lock:
            self._last = data
            clients = list(self._clients)
        for c in clients:
            if not c.send(data):
                self._drop(c)

    def broadcast_control(self, frame: dict) -> None:
        """Send a control message without replacing the latest overlay for new clients."""
        data = encode(frame)
        with self._lock:
            clients = list(self._clients)
        for client in clients:
            if not client.send(data):
                self._drop(client)

    def client_count(self) -> int:
        with self._lock:
            return len(self._clients)

    def platforms(self) -> Dict[str, int]:
        """Connected CAD applications: {platform: order of its last activity, higher is more recent}.
        Activity is any event or message except log lines, so the highest is the application in use."""
        out: Dict[str, int] = {}
        with self._lock:
            for c in self._clients:
                if c.platform:
                    out[c.platform] = max(out.get(c.platform, 0), c.last_active)
        return out

    def _drop(self, client: _Client) -> None:
        with self._lock:
            self._clients.discard(client)

    def _serve(self, sock, rfile) -> None:
        client = _Client(sock)
        with self._lock:
            self._clients.add(client)
            last = self._last
        hello = None
        if self._greeting is not None:
            try:
                hello = self._greeting()
            except Exception:
                log.exception("greeting failed")
        if hello:
            client.send(encode(hello))
        if last:
            client.send(last)
        try:
            for line in rfile:
                self._ingest(line, client)
        except OSError:
            pass
        finally:
            self._drop(client)

    def _ingest(self, line: bytes, client: Optional[_Client] = None) -> None:
        try:
            raw = json.loads(line)
            if not isinstance(raw, dict):
                raise ValueError("not an object")
            if client is not None and isinstance(raw.get("platform"), str):
                client.platform = raw["platform"]
                if raw.get("op") != "log":
                    client.last_active = next(self._activity)
            if "op" in raw:
                self._dispatch(raw)
                return
            platform = raw.pop("platform")
        except (ValueError, KeyError) as exc:
            log.warning("bad line: %r", exc)
            return
        self.bus.publish(platform, raw)

    def _dispatch(self, message: dict) -> None:
        if self._on_message is None:
            return
        try:
            self._on_message(message)
        except Exception:
            log.exception("message handler failed")
