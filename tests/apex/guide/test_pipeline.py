import json

import pytest

from apex.app import ApexApp
from apex.guide import LLMConfig, OpenAICompatClient
from tests.apex.guide.fake_llm import FakeLLM, completion

pytestmark = pytest.mark.integration

PLAN = json.dumps({"title": "Cube", "steps": [
    {"instruction": "Create a body", "tool": "PartDesign_Body",
     "expect": {"event": "object_created", "type": "body"}},
    {"instruction": "Create a sketch", "tool": "Sketcher_NewSketch",
     "region": {"space": "sketch", "center": [0, 0], "radius": 4, "label": "origin"}},
]})


def ask(c, text="model a cube"):
    c.send({"platform": "freecad", "op": "guide", "action": "ask", "text": text})


def frames_until(c, predicate, limit=10):
    seen = []
    for _ in range(limit):
        seen.append(c.recv())
        if predicate(seen[-1]):
            return seen
    raise AssertionError("condition not reached: %r" % seen)


def has(frame, step_id):
    return any(s["id"] == step_id for s in frame["steps"])


def test_ask_over_the_wire_with_http_llm(connect):
    with FakeLLM([completion(PLAN)]) as fake:
        chat = OpenAICompatClient(LLMConfig("k", fake.base_url, "m", timeout_s=3))
        p = ApexApp(port=0, chat=chat)
        p.start()
        try:
            c = connect(p.hub_address)
            ask(c)
            seen = frames_until(c, lambda f: has(f, "guide:panel"))
            assert seen[0]["status"]["state"] == "thinking"
            panel = next(s for s in seen[-1]["steps"] if s["id"] == "guide:panel")
            assert panel["payload"]["lines"] == ["Step 1/2", "Create a body"]
            assert "model a cube" in fake.requests[0]["body"]["messages"][1]["content"]
        finally:
            p.stop()


def test_buttons_and_event_driven_advance(connect):
    class Chat:
        def complete(self, messages):
            return PLAN

    p = ApexApp(port=0, chat=Chat())
    p.start()
    try:
        c = connect(p.hub_address)
        ask(c)
        frames_until(c, lambda f: has(f, "guide:panel") and not has(f, "guide:region"))
        c.send({"platform": "freecad", "ts": 1, "kind": "slotCreatedObject", "id": "Body",
                "type": "PartDesign::Body", "props": {}, "cmd": ""})
        frames_until(c, lambda f: has(f, "guide:region"))
        c.send({"platform": "freecad", "op": "guide", "action": "back"})
        frames_until(c, lambda f: not has(f, "guide:region") and has(f, "guide:panel"))
        c.send({"platform": "freecad", "op": "guide", "action": "stop"})
        last = frames_until(c, lambda f: all(x["kind"] == "chat" for x in f["steps"]))[-1]
        assert last["status"]["state"] == "idle"
    finally:
        p.stop()


def test_llm_failure_reaches_the_plugin(connect):
    with FakeLLM([(429, {})]) as fake:
        chat = OpenAICompatClient(LLMConfig("k", fake.base_url, "m", timeout_s=3))
        p = ApexApp(port=0, chat=chat)
        p.start()
        try:
            c = connect(p.hub_address)
            ask(c)
            last = frames_until(c, lambda f: f["status"]["state"] == "error")[-1]
            assert "rate limited" in last["status"]["text"]
        finally:
            p.stop()


def test_guide_disabled_reports_how_to_enable(connect):
    p = ApexApp(port=0)
    p.start()
    try:
        c = connect(p.hub_address)
        ask(c)
        frame = c.recv()
        assert frame["status"]["state"] == "error" and "--guide" in frame["status"]["text"]
    finally:
        p.stop()


def test_cad_state_from_the_plugin_reaches_the_prompt(connect):
    """A model open before APEX started is sent on connect and shows up in the guide's prompt."""
    prompts = []

    class Chat:
        def complete(self, messages):
            prompts.append(messages[1]["content"])
            return PLAN

    state = {"workbench": "PartDesignWorkbench", "active_document": "Plate", "edit": None, "selection": [],
             "documents": [{"name": "Plate", "label": "Plate", "file": "/tmp/plate.FCStd", "objects": [
                 {"name": "Body", "label": "Body", "type": "PartDesign::Body", "parent": None,
                  "props": {"features": ["Pad"], "tip": "Pad"}},
                 {"name": "Pad", "label": "Pad", "type": "PartDesign::Pad", "parent": "Body",
                  "props": {"Length": "10 mm"}}]}]}
    p = ApexApp(port=0, chat=Chat())
    p.start()
    try:
        c = connect(p.hub_address)
        c.send({"platform": "freecad", "op": "cad_state", "reason": "connect", "state": state})
        ask(c, "make the plate thicker")
        frames_until(c, lambda f: has(f, "guide:panel"))
        assert "- Pad [PartDesign::Pad]: Length 10 mm" in prompts[0]
        assert "already had work open" in prompts[0] and "already has a model in Plate" in prompts[0]
    finally:
        p.stop()


def test_voice_over_the_wire_sends_only_the_transcript_to_the_model(connect):
    import base64
    pcm = bytes(16000)
    audio = base64.b64encode(pcm).decode()

    def transcribe(captured):
        assert captured == pcm
        return "model a cube"

    with FakeLLM([completion(PLAN)]) as fake:
        chat = OpenAICompatClient(LLMConfig("k", fake.base_url, "m", timeout_s=3))
        p = ApexApp(port=0, chat=chat, transcribe=transcribe)
        p.start()
        try:
            c = connect(p.hub_address)
            c.send({"platform": "freecad", "op": "guide", "action": "ask_audio", "audio": audio})
            seen = frames_until(c, lambda f: has(f, "guide:panel"))
            assert [f["status"]["state"] for f in seen[:2]] == ["transcribing", "thinking"]
            assert "model a cube" in fake.requests[0]["body"]["messages"][1]["content"]
            assert audio not in json.dumps(fake.requests)
        finally:
            p.stop()


def test_voice_with_guide_disabled_reports_how_to_enable(connect):
    p = ApexApp(port=0)
    p.start()
    try:
        c = connect(p.hub_address)
        c.send({"platform": "freecad", "op": "guide", "action": "ask_audio", "audio": "AAAA"})
        frame = c.recv()
        assert frame["status"]["state"] == "error" and "--guide" in frame["status"]["text"]
    finally:
        p.stop()
