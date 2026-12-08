from apex.guide import catalog, context, prompts
from apex.guide.plan import parse_plan

STATE = {
    "application": "QCAD 3.32.6", "active_document": "plate.dxf", "tool": "Line from 2 Points",
    "selection": ["Line 12"],
    "documents": [{"name": "plate.dxf", "label": "plate.dxf", "units": "mm", "current_layer": "0",
                   "layers": ["0", "Holes"], "extent": "(0, 0) to (80, 50)",
                   "objects": [{"name": "line-12", "label": "Line 12", "type": "line", "layer": "0",
                                "props": {"from": "(0, 0)", "to": "(80, 0)", "length": 80.0}},
                               {"name": "circle-14", "label": "Circle 14", "type": "circle", "layer": "Holes",
                                "props": {"center": "(40, 25)", "radius": 5.0}}]}],
}


def test_qcad_tools_come_from_qcad_with_typed_commands():
    assert catalog.QCAD["Line2P"] == "Line from 2 Points"
    assert catalog.QCAD["CircleCR"] == "Circle: Center, Radius"      # ambiguous label gets its panel
    assert catalog.QCAD["Trim"] == "Trim"
    assert catalog.QCAD_CORE <= set(catalog.QCAD)
    text = catalog.qcad_tools_text({"Line2P": catalog.QCAD["Line2P"]})
    assert text == "  Line: Line2P=Line from 2 Points (type l)"


def test_qcad_prompt_is_2d_and_names_qcad_tools():
    shown = {k: catalog.QCAD[k] for k in catalog.QCAD_CORE}
    text = prompts.system_prompt("qcad", shown, level="basic")
    assert "QCAD, a 2D drafting application" in text
    assert "@80,0" in text and "Escape" in text
    assert "Sketcher" not in text and "PartDesign" not in text and "workbench drop-down" not in text
    assert "ShapeRectangleSize=Rectangle with Size (type rs)" in text
    # FreeCAD keeps its own prompt
    assert "QCAD" not in prompts.system_prompt("freecad", {"PartDesign_Pad": "Pad"})


def test_qcad_plan_tools_are_validated_against_the_qcad_list():
    reply = ('{"title": "Plate", "steps": [{"instruction": "Start Rectangle with Size (type rs).", '
             '"tool": "ShapeRectangleSize"}, {"instruction": "Use Pad.", "tool": "PartDesign_Pad"}]}')
    plan = parse_plan(reply, catalog.QCAD)
    assert [s.tool for s in plan.steps] == ["ShapeRectangleSize", None]


def test_qcad_state_is_described_for_the_prompt():
    tracker = context.ContextTracker(clock=lambda: 0.0)
    tracker.set_state("qcad", STATE, "connect")
    text = tracker.summary("qcad")
    assert "Drawing: plate.dxf (units mm). Layers: 0 (current), Holes. Extent: (0, 0) to (80, 50)." in text
    assert "- Line 12 on layer 0: from (0, 0), to (80, 0), length 80" in text
    assert "Active tool: Line from 2 Points." in text and "Selected: Line 12." in text
    assert "has 2 entities; build on them" in text
    assert "Workbench" not in text


def test_qcad_changes_are_recorded_like_freecad():
    tracker = context.ContextTracker(clock=lambda: 0.0)
    tracker.set_state("qcad", STATE)
    moved = {**STATE, "documents": [dict(STATE["documents"][0], objects=[
        dict(STATE["documents"][0]["objects"][0], props={"from": "(0, 0)", "to": "(100, 0)", "length": 100.0})])]}
    tracker.set_state("qcad", moved)
    history = tracker.history("qcad")
    assert "Line 12 (line-12): to (80, 0) -> (100, 0); length 80 -> 100" in history
    assert "deleted Circle 14 (circle-14)" in history


def test_empty_and_missing_drawing_starting_points():
    assert "is empty" in context.qcad_starting_point({"name": "Untitled 1", "objects": []})
    assert "NewFile" in context.qcad_starting_point(None)


def test_qcad_corpus_names_real_qcad_commands_and_apex_passages_stay_in_freecad():
    from apex.rag.corpus import CURATED, load_corpus
    from apex.rag.index import KnowledgeBase
    passages = load_corpus([CURATED])
    qcad = [p for p in passages if p.platform == "qcad"]
    assert len({p.doc for p in qcad}) >= 8
    for p in qcad:
        assert set(p.commands) <= set(catalog.QCAD), p.commands
    kb = KnowledgeBase(passages, embedder=None, mode="bm25")
    platforms = {kb.passages[i].platform for i in kb._eligible("qcad")}
    assert platforms <= {"qcad", "any"}
    assert "apex" in {kb.passages[i].platform for i in kb._eligible("freecad")}
    top = kb.ranked("how do I draw a circle with a radius", platform="qcad")[0]
    assert top.platform == "qcad" and "CircleCR" in top.commands
