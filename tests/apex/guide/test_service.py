import json


from apex.guide.llm import LLMError
from apex.guide.service import GuideService
from cangi.presenter import OverlayPresenter
from cangi.schema import Event
from cangi.walkthrough import WalkthroughController

PLAN = json.dumps({"title": "Cube", "steps": [
    {"instruction": "Create a body", "tool": "PartDesign_Body",
     "expect": {"event": "object_created", "type": "body"}},
    {"instruction": "Create a sketch", "tool": "Sketcher_NewSketch",
     "region": {"space": "sketch", "center": [0, 0], "radius": 4, "label": "origin"}},
]})


class FakeChat:
    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls = []

    def complete(self, messages):
        self.calls.append(list(messages))
        r = self.replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


class Recorder:
    def __init__(self):
        self.frames = []

    def send(self, frame):
        self.frames.append(frame)

    @property
    def last(self):
        return self.frames[-1]


def build(chat, executor=lambda fn: fn(), level="intermediate"):
    """Intermediate by default: PLAN has 2 steps, enough for that level, so no completeness retry."""
    controller = WalkthroughController()
    rec = Recorder()
    presenter = OverlayPresenter(controller, [rec])
    service = GuideService(chat, controller, presenter, executor=executor, level=level)
    return service, rec


def ask(service, text="model a cube"):
    service.handle_message({"op": "guide", "action": "ask", "platform": "freecad", "text": text})


def nav(service, action):
    service.handle_message({"op": "guide", "action": action, "platform": "freecad"})


def overlay(frame):
    """Overlay steps without the chat state (which every frame carries once a chat exists)."""
    return [s for s in frame["steps"] if s["id"] != "guide:chat"]


def ids(frame):
    return [s["id"] for s in overlay(frame)]


def chat(frame):
    found = [s["payload"] for s in frame["steps"] if s["id"] == "guide:chat"]
    return found[0] if found else None


def test_ask_shows_thinking_then_first_step():
    service, rec = build(FakeChat(PLAN))
    ask(service)
    assert rec.frames[0]["status"]["state"] == "thinking"
    assert ids(rec.last) == ["guide:tool", "guide:panel"]
    assert rec.last["status"]["state"] == "idle"
    tool = next(s for s in rec.last["steps"] if s["id"] == "guide:tool")
    assert tool["payload"]["tool"] == "PartDesign_Body"


def test_prompt_contains_request_context_and_catalog():
    chat = FakeChat(PLAN)
    service, _ = build(chat)
    service.on_event(Event(1, "freecad", "object_created", "Body", "body", command_context="partdesignworkbench"))
    ask(service, "model a cube")
    system, user = chat.calls[0]
    assert "Sketcher_CreateLine" in system["content"]
    assert "model a cube" in user["content"] and "Body (body)" in user["content"]


def test_next_back_and_finish():
    service, rec = build(FakeChat(PLAN))
    ask(service)
    nav(service, "next")
    assert ids(rec.last) == ["guide:region", "guide:tool", "guide:panel"]
    panel = next(s for s in rec.last["steps"] if s["id"] == "guide:panel")
    assert panel["payload"]["lines"] == ["Step 2/2", "Create a sketch"]
    nav(service, "back")
    assert "guide:region" not in ids(rec.last)
    nav(service, "next")
    nav(service, "next")
    assert overlay(rec.last) == []
    assert rec.last["status"] == {"state": "done", "text": "Finished: Cube"}


def test_stop_clears():
    service, rec = build(FakeChat(PLAN))
    ask(service)
    nav(service, "stop")
    assert overlay(rec.last) == [] and rec.last["status"]["state"] == "idle"
    n = len(rec.frames)
    nav(service, "next")
    assert len(rec.frames) == n


def test_expected_event_advances():
    service, rec = build(FakeChat(PLAN))
    ask(service)
    service.on_event(Event(1, "freecad", "object_created", "Body", "sketch"))
    assert "guide:region" not in ids(rec.last)
    service.on_event(Event(1, "freecad", "object_created", "Body", "body"))
    assert "guide:region" in ids(rec.last)


def test_bad_json_is_retried_once_with_error_feedback():
    chat = FakeChat("nonsense", PLAN)
    service, rec = build(chat)
    ask(service)
    assert len(chat.calls) == 2
    assert chat.calls[1][-1]["role"] == "user" and "not usable" in chat.calls[1][-1]["content"]
    assert "guide:panel" in ids(rec.last)


