"""Local presentation dashboard: static UI + JSON API + Server-Sent Events. Standard library only.

The dashboard depends on apex.brain.api, apex.guide.api (and the simulated host) only, so it can be replaced or
moved into the FreeCAD dock without changing the brain. It binds to 127.0.0.1 and loads no
external resources, so it works in the offline demo.
"""
import json
import logging
import queue
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Optional
from urllib.parse import parse_qs, urlparse

from apex.brain.api import BrainAPI
from apex.guide.api import DisabledGuide
from apex.hosts.sim import SimHost

log = logging.getLogger("apex.dashboard")
STATIC = Path(__file__).with_name("static")
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml"}
FORWARDED = ("trace", "snapshot", "hud", "focus", "decision", "intents", "rendered", "settings", "closed",
             "rejected", "intent_view", "chat")


class Dashboard:
    def __init__(self, api: BrainAPI, host: str = "127.0.0.1", port: int = 8770, guide=None):
        self.api = api
        self.guide = guide or DisabledGuide()
        self.sim = SimHost(api.send)
        self._clients = set()
        self._lock = threading.Lock()
        api.subscribe(self._broadcast)
        self.guide.subscribe(self._broadcast)
        dashboard = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, fmt, *args):
                log.debug(fmt, *args)

            def do_GET(self):
                dashboard._get(self)

            def do_POST(self):
                dashboard._post(self)

        self._server = ThreadingHTTPServer((host, port), Handler)
        self._server.daemon_threads = True
        self._thread: Optional[threading.Thread] = None

    @property
    def url(self) -> str:
        host, port = self._server.server_address[:2]
        return "http://%s:%d/" % (host, port)

    def start(self) -> None:
        self._thread = threading.Thread(target=self._server.serve_forever, name="apex-dashboard", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        with self._lock:
            for q in self._clients:
                q.put(None)
        self._server.shutdown()
        self._server.server_close()

    # ----- events ------------------------------------------------------------------------------

    def _broadcast(self, record: dict) -> None:
        if record.get("type") not in FORWARDED:
            return
        data = json.dumps(record, default=str)
        with self._lock:
            for q in list(self._clients):
                try:
                    q.put_nowait((record["type"], data))
                except queue.Full:
                    pass

    def _events(self, h: BaseHTTPRequestHandler) -> None:
        q: "queue.Queue" = queue.Queue(maxsize=500)
        with self._lock:
            self._clients.add(q)
        h.send_response(200)
        h.send_header("Content-Type", "text/event-stream")
        h.send_header("Cache-Control", "no-cache")
        h.send_header("Connection", "keep-alive")
        h.end_headers()
        try:
            h.wfile.write(b"event: hello\ndata: {}\n\n")
            h.wfile.flush()
            while True:
                try:
                    item = q.get(timeout=15)
                except queue.Empty:
                    h.wfile.write(b": keepalive\n\n")
                    h.wfile.flush()
                    continue
                if item is None:
                    break
                kind, data = item
                h.wfile.write(("event: %s\ndata: %s\n\n" % (kind, data)).encode("utf-8"))
                h.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            with self._lock:
                self._clients.discard(q)

    # ----- HTTP --------------------------------------------------------------------------------

    @staticmethod
    def _json(h: BaseHTTPRequestHandler, obj, status: int = 200) -> None:
        body = json.dumps(obj, default=str).encode("utf-8")
        h.send_response(status)
        h.send_header("Content-Type", "application/json")
        h.send_header("Content-Length", str(len(body)))
        h.send_header("Cache-Control", "no-store")
        h.end_headers()
        h.wfile.write(body)

    def _get(self, h: BaseHTTPRequestHandler) -> None:
        url = urlparse(h.path)
        path = url.path
        if path == "/api/events":
            return self._events(h)
        if path == "/api/state":
            state = self.api.state()
            state["sim"] = self.sim.view()
            return self._json(h, state)
        if path == "/api/scope":
            q = {k: v[0] for k, v in parse_qs(url.query).items()}
            return self._json(h, self.api.scope_view(q))
        if path == "/api/traces":
            return self._json(h, self.api.traces())
        if path == "/api/fixtures":
            return self._json(h, self.api.fixtures())
        if path == "/api/model":
            return self._json(h, self.api.model_card())
        if path == "/api/exercises":
            return self._json(h, self.api.exercises())
        if path == "/api/chat":
            return self._json(h, self.guide.state())
        if path == "/api/guide-context":
            q = {k: v[0] for k, v in parse_qs(url.query).items()}
            return self._json(h, self.guide.context(q.get("platform", "freecad")))
        name = "index.html" if path in ("/", "") else path.lstrip("/")
        file = (STATIC / name).resolve()
        if STATIC.resolve() not in file.parents or not file.is_file():
            h.send_error(404)
            return
        body = file.read_bytes()
        h.send_response(200)
        h.send_header("Content-Type", TYPES.get(file.suffix, "application/octet-stream"))
        h.send_header("Content-Length", str(len(body)))
        h.send_header("Cache-Control", "no-store")
        h.end_headers()
        h.wfile.write(body)

    def _post(self, h: BaseHTTPRequestHandler) -> None:
        try:
            length = int(h.headers.get("Content-Length") or 0)
            body = json.loads(h.rfile.read(length) or b"{}")
        except ValueError:
            return self._json(h, {"error": "invalid JSON"}, 400)
        path = urlparse(h.path).path
        try:
            if path == "/api/message":
                return self._json(h, {"handled": self.api.send(body)})
            if path == "/api/chat":
                return self._json(h, {"handled": self.guide.send(body), "state": self.guide.state()})
            if path == "/api/settings":
                return self._json(h, self.api.settings(body.get("use_inferred"), body.get("allow_inferred_warnings")))
            if path == "/api/fixtures/run":
                return self._json(h, self.api.run_fixtures(body.get("backend", "analytic")))
            if path == "/api/sim":
                return self._json(h, self._sim(body))
        except (KeyError, ValueError) as exc:
            return self._json(h, {"error": str(exc)}, 400)
        h.send_error(404)

    def _sim(self, body: dict) -> dict:
        action = body.get("action")
        if action == "load_fixture":
            return self.sim.load_fixture(body["id"])
        if action == "mode":
            return self.sim.set_mode(body["mode"])
        if action == "move":
            return self.sim.move_hole(float(body["x"]))
        if action == "resize":
            return self.sim.resize(float(body["width"]))
        if action == "undo":
            return self.sim.undo()
        if action == "finish":
            return self.sim.finish_editing()
        if action == "check":
            return self.sim.check()
        if action == "focus":
            self.sim.focus()
            return self.sim.view()
        raise ValueError("unknown sim action %r" % action)
