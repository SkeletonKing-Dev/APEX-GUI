import threading

import pytest

from apex.brain import diagnose as diagnose_module
from apex.brain.contracts import Scope
from apex.brain.replay import replay
from apex.brain.service import DiagnosticService
from apex.brain.sketches import rect_with_hole

A = Scope("e1", "PartA", "Sketch")
B = Scope("e1", "PartB", "Sketch")


class Hud:
    def __init__(self):
        self.frames = []

    def __call__(self, steps):
        # Findings and messages only; the always-present intent step is tested separately.
        self.frames.append([s for s in steps if s["kind"] != "intent"])

    @property
    def last(self):
        return self.frames[-1] if self.frames else []

    def finding_scope(self):
        regions = [s for s in self.last if s["kind"] == "region"]
        return regions[0]["payload"]["scope"] if regions else None


def snap_msg(scope=A, revision=1, **kw):
    return {"op": "snapshot", "snapshot": rect_with_hole(scope=scope, revision=revision, **kw).to_dict()}


def intent(relation="centered_between_sides", scope=A, **kw):
    return dict({"op": "diagnostic", "action": "intent", "relation": relation, "scope": scope.to_dict()}, **kw)


@pytest.fixture
def svc():
    hud = Hud()
    service = DiagnosticService(hud, synchronous=True)
    service.hud = hud
    records = []
    service.subscribe(records.append)
    service.records = records
    return service


def actions(svc):
    return [r["decision"]["action"] for r in svc.records if r["type"] == "trace" and r["decision"]]


def test_defect_warns_with_scoped_steps(svc):
    svc.handle_message(intent())
    svc.handle_message(snap_msg())
    assert actions(svc)[-1] == "warn"
    assert svc.hud.finding_scope() == dict(A.to_dict(), revision=1)
    panel = [s for s in svc.hud.last if s["kind"] == "panel"][0]
    assert panel["payload"]["lines"][1].startswith("If you increase the width from 80 to 100 mm")


def test_fixing_the_sketch_clears_the_hint(svc):
    svc.handle_message(intent())
    svc.handle_message(snap_msg())
    svc.handle_message(snap_msg(revision=2, hole_mode="expression_half"))
    assert actions(svc)[-1] == "clear" and svc.hud.last == []


def test_declaring_intent_after_the_sketch_reevaluates(svc):
    svc.handle_message(snap_msg())
    assert actions(svc) == ["silent"]
    svc.handle_message(intent())
    assert actions(svc)[-1] == "warn"
    svc.handle_message(intent("fixed_offset_from_left", distance_mm=40))
    assert actions(svc)[-1] == "clear"


def test_hint_only_shown_for_focused_sketch_and_restored_on_focus(svc):
    svc.handle_message({"op": "focus", "scope": A.to_dict()})
    svc.handle_message(intent(scope=B))
    svc.handle_message(snap_msg(scope=B))
    trace = [r for r in svc.records if r["type"] == "trace"][-1]
    assert trace["decision"]["action"] == "warn" and not trace["focused"]
    assert all(not frame for frame in svc.hud.frames)
    svc.handle_message({"op": "focus", "scope": B.to_dict()})
    assert svc.hud.finding_scope()["document"] == "PartB"
    svc.handle_message({"op": "focus", "scope": {"epoch": "e1", "document": None, "sketch": None}})
    assert svc.hud.last == []


def test_same_named_sketch_in_another_document_gets_its_own_intent(svc):
    svc.handle_message(intent(scope=A))
    svc.handle_message(intent("fixed_offset_from_left", scope=B, distance_mm=40))
    svc.handle_message(snap_msg(scope=A))
    svc.handle_message(snap_msg(scope=B))
    by_doc = {r["scope"]["document"]: r["decision"]["action"] for r in svc.records if r["type"] == "trace"}
    assert by_doc == {"PartA": "warn", "PartB": "silent"}


def test_closing_the_document_clears_its_hint(svc):
    svc.handle_message(intent())
    svc.handle_message(snap_msg())
    svc.handle_message({"op": "scope_closed", "scope": {"epoch": "e1", "document": "PartA", "sketch": None}})
    assert svc.hud.last == [] and svc.policy.active(A) is None


def test_dismiss_and_manual_check(svc):
    svc.handle_message(intent())
    svc.handle_message(snap_msg())
    fid = svc.hud.last[0]["payload"]["finding_id"]
    svc.handle_message({"op": "diagnostic", "action": "dismiss", "finding_id": fid, "scope": A.to_dict()})
    assert svc.hud.last == []
    svc.handle_message(snap_msg(revision=2))
    assert actions(svc)[-1] == "silent"
    svc.handle_message({"op": "diagnostic", "action": "check", "scope": A.to_dict()})
    assert actions(svc)[-1] == "warn" and svc.hud.last