def test_second_bad_reply_reports_error():
    service, rec = build(FakeChat("nonsense", "still nonsense"))
    ask(service)
    assert rec.last["status"]["state"] == "error"
    assert overlay(rec.last) == []


def test_llm_error_reported_without_retry():
    chat = FakeChat(LLMError("rate limited"))
    service, rec = build(chat)
    ask(service)
    assert len(chat.calls) == 1
    assert rec.last["status"] == {"state": "error", "text": "rate limited"}


def test_unexpected_exception_is_contained():
    service, rec = build(FakeChat(RuntimeError("boom")))
    ask(service)
    assert rec.last["status"] == {"state": "error", "text": "unexpected error"}


def test_new_ask_replaces_old_guide_immediately():
    service, rec = build(FakeChat(PLAN, PLAN), executor=lambda fn: None)
    pending = []
    service._executor = pending.append
    ask(service)
    pending.pop()()
    assert "guide:panel" in ids(rec.last)
    ask(service)
    assert overlay(rec.last) == [] and rec.last["status"]["state"] == "thinking"


def test_stale_result_is_discarded():
    pending = []
    service, rec = build(FakeChat(PLAN, PLAN), executor=pending.append)
    ask(service)
    ask(service)
    first, second = pending
    second()
    frames = len(rec.frames)
    first()
    assert len(rec.frames) == frames
    assert "guide:panel" in ids(rec.last)


def test_stop_while_thinking_discards_result():
    pending = []
    service, rec = build(FakeChat(PLAN), executor=pending.append)
    ask(service)
    nav(service, "stop")
    pending[0]()
    assert overlay(rec.last) == [] and rec.last["status"]["state"] == "idle"


def test_ignores_other_messages_and_empty_ask():
    chat = FakeChat()
    service, rec = build(chat)
    service.handle_message({"op": "other"})
    ask(service, "   ")
    nav(service, "dance")
    assert rec.frames == [] and chat.calls == []


def test_chat_state_holds_prompt_plan_and_position():
    service, rec = build(FakeChat(PLAN))
    seen = []
    service.subscribe(seen.append)
    ask(service, "model a cube")
    state = chat(rec.last)
    assert [t["role"] for t in state["turns"]] == ["user", "assistant"]
    assert state["turns"][0]["text"] == "model a cube"
    plan = state["turns"][1]
    assert plan["title"] == "Cube" and [s["instruction"] for s in plan["steps"]] == ["Create a body", "Create a sketch"]
    assert state["active"] == {"turn": plan["id"], "index": 0, "total": 2, "title": "Cube", "platform": "freecad"}
    assert seen[-1]["type"] == "chat" and seen[-1]["active"] == state["active"]
    assert seen[0]["status"]["state"] == "thinking"


def test_any_side_can_navigate_and_both_see_it():
    service, rec = build(FakeChat(PLAN))
    seen = []
    service.subscribe(seen.append)
    ask(service)                                                       # from the FreeCAD dock
    service.handle_message({"op": "guide", "action": "goto", "index": 1, "origin": "dashboard"})
    assert chat(rec.last)["active"]["index"] == 1 == seen[-1]["active"]["index"]
    assert "guide:region" in ids(rec.last)
    service.handle_message({"op": "guide", "action": "goto", "index": 9})
    assert chat(rec.last)["active"]["index"] == 1
    nav(service, "next")                                               # finishes the plan
    state = chat(rec.last)
    assert state["active"] is None and state["turns"][-1]["text"] == "Finished: Cube"
    assert service.state()["turns"] == state["turns"]


def test_clear_forgets_the_conversation():
    service, rec = build(FakeChat(PLAN, PLAN), level="basic")   # default level: nothing left to show
    ask(service)
    nav(service, "clear")
    assert rec.last["steps"] == [] and service.state()["turns"] == []


def test_errors_are_kept_in_the_chat():
    service, rec = build(FakeChat(LLMError("rate limited")))
    ask(service)
    assert chat(rec.last)["turns"][-1] == {"role": "assistant", "kind": "error", "text": "rate limited",
                                            "id": 2}


