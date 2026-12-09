import sys
from pathlib import Path

from apex.guide import catalog, context, prompts
from apex.guide.plan import parse_plan

TOOLS = Path(__file__).resolve().parents[3] / "tools"

STATE = {
    "application": "AutoCAD 2025", "active_document": "plate.dwg", "command": "LINE", "space": "Model",
    "selection": ["Line 2A1"],
    "modes": {"osnap": True, "osnap_modes": ["Endpoint", "Midpoint", "Center"], "ortho": False, "polar": True,
              "dynamic_input": True, "grid": False, "snap": False},
    "documents": [{"name": "plate.dwg", "label": "plate.dwg", "file": "C:/work/plate.dwg", "units": "mm",
                   "current_layer": "0", "layers": ["0", "Holes"], "extent": "(0, 0) to (80, 50)",
                   "objects": [{"name": "2A1", "label": "Line 2A1", "type": "line", "layer": "0",
                                "props": {"from": "(0, 0)", "to": "(80, 0)", "length": 80.0}},
                               {"name": "2A3", "label": "Circle 2A3", "type": "circle", "layer": "Holes",
                                "props": {"center": "(40, 25)", "radius": 5.0}}]}],
}


def test_autocad_tools_are_command_names_with_ribbon_places_and_aliases():
    assert catalog.AUTOCAD["LINE"] == "Line"
    assert catalog.AUTOCAD["DIMLINEAR"] == "Dimension: Linear"       # ambiguous label gets its qualifier
    assert catalog.AUTOCAD["DIM"] == "Dimension"
    assert catalog.AUTOCAD["BLOCK"] == "Block: Create"
    assert catalog.AUTOCAD["LAYER"] == "Layer Properties"
    assert catalog.AUTOCAD_PANELS["CIRCLE"] == "Home > Draw"
    assert catalog.AUTOCAD_CORE <= set(catalog.AUTOCAD)
    assert set(catalog.AUTOCAD_CORE_IDS) == catalog.AUTOCAD_CORE      # every core id exists
    text = catalog.autocad_tools_text({"LINE": catalog.AUTOCAD["LINE"], "ZOOM": catalog.AUTOCAD["ZOOM"]})
    assert text == "  Home > Draw: LINE=Line (alias L)\n  View > Navigate: ZOOM=Zoom (alias Z)"


def test_autocad_prompt_is_2d_and_names_autocad_commands():
    shown = {k: catalog.AUTOCAD[k] for k in catalog.AUTOCAD_CORE}
    text = prompts.system_prompt("autocad", shown, level="basic")
    assert "inside AutoCAD" in text and "2D drafting" in text
    assert "@80,0" in text and "Home tab > Draw panel" in text and "[3P/2P/Ttr]" in text
    assert "Sketcher" not in text and "PartDesign" not in text and "workbench drop-down" not in text
    assert "QCAD" not in text
    assert "RECTANG=Rectangle (alias REC)" in text
    assert "References" not in text
    grounded = prompts.system_prompt("autocad", shown, grounded=True)
    assert "AutoCAD documentation" in grounded
    # the other applications keep their own prompts
    assert "AutoCAD" not in prompts.system_prompt("freecad", {"PartDesign_Pad": "Pad"})
    assert "AutoCAD" not in prompts.system_prompt("qcad", {"Line2P": "Line from 2 Points"})


def test_autocad_plan_tools_are_validated_against_the_autocad_list():
    reply = ('{"title": "Plate", "steps": [{"instruction": "Start Rectangle (type REC).", "tool": "RECTANG", '
             '"region": {"space": "world", "center": [0, 0], "radius": 5, "label": "start"}}, '
             '{"instruction": "Use Pad.", "tool": "PartDesign_Pad"}]}')
    plan = parse_plan(reply, catalog.AUTOCAD)
    assert [s.tool for s in plan.steps] == ["RECTANG", None]
    assert plan.steps[0].region.space == "world"


def test_autocad_state_is_described_for_the_prompt():
    tracker = context.ContextTracker(clock=lambda: 0.0)
    tracker.set_state("autocad", STATE, "connect")
    text = tracker.summary("autocad")
    assert "Drawing: plate.dwg (units mm). Layers: 0 (current), Holes. Extent: (0, 0) to (80, 50)." in text
    assert "- Line 2A1 on layer 0: from (0, 0), to (80, 0), length 80" in text
    assert "Running command: LINE." in text and "Selected: Line 2A1." in text
    assert "Object Snap on (Endpoint, Midpoint, Center), Ortho off, Polar on, Dynamic Input on" in text
    assert "has 2 objects; build on them" in text
    assert "Workbench" not in text and "layout" not in text