def test_check_without_intent_offers_clarification(svc):
    svc.handle_message(snap_msg(cause="check"))
    assert actions(svc) == ["clarify"]
    assert "stay centred or stay 40 mm from the left edge" in svc.hud.last[0]["payload"]["lines"][0]


def test_feedback_level_rerenders_the_active_hint(svc):
    svc.handle_message(intent())
    svc.handle_message(snap_msg())
    svc.handle_message({"op": "diagnostic", "action": "feedback", "level": "socratic"})
    text = [s for s in svc.hud.last if s["kind"] == "panel"][0]["payload"]["lines"][1]
    assert text.startswith("When the width changes from 80 to 100 mm, where should this hole be?")


def test_stale_and_malformed_inputs(svc):
    svc.handle_message(snap_msg(revision=2))
    svc.handle_message(snap_msg(revision=1))
    snaps = [r for r in svc.records if r["type"] == "snapshot"]
    assert [s["accepted"] for s in snaps] == [True, False]
    svc.handle_message({"op": "snapshot", "snapshot": {"schema": "nope"}})
    assert svc.records[-1]["type"] == "rejected"
    assert svc.handle_message({"op": "guide"}) is False


def test_reconnect_resyncs_and_clears(svc):
    svc.handle_message(intent())
    svc.handle_message(snap_msg())
    assert svc.hud.last
    svc.handle_message(snap_msg(scope=Scope("e2", "PartA", "Sketch"), revision=1, cause="reconnect"))
    assert actions(svc)[-1] == "warn"
    assert svc.hud.finding_scope()["epoch"] == "e2"


def test_result_for_an_older_revision_is_discarded(monkeypatch):
    """Revision 2 arrives while revision 1 is being probed: the old result must not reach the HUD."""
    hud = Hud()
    service = DiagnosticService(hud)
    records = []
    service.subscribe(records.append)
    gate, entered = threading.Event(), threading.Event()
    real = diagnose_module.run

    def slow(snap, *a, **kw):
        if snap.revision == 1:
            entered.set()
            gate.wait(3)
        return real(snap, *a, **kw)

    monkeypatch.setattr("apex.brain.service.diagnose.run", slow)
    service.start()
    try:
        service.handle_message(intent())
        service.handle_message(snap_msg(revision=1))
        assert entered.wait(3)
        service.handle_message(snap_msg(revision=2, hole_mode="expression_half"))
        gate.set()
        done = threading.Event()
        service.subscribe(lambda r: r["type"] == "trace" and r["revision"] == 2 and done.set())
        assert done.wait(3)
    finally:
        service.stop()
    traces = [r for r in records if r["type"] == "trace"]
    assert traces[0]["stale"] == "a newer revision arrived while evaluating"
    assert traces[-1]["revision"] == 2 and traces[-1]["decision"]["action"] == "silent"
    assert all(not step for step in hud.frames)


def test_intent_change_during_probe_discards_result(monkeypatch):
    hud = Hud()
    service = DiagnosticService(hud)
    records = []
    service.subscribe(records.append)
    gate, entered = threading.Event(), threading.Event()
    real = diagnose_module.run
    calls = []

    def slow(snap, *a, **kw):
        calls.append(snap.revision)
        if len(calls) == 1:
            entered.set()
            gate.wait(3)
        return real(snap, *a, **kw)

    monkeypatch.setattr("apex.brain.service.diagnose.run", slow)
    service.start()
    try:
        service.handle_message(intent())
        service.handle_message(snap_msg())
        assert entered.wait(3)
        service.handle_message(intent("fixed_offset_from_left", distance_mm=40))
        gate.set()
        done = threading.Event()
        service.subscribe(lambda r: r["type"] == "trace" and not r["stale"] and done.set())
        assert done.wait(3)
    finally:
        service.stop()
    traces = [r for r in records if r["type"] == "trace"]
    assert traces[0]["stale"] == "the declared intent changed while evaluating"
    assert traces[-1]["decision"]["action"] == "silent" and all(not f for f in hud.frames)


def test_recorded_session_replays_reproducibly():
    recorded = []
    service = DiagnosticService(lambda steps: None, synchronous=True, recorder=recorded.append)
    for m in [intent(), snap_msg(), snap_msg(revision=2, hole_mode="expression_half"),
              snap_msg(revision=3, hole_mode="free"), {"op": "diagnostic", "action": "check", "scope": A.to_dict()}]:
        service.handle_message(m)
    result = replay(recorded)
    assert result["match"]
    assert [k[3] for k in result["recorded"]] == ["warn", "clear", "warn", "warn"]


def test_state_view_for_dashboards(svc):
    svc.handle_message(intent())
    svc.handle_message(snap_msg())
    view = svc.snapshot_state()
    assert view["focus"]["document"] == "PartA"
    assert view["scopes"][0]["active_finding"]["status"] == "violated"
    assert view["declarations"][0]["relation"] == "centered_between_sides"