def test_follow_up_request_carries_earlier_prompts():
    chat_client = FakeChat(PLAN, PLAN)
    service, _ = build(chat_client)
    ask(service, "make a plate")
    ask(service, "now add a hole")
    user = chat_client.calls[1][1]["content"]
    assert "make a plate" in user and user.endswith("User request: now add a hole")


class Passage:
    def __init__(self, title, text):
        self.title, self.text = title, text

    def citation(self):
        return {"title": self.title, "snippet": self.text}


class Knowledge:
    def __init__(self, fail=False):
        self.fail = fail
        self.queries = []

    def search(self, query, platform):
        self.queries.append((query, platform))
        if self.fail:
            raise RuntimeError("index broken")
        return [Passage("Symmetric constraint", "Select two corners then the centre.")]


def test_retrieved_passages_ground_the_prompt_and_become_sources():
    chat_client = FakeChat(PLAN)
    kb = Knowledge()
    controller = WalkthroughController()
    service = GuideService(chat_client, controller, OverlayPresenter(controller, [Recorder()]),
                           executor=lambda fn: fn(), knowledge=kb, extra_context=lambda: "APEX: editing Sketch",
                           level="intermediate")
    ask(service, "centre the hole")
    system, user = chat_client.calls[0]
    assert kb.queries == [("centre the hole", "freecad")]
    assert "Reference passages" in system["content"]
    assert "[1] Symmetric constraint: Select two corners" in user["content"]
    assert "APEX: editing Sketch" in user["content"]
    assert service.state()["turns"][-1]["sources"] == [{"title": "Symmetric constraint",
                                                        "snippet": "Select two corners then the centre."}]


def test_a_broken_knowledge_base_does_not_stop_the_guide():
    chat_client = FakeChat(PLAN)
    controller = WalkthroughController()
    service = GuideService(chat_client, controller, OverlayPresenter(controller, [Recorder()]),
                           executor=lambda fn: fn(), knowledge=Knowledge(fail=True),
                           level="intermediate")
    ask(service)
    assert "Reference passages" not in chat_client.calls[0][0]["content"]
    assert service.state()["active"] is not None


# ----- plans cut short ------------------------------------------------------------------------

OPEN_ONLY = json.dumps({"title": "Square", "steps": [
    {"instruction": "Double-click Sketch to open it", "tool": "Sketcher_LeaveSketch",
     "expect": {"event": "selection_changed", "type": "sketch"}}]})
FULL = json.dumps({"title": "Square", "steps": [
    {"instruction": "Double-click Sketch to open it", "tool": "Sketcher_EditSketch",
     "expect": {"event": "command_start", "type": "sketch"}},
    {"instruction": "Draw a rectangle around the triangle", "tool": "Sketcher_CreateRectangle"},
    {"instruction": "Make it square with Equal", "tool": "Sketcher_ConstrainEqual"},
    {"instruction": "Close the sketch", "tool": "Sketcher_LeaveSketch"}]})


def test_a_plan_that_stops_after_preparing_is_asked_again(caplog):
    chat = FakeChat(OPEN_ONLY, FULL)
    service, _ = build(chat, level="basic")
    with caplog.at_level("INFO", logger="apex.guide"):
        ask(service, "Add square around triangle")
    assert len(service.state()["active"] and service._session.plan.steps) == 4
    assert "all the way to the finished result" in chat.calls[1][-1]["content"]
    assert any("fewer than 3 expected" in r.message for r in caplog.records)
    assert any('plan "Square": 4 steps' in r.message for r in caplog.records)


def test_a_short_plan_is_kept_when_the_model_insists_or_fails():
    for second in (OPEN_ONLY, LLMError("rate limit")):
        chat = FakeChat(OPEN_ONLY, second)
        service, _ = build(chat, level="basic")
        ask(service, "open the sketch")
        assert len(service._session.plan.steps) == 1


def test_advanced_level_accepts_one_step():
    chat = FakeChat(OPEN_ONLY)
    service, _ = build(chat, level="advanced")
    ask(service, "open the sketch")
    assert len(chat.calls) == 1


def test_selecting_does_not_complete_a_step():
    chat = FakeChat(OPEN_ONLY, OPEN_ONLY)
    service, _ = build(chat, level="basic")
    ask(service, "open the sketch")
    assert service._session.plan.steps[0].expect is None


