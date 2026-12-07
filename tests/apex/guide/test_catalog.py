"""The guide's FreeCAD tool list comes from FreeCAD itself (tools/update_freecad_commands.py)."""
import json

from apex.guide import prompts
from apex.guide.catalog import FREECAD, WORKBENCH_SELECTOR, tools_text
from apex.guide.plan import parse_plan


def test_real_freecad_labels():
    assert FREECAD["PartDesign_Body"] == "New Body"
    assert FREECAD["Sketcher_CreateTriangle"] == "Triangle"
    assert FREECAD["Sketcher_ConstrainHorizontal"] == "Horizontal Constraint"
    assert len(FREECAD) > 150 and not any("_Comp" in k for k in FREECAD)


def test_tool_list_is_grouped_and_names_buttons():
    text = tools_text(FREECAD)
    assert "Sketch editing (only while a sketch is open): " in text
    assert "PartDesign_Body=New Body" in text and "Std_Workbench=workbench drop-down" in text
    assert "Other:" not in text
    system = prompts.system_prompt("freecad", FREECAD)
    assert 'PartDesign_Body is \\"New Body\\"' not in system and 'PartDesign_Body is "New Body"' in system


def test_any_listed_tool_survives_and_workbench_steps_get_the_selector():
    plan = parse_plan(json.dumps({"title": "t", "steps": [
        {"instruction": "Click Triangle", "tool": "Sketcher_CreateTriangle"},
        {"instruction": "Switch to the Part Design workbench", "tool": None},
        {"instruction": "Click Create Gizmo", "tool": "Made_Up"}]}), FREECAD)
    assert [s.tool for s in plan.steps] == ["Sketcher_CreateTriangle", WORKBENCH_SELECTOR, None]


def test_other_catalogs_still_list_plainly():
    assert tools_text({"LINE": "draw a line"}) == "  Other: LINE=draw a line"


# ----- live list from a plugin (cad_commands) ---------------------------------------------------

from apex.guide.catalog import KEEP, TOOLBARS, merge_live  # noqa: E402


def test_live_labels_win_missing_commands_drop_and_toolbar_buttons_are_added():
    base = {"A_One": "One", "A_Two": "Two", "A_Grouped": "Grouped", WORKBENCH_SELECTOR: "workbench drop-down"}
    live = {"labels": {"A_One": "Eins"},
            "toolbar": {"A_Grouped": ["Gruppe", "Tools"], "Addon_Gear": ["Involute Gear", "Gears"]}}
    m = merge_live(base, {}, {"A_Grouped", WORKBENCH_SELECTOR}, live, drop_missing=True)
    assert m.labels == {"A_One": "Eins", "A_Grouped": "Gruppe", WORKBENCH_SELECTOR: "workbench drop-down",
                        "Addon_Gear": "Involute Gear"}
    assert m.dropped == ["A_Two"] and m.relabelled == 2 and m.added == 1
    assert m.toolbars["Addon_Gear"] == "Gears"


def test_live_list_alone_works_for_an_app_without_a_base_list():
    m = merge_live({}, {}, set(), {"toolbar": {"QCAD_Line": ["Line", "Draw"]}})
    assert m.labels == {"QCAD_Line": "Line"}


def test_without_a_registry_nothing_is_dropped():
    m = merge_live({"A_One": "One"}, {}, set(), {"toolbar": {}})
    assert m.labels == {"A_One": "One"} and not m.dropped


def test_additions_are_capped_and_labels_cleaned(monkeypatch):
    from apex.guide import catalog
    monkeypatch.setattr(catalog, "MAX_ADDED", 80)
    toolbar = {"X_%d" % i: ["  Label\n %d " % i, "T"] for i in range(200)}
    m = merge_live({}, {}, set(), {"toolbar": toolbar})
    assert m.added == 80 and m.labels["X_0"] == "Label 0"


def test_freecad_live_list_keeps_drop_down_entries_the_registry_lacks():
    live = {"labels": {"PartDesign_Body": "New Body", "Sketcher_CreateLine": "Line"}, "toolbar": {}}
    m = merge_live(FREECAD, TOOLBARS["freecad"], KEEP["freecad"], live, drop_missing=True)
    assert "PartDesign_AdditiveBox" in m.labels and "Sketcher_CreateTriangle" in m.labels
    assert WORKBENCH_SELECTOR in m.labels and "PartDesign_Pad" not in m.labels


def test_by_default_unlisted_commands_stay():
    """FreeCAD registers some commands only once their workbench was opened (Part_Tube)."""
    m = merge_live(FREECAD, TOOLBARS["freecad"], KEEP["freecad"], {"labels": {"PartDesign_Body": "New Body"}})
    assert set(m.labels) == set(FREECAD) and not m.dropped



def test_summary_says_how_much_the_app_confirmed():
    m = merge_live({"A_One": "One", "A_Two": "Two", "A_Three": "Three"}, {}, set(),
                   {"labels": {"A_One": "One", "A_Two": "Zwei"}, "toolbar": {"A_One": ["One", "T"]}})
    assert m.summary() == ("3 tools: 2 of the 3 base tools named by the app (1 on its loaded toolbars), "
                           "1 relabelled, 0 added from its toolbars, 0 dropped")
