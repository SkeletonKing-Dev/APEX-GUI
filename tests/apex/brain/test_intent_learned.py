import json

import pytest

from apex.brain.contracts import Scope
from apex.brain.intent import model as M
from apex.brain.intent.features import FEATURES, extract
from apex.brain.intent.learned import LearnedInferrer
from apex.brain.intent.synth import CLASSES, UNFAMILIAR, generate
from apex.brain.intent.train import DEFAULT_ARTIFACT, split, train
from apex.brain.records import CENTERED, FIXED_LEFT, FREE
from apex.brain.policy import PolicyConfig
from apex.brain.service import DiagnosticService, ServiceConfig
from apex.brain.sketches import rect_with_hole
from apex.brain.state import StateStore


@pytest.fixture(scope="module")
def small_artifact():
    return train(n_participants=18, sessions_per_participant=6, seed=3, iters=120)


def test_features_separate_construction_from_appearance():
    defect = extract(rect_with_hole(hole_mode="fixed_left"), "g4", None)
    robust = extract(rect_with_hole(hole_mode="expression_half"), "g4", None)
    free = extract(rect_with_hole(hole_mode="free"), "g4", None)
    assert defect["geo_centered"] == pytest.approx(1.0) == robust["geo_centered"]
    assert defect["con_x_from_left"] == 1 and defect["con_x_value_is_half"] == 1
    assert robust["con_x_tracks_width"] == 1 and free["con_x_free"] == 1
    assert defect["hist_mask"] == 0 and set(defect) == set(FEATURES)


def test_recentering_after_resize_is_visible_in_history():
    store = StateStore()
    s = Scope("t", "D", "S")
    for snap in [rect_with_hole(scope=s, revision=1),
                 rect_with_hole(scope=s, revision=2, width=100.0, hole_x=40.0),
                 rect_with_hole(scope=s, revision=3, width=100.0, hole_x=50.0)]:
        store.accept(snap)
    f = extract(snap, "g4", store.history(s))
    assert f["hist_recentered"] == 1 and f["hist_kept_offset"] == 0


def test_softmax_learns_a_separable_problem():
    m = M.SoftmaxModel(["a", "b"], ["bias", "x"])
    X = [[1.0, 0.0]] * 20 + [[1.0, 1.0]] * 20
    y = [0] * 20 + [1] * 20
    losses = m.fit(X, y, iters=200)
    assert losses[-1] < losses[0] and m.proba([1.0, 1.0])[1] > 0.8


def test_temperature_scaling_reduces_overconfidence():
    probs = [[0.99, 0.01]] * 70 + [[0.01, 0.99]] * 30
    y = [0] * 60 + [1] * 10 + [1] * 25 + [0] * 5
    T = M.fit_temperature(probs, y)
    assert T > 1.0
    assert M.metrics([M.temper(p, T) for p in probs], y, ["a", "b"])["nll"] < M.metrics(probs, y, ["a", "b"])["nll"]


def test_temporal_filter_accumulates_consistent_evidence_and_can_switch():
    f = M.TemporalFilter([1 / 3] * 3, stay=0.9)
    seq = [[0.6, 0.2, 0.2]] * 4 + [[0.05, 0.9, 0.05]] * 6
    out = f.run(seq)
    assert out[3][0] > 0.9 and out[-1][1] > 0.9


def test_abstention_and_metrics():
    assert M.decide([0.5, 0.45, 0.05], 0.6, 0.1)[0] is None
    assert M.decide([0.9, 0.05, 0.05], 0.6, 0.1)[0] == 0
    m = M.metrics([[0.9, 0.1], [0.2, 0.8]], [0, 1], ["a", "b"])
    assert m["accuracy"] == 1 and m["macro_f1"] == 1 and m["brier"] == pytest.approx(0.05)


def test_splits_are_grouped_by_participant_and_hold_out_a_family():
    parts = split(generate(20, 4, seed=1))
    people = {k: {s.participant for s in v} for k, v in parts.items() if k != "unfamiliar"}
    assert not (people["train"] & people["validation"]) and not (people["train"] & people["test"])
    assert all(s.family == UNFAMILIAR for s in parts["unfamiliar"])
    assert all(s.family != UNFAMILIAR for k in ("train", "validation", "test") for s in parts[k])


def test_training_report_is_complete_and_honest(small_artifact):
    a = small_artifact
    assert "synthetic" in a["data"]
    for name in ("test", "unfamiliar"):
        for v in ("static", "temporal"):
            r = a["evaluation"][name][v]
            assert 0 <= r["accuracy"] <= 1 and "selective" in r and "risk_coverage" in r
    assert a["temporal"]["gate"]["min_p"] >= 0.4