def test_live_command_list_names_and_allows_the_users_buttons():
    addon = json.dumps({"title": "Gear", "steps": [
        {"instruction": "Click Involute Gear", "tool": "Gears_Involute"},
        {"instruction": "Click Body", "tool": "PartDesign_Body"}]})
    chat = FakeChat(addon)
    service, _ = build(chat)
    service.set_commands("freecad", {"op": "cad_commands", "version": "1.2.0",
                                     "labels": {"PartDesign_Body": "Neuer Körper"},
                                     "toolbar": {"Gears_Involute": ["Involute Gear", "Gears"]}})
    ask(service, "make a gear")
    system = chat.calls[0][0]["content"]
    assert "PartDesign_Body=Neuer Körper" in system and "Gears_Involute=Involute Gear" in system
    assert [s.tool for s in service._session.plan.steps] == ["Gears_Involute", "PartDesign_Body"]
    assert service.base_catalogs["freecad"]["PartDesign_Body"] == "New Body"   # base list untouched


def test_prompt_lists_core_tools_plus_retrieved_ones_and_all_workbenches():
    chat = FakeChat(PLAN)
    service, _ = build(chat)
    ask(service, "make a 2D drawing page with a diameter dimension in TechDraw")
    system = chat.calls[0][0]["content"]
    assert "PartDesign_Body=New Body" in system                       # core
    assert "TechDraw workbench: " in system and "TechDraw_DiameterDimension" in system   # retrieved
    assert "Workbenches in this application (switch with Std_Workbench): " in system and "FEM" in system
    assert "Arch_Stairs" not in system                                # unrelated, not retrieved
    seen = service.last_tools["freecad"]
    assert seen["core"] > 150 and any(t["tool"] == "TechDraw_DiameterDimension" for t in seen["retrieved"])


def test_a_real_tool_not_shown_is_still_accepted():
    stairs = json.dumps({"title": "Stairs", "steps": [{"instruction": "Click Stairs", "tool": "Arch_Stairs"},
                                                      {"instruction": "Set the height", "tool": None}]})
    service, _ = build(FakeChat(stairs))
    ask(service, "make a pocket")
    assert service._session.plan.steps[0].tool == "Arch_Stairs"


def test_a_step_can_name_a_task_panel_field():
    pad = json.dumps({"title": "Pad", "steps": [
        {"instruction": "Click Pad", "tool": "PartDesign_Pad"},
        {"instruction": "Type 10 mm in Length", "tool": None, "panel": "Length"},
        {"instruction": "Click OK", "panel": "&OK"}]})
    service, rec = build(FakeChat(pad))
    ask(service, "pad the sketch 10 mm")
    assert [s.panel for s in service._session.plan.steps] == [None, "Length", "&OK"]
    nav(service, "next")
    field = [s for s in rec.last["steps"] if s["kind"] == "field"]
    assert field and field[0]["payload"] == {"label": "Length"}



def test_opening_saved_chat_cancels_pending_guide_and_leaves_overlay_inactive():
    jobs = []
    service, recorder = build(FakeChat(PLAN, PLAN), executor=jobs.append)
    ask(service, "old pending question")
    saved = [{"id": 31, "role": "user", "text": "saved sketch", "platform": "freecad", "origin": "desktop"}]
    assert service.restore_conversation(saved)[0]["text"] == "old pending question"
    jobs.pop()()
    assert service.state()["turns"] == saved
    assert not overlay(recorder.last)
    assert service.state()["active"] is None
    ask(service, "add a circle")
    assert service.state()["turns"][-1]["id"] == 32


def test_authored_lesson_publishes_cad_steps_and_finishes_in_order_without_llm():
    from apex.lessons import lesson_plan

    llm = FakeChat()
    service, recorder = build(llm)
    plan = lesson_plan("workspace")
    service.start_lesson(plan, "freecad", "workspace")
    assert recorder.last["steps"][0]["payload"]["tool"] == "Std_New"
    service.handle_message({"op": "guide", "action": "goto", "index": len(plan.steps) - 1})
    assert service.state()["active"]["index"] == 0
    for _ in plan.steps:
        nav(service, "next")
    assert service.state()["active"] is None
    assert service.take_finished_lessons() == {"workspace"}
    assert service.take_finished_lessons() == set()
    assert llm.calls == []
    service.start_lesson(plan, "freecad", "workspace")
    nav(service, "stop")
    assert not service.take_finished_lessons()