def test_autocad_state_notes_layouts_unsaved_drawings_and_no_command():
    state = dict(STATE, command="", space="Layout1", modes={},
                 documents=[dict(STATE["documents"][0], file="", objects=[])])
    text = context.describe_autocad(state, [])
    assert "(units mm, never saved)" in text
    assert "in a layout (Layout1)" in text
    assert "No command is running." in text and "Drafting modes" not in text
    assert "is empty; draw in it" in text


def test_autocad_changes_are_recorded_like_freecad():
    tracker = context.ContextTracker(clock=lambda: 0.0)
    tracker.set_state("autocad", STATE)
    moved = {**STATE, "documents": [dict(STATE["documents"][0], objects=[
        dict(STATE["documents"][0]["objects"][0], props={"from": "(0, 0)", "to": "(100, 0)", "length": 100.0})])]}
    tracker.set_state("autocad", moved)
    history = tracker.history("autocad")
    assert "Line 2A1 (2A1): to (80, 0) -> (100, 0); length 80 -> 100" in history
    assert "deleted Circle 2A3 (2A3)" in history


def test_empty_and_missing_drawing_starting_points():
    assert "is empty" in context.autocad_starting_point({"name": "Drawing1.dwg", "objects": []})
    assert "QNEW" in context.autocad_starting_point(None)
    assert "has 1 object;" in context.autocad_starting_point({"name": "a", "objects": [{"name": "1"}]})


def test_live_autocad_labels_keep_their_qualifier():
    live = {"labels": {"DIMLINEAR": "Linear", "LINE": "Line", "BLOCK": "Create", "MYCMD": "Mine"}}
    labels = catalog.qualify_live("autocad", live)["labels"]
    assert labels == {"DIMLINEAR": "Dimension: Linear", "LINE": "Line", "BLOCK": "Block: Create", "MYCMD": "Mine"}


def test_service_merges_the_autocad_live_list():
    from apex.guide.service import GuideService
    from cangi.presenter import OverlayPresenter
    from cangi.walkthrough import WalkthroughController
    controller = WalkthroughController()
    service = GuideService(None, controller, OverlayPresenter(controller, []))
    service.set_commands("autocad", {"op": "cad_commands", "labels": {"DIMLINEAR": "Linear", "LINE": "Linie"},
                                     "toolbar": {"MYCMD": ["My Tool", "Add-ins > Mine"]}})
    assert service.catalogs["autocad"]["DIMLINEAR"] == "Dimension: Linear"
    assert service.catalogs["autocad"]["LINE"] == "Linie"               # the user's language wins
    assert service.catalogs["autocad"]["MYCMD"] == "My Tool"
    assert service.toolbars["autocad"]["MYCMD"] == "Add-ins > Mine"
    assert "autocad" not in service.mac
    # the AutoCAD for Mac plugin names itself so: its prompt speaks of Tool Sets and menus
    service.set_commands("autocad", {"op": "cad_commands", "version": "AutoCAD 2027 for Mac",
                                     "labels": {"LINE": "Line"}, "toolbar": {"LINE": ["Line", "Drafting > Draw"]}})
    assert "autocad" in service.mac and service.toolbars["autocad"]["LINE"] == "Drafting > Draw"
    service.set_commands("autocad", {"op": "cad_commands", "version": "AutoCAD 2025", "labels": {"LINE": "Line"}})
    assert "autocad" not in service.mac


def test_autocad_corpus_names_real_autocad_commands_and_stays_in_autocad():
    from apex.rag.corpus import CURATED, load_corpus
    from apex.rag.index import KnowledgeBase
    passages = load_corpus([CURATED])
    autocad = [p for p in passages if p.platform == "autocad"]
    assert len({p.doc for p in autocad}) >= 8
    for p in autocad:
        assert set(p.commands) <= set(catalog.AUTOCAD), p.commands
    kb = KnowledgeBase(passages, embedder=None, mode="bm25")
    assert {kb.passages[i].platform for i in kb._eligible("autocad")} <= {"autocad", "any"}
    assert "autocad" not in {kb.passages[i].platform for i in kb._eligible("qcad")}
    top = kb.ranked("how do I draw a circle with a radius", platform="autocad")[0]
    assert top.platform == "autocad" and "CIRCLE" in top.commands


