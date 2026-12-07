"""Dashboard HTTP API, simulated host and event stream (no browser)."""
import json
import socket
import threading
import urllib.request

import pytest

from apex.brain.api import BrainAPI
from apex.brain.service import DiagnosticService
from apex.dashboard.server import Dashboard
from tests.helpers import wait_for

pytestmark = pytest.mark.integration


@pytest.fixture
def dash():
    service = DiagnosticService(lambda steps: None, synchronous=True)
    d = Dashboard(BrainAPI(service), port=0)
    d.start()
    yield d
    d.stop()


def get(d, path):
    with urllib.request.urlopen(d.url.rstrip("/") + path, timeout=5) as r:
        return r.headers.get("Content-Type"), r.read()


def post(d, path, body):
    req = urllib.request.Request(d.url.rstrip("/") + path, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read())


def test_static_ui_is_served_without_external_resources(dash):
    ctype, body = get(dash, "/")
    assert ctype.startswith("text/html") and b"APEX" in body
    assert b'src="http' not in body and b'href="http' not in body
    for path in ("/app.js", "/style.css"):
        _, text = get(dash, path)
        # The SVG namespace URI is an identifier, not a request.
        text = text.replace(b"http://www.w3.org/2000/svg", b"")
        assert b"http://" not in text and b"https://" not in text
    with pytest.raises(urllib.error.HTTPError):
        get(dash, "/../pyproject.toml")


def test_sim_fixture_drives_the_brain_and_state(dash):
    view = post(dash, "/api/sim", {"action": "load_fixture", "id": "genuine_defect"})
    assert view["params"]["hole_mode"] == "fixed_left" and view["fixture"] == "genuine_defect"
    state = json.loads(get(dash, "/api/state")[1])
    assert state["focus"]["document"] == "Studio"
    assert state["view"]["trace"]["decision"]["action"] == "warn"
    assert {s["id"] for s in state["hud_steps"]} == {"diag:region", "diag:panel", "diag:intent"}


def test_sim_resize_follows_the_constraints(dash):
    post(dash, "/api/sim", {"action": "load_fixture", "id": "robust_alternative"})
    view = post(dash, "/api/sim", {"action": "resize", "width": 100})
    assert view["params"]["width"] == 100 and view["params"]["hole_x"] == pytest.approx(50.0)
    view = post(dash, "/api/sim", {"action": "undo"})
    assert view["params"]["width"] == 80


def test_messages_and_fixture_run(dash):
    post(dash, "/api/sim", {"action": "load_fixture", "id": "unknown_intent"})
    assert post(dash, "/api/message", {"op": "diagnostic", "action": "check",
                                        "scope": {"epoch": "sim", "document": "Studio", "sketch": "Plate"}})["handled"]
    state = json.loads(get(dash, "/api/state")[1])
    assert state["view"]["trace"]["decision"]["action"] == "clarify"
    rows = post(dash, "/api/fixtures/run", {})
    assert len(rows) == 8 and all(r["pass"] for r in rows)
    with pytest.raises(urllib.error.HTTPError):
        post(dash, "/api/sim", {"action": "teleport"})


def test_event_stream_delivers_traces(dash):
    host, port = dash._server.server_address[:2]
    sock = socket.create_connection((host, port), timeout=5)
    sock.sendall(b"GET /api/events HTTP/1.1\r\nHost: x\r\n\r\n")
    received = []

    def read():
        buf = b""
        while b"event: trace" not in buf:
            chunk = sock.recv(65536)
            if not chunk:
                break
            buf += chunk
        received.append(buf)

    t = threading.Thread(target=read, daemon=True)
    t.start()
    assert wait_for(lambda: dash._clients)
    post(dash, "/api/sim", {"action": "load_fixture", "id": "genuine_defect"})
    t.join(5)
    sock.close()
    assert received and b"event: hello" in received[0] and b"event: trace" in received[0]


def test_chat_is_off_without_a_guide(dash):
    _, body = get(dash, "/api/chat")
    state = json.loads(body)
    assert state["enabled"] is False and "--guide" in state["reason"]
    assert post(dash, "/api/chat", {"action": "ask", "text": "hi"})["handled"] is False


def test_chat_from_the_dashboard_drives_the_same_guide_the_plugin_sees():
    from apex.guide.api import GuideAPI
    from apex.guide.service import GuideService
    from cangi.presenter import OverlayPresenter
    from cangi.walkthrough import WalkthroughController

    class Chat:
        def complete(self, messages):
            return json.dumps({"title": "Plate", "steps": [{"instruction": "Make a sketch"},
                                                            {"instruction": "Draw a rectangle"}]})

    frames = []

    class Sink:
        def send(self, frame):
            frames.append(frame)

    controller = WalkthroughController()
    guide = GuideService(Chat(), controller, OverlayPresenter(controller, [Sink()]), executor=lambda fn: fn())
    d = Dashboard(BrainAPI(DiagnosticService(lambda s: None, synchronous=True)), port=0, guide=GuideAPI(guide))
    d.start()
    try:
        state = post(d, "/api/chat", {"action": "ask", "text": "make a plate"})["state"]
        assert state["turns"][0] == {"role": "user", "text": "make a plate", "platform": "freecad",
                                     "origin": "dashboard", "id": 1}
        assert state["active"]["index"] == 0
        post(d, "/api/chat", {"action": "next"})
        chat = [s for s in frames[-1]["steps"] if s["kind"] == "chat"][0]["payload"]
        assert chat["active"]["index"] == 1                       # what the FreeCAD dock receives
        guide.handle_message({"op": "guide", "action": "back"})   # a click in the dock
        _, body = get(d, "/api/chat")
        assert json.loads(body)["active"]["index"] == 0
    finally:
        d.stop()


def test_guide_context_shows_what_the_model_is_told(dash):
    _, body = get(dash, "/api/guide-context")
    assert json.loads(body)["enabled"] is False

    from apex.guide.api import GuideAPI
    from apex.guide.service import GuideService
    from cangi.presenter import OverlayPresenter
    from cangi.walkthrough import WalkthroughController

    controller = WalkthroughController()
    guide = GuideService(None, controller, OverlayPresenter(controller, []))
    d = Dashboard(BrainAPI(DiagnosticService(lambda s: None, synchronous=True)), port=0, guide=GuideAPI(guide))
    d.start()
    try:
        ctx = json.loads(get(d, "/api/guide-context")[1])
        assert ctx["enabled"] and not ctx["has_state"] and ctx["history"] == []
        guide.context.set_state("freecad", {"documents": [], "active_document": None}, "connect")
        guide.context.set_state("freecad", {"documents": [{"name": "Unnamed", "objects": []}],
                                            "active_document": "Unnamed"})
        ctx = json.loads(get(d, "/api/guide-context?platform=freecad")[1])
        assert ctx["has_state"] and ctx["history"] == ["opened document Unnamed"]
        assert "Starting point: document Unnamed is open and empty" in ctx["text"]
        assert ctx["tools"] is None                                     # no question asked yet
        guide._prompt_tools("freecad", guide.catalogs["freecad"], "add a balloon to the drawing", [])
        ctx = json.loads(get(d, "/api/guide-context?platform=freecad")[1])
        assert any(t["tool"] == "TechDraw_Balloon" for t in ctx["tools"]["retrieved"])
    finally:
        d.stop()