def test_identifiability_slice_is_mostly_abstained(small_artifact):
    sl = small_artifact["evaluation"]["test"]["temporal"].get("identifiability_slice")
    assert sl is None or sl["abstention_rate"] >= 0.6


def packaged():
    return LearnedInferrer.load()


@pytest.mark.skipif(not DEFAULT_ARTIFACT.exists(), reason="no packaged model")
def test_packaged_model_abstains_on_the_identical_pair():
    inf = packaged()
    belief = inf.belief(rect_with_hole(), "g4", [])
    assert belief.source == "inferred" and belief.status == "ambiguous"
    assert belief.probabilities[CENTERED] + belief.probabilities[FIXED_LEFT] > 0.8


@pytest.mark.skipif(not DEFAULT_ARTIFACT.exists(), reason="no packaged model")
def test_packaged_model_reads_free_and_tracked_constructions():
    inf = packaged()
    free = inf.belief(rect_with_hole(hole_mode="free", hole_x=27.3), "g4", []).probabilities
    assert max(free, key=free.get) == FREE
    tracked = inf.belief(rect_with_hole(hole_mode="expression_half"), "g4", []).probabilities
    assert max(tracked, key=tracked.get) == CENTERED


def intent_step(steps):
    found = [s for s in steps if s["kind"] == "intent"]
    return found[0]["payload"] if found else None


@pytest.mark.skipif(not DEFAULT_ARTIFACT.exists(), reason="no packaged model")
def test_service_uses_inferred_intent_only_on_request_when_inferred_warnings_are_off():
    frames = []
    config = ServiceConfig(policy=PolicyConfig(allow_inferred_warnings=False))
    svc = DiagnosticService(frames.append, config, inferrer=packaged(), synchronous=True)
    records = []
    svc.subscribe(records.append)
    scope = Scope("e", "D", "S")
    svc.handle_message({"op": "snapshot", "snapshot": rect_with_hole(scope=scope, hole_mode="free", hole_x=27.3).to_dict()})
    trace = [r for r in records if r["type"] == "trace"][-1]
    assert trace["beliefs"]["g4"]["source"] == "inferred"
    assert trace["decision"]["action"] in ("silent", "clear")
    assert all(s["kind"] == "intent" for f in frames for s in f)


@pytest.mark.skipif(not DEFAULT_ARTIFACT.exists(), reason="no packaged model")
def test_service_publishes_the_inferred_intent_for_the_active_sketch():
    frames = []
    svc = DiagnosticService(frames.append, inferrer=packaged(), synchronous=True)
    scope = Scope("e", "D", "S")
    svc.handle_message({"op": "snapshot", "snapshot": rect_with_hole(scope=scope, hole_mode="free", hole_x=27.3).to_dict()})
    view = intent_step(frames[-1])
    assert view["declared"] is None and view["inferred_warnings"] is True
    hole = view["holes"][0]
    assert hole["source"] == "inferred" and hole["p"] is not None
    assert hole["offset_left_mm"] == pytest.approx(27.3) and hole["offset_right_mm"] == pytest.approx(52.7)
    assert view["headline"].startswith("Inferred:")
    assert view["scope"]["sketch"] == "S"


@pytest.mark.skipif(not DEFAULT_ARTIFACT.exists(), reason="no packaged model")
def test_intent_view_says_unsure_on_the_identical_pair_and_follows_a_declaration():
    frames = []
    svc = DiagnosticService(frames.append, inferrer=packaged(), synchronous=True)
    scope = Scope("e", "D", "S")
    svc.handle_message({"op": "snapshot", "snapshot": rect_with_hole(scope=scope).to_dict()})
    assert intent_step(frames[-1])["headline"].startswith("Inferred: unsure")
    svc.handle_message({"op": "diagnostic", "action": "intent", "relation": CENTERED, "scope": scope.to_dict()})
    view = intent_step(frames[-1])
    assert view["declared"]["relation"] == CENTERED
    assert view["holes"][0]["source"] == "declared"
    assert view["headline"] == "Declared: holes stay centred"
    svc.handle_message({"op": "diagnostic", "action": "clear_intent"})
    assert intent_step(frames[-1])["declared"] is None


def test_artifact_is_valid_json():
    if DEFAULT_ARTIFACT.exists():
        a = json.loads(DEFAULT_ARTIFACT.read_text())
        assert a["classes"] == list(CLASSES) and len(a["weights"]) == 3