def _update_tool():
    sys.path.insert(0, str(TOOLS))
    try:
        import update_autocad_commands
    finally:
        sys.path.remove(str(TOOLS))
    return update_autocad_commands


def test_update_tool_reads_ribbon_macros_and_pgp_aliases(tmp_path):
    tool = _update_tool()
    assert tool.macro_command("^C^C_circle _2p") == "CIRCLE"
    assert tool.macro_command("'_.zoom _e") == "ZOOM"
    assert tool.macro_command("^C^C_-layer") == "LAYER"
    assert tool.macro_command("") == ""
    pgp = tmp_path / "acad.pgp"
    pgp.write_text("; comment\nL,        *LINE\nLI,       *LIST\nC,        *CIRCLE\nCIR,      *CIRCLE\n")
    assert tool.read_pgp(pgp) == {"LINE": ["l"], "LIST": ["li"], "CIRCLE": ["c", "cir"]}


def test_update_tool_merges_the_ribbon_into_the_curated_list():
    tool = _update_tool()
    base = {"autocad": "2025", "commands": {
        "CIRCLE": {"label": "Circle", "tip": "Draw a circle", "tab": "Home", "panel": "Draw", "ribbon": "Home > Draw",
                   "commands": ["circle", "c"], "shortcut": ""},
        "ORTHO": {"label": "Ortho Mode", "tip": "", "tab": "Status bar", "panel": "Status bar",
                  "ribbon": "Status bar", "commands": ["ortho"], "shortcut": "F8"}}}
    dump = {"version": "2026", "buttons": [
        {"macro": "^C^C_circle", "label": "Kreis", "tab": "Home", "panel": "Draw", "tip": ""},
        {"macro": "^C^C_circle _2p", "label": "2-Point", "tab": "Home", "panel": "Draw"},
        {"macro": "^C^C_revsurf", "label": "Revolved Surface", "tab": "3D Tools", "panel": "Modeling"},
        {"id": "CENTERMARK", "label": "Center Mark", "tab": "Annotate", "panel": "Centerlines", "tip": "Marks centers"}]}
    data = tool.merge(base, dump, {"CIRCLE": ["c", "cir"], "CENTERMARK": ["cm"]})
    c = data["commands"]
    assert data["autocad"] == "2026"
    assert c["CIRCLE"]["label"] == "Kreis" and c["CIRCLE"]["tip"] == "Draw a circle"   # first button, tip kept
    assert c["CIRCLE"]["commands"] == ["circle", "c", "cir"]
    assert c["CENTERMARK"] == {"label": "Center Mark", "tip": "Marks centers", "commands": ["centermark", "cm"],
                               "shortcut": "", "tab": "Annotate", "panel": "Centerlines",
                               "ribbon": "Annotate > Centerlines"}
    assert "REVSURF" not in c                       # 3D tab: not a drafting command
    assert c["ORTHO"]["ribbon"] == "Status bar"     # curated entries the ribbon does not show stay


def test_autocad_for_mac_prompt_names_tool_sets_and_menus():
    shown = {k: catalog.AUTOCAD[k] for k in catalog.AUTOCAD_CORE}
    text = prompts.system_prompt("autocad", shown, level="basic", mac=True)
    assert "inside AutoCAD for Mac" in text and "has no ribbon" in text
    assert "Tool Sets > Drafting > Draw" in text and "Draw > Line" in text and "marks it in the menu bar" in text
    assert "ribbon button" not in text and "Home tab > Draw panel" not in text
    assert "Available commands by tool set group or menu" in text
    intermediate = prompts.system_prompt("autocad", shown, level="intermediate", mac=True)
    assert "the Tool Sets palette, the menus, the command line" in intermediate
    # every replaced phrase exists in the Windows prompt, so none is silently skipped
    windows = "\n".join(prompts.system_prompt("autocad", shown, level=lv) for lv in ("basic", "intermediate"))
    assert all(ribbon in windows for ribbon, _ in prompts.AUTOCAD_MAC_WORDING)
