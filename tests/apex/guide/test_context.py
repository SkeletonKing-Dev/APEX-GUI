import copy

from apex.guide.context import ContextTracker
from cangi.schema import Event


def ev(t, id="", type="", cmd=""):
    return Event(1, "freecad", t, id, type, command_context=cmd)


def test_summary_tracks_objects_and_mode():
    c = ContextTracker()
    assert c.summary("freecad") == "mode: unknown; objects: none"
    c.update(ev("object_created", "Body", "body", "partdesignworkbench"))
    c.update(ev("object_modified", "Sketch", "sketch", "sketch_edit"))
    assert c.summary("freecad") == "mode: sketch_edit; objects: Body (body), Sketch (sketch)"
    c.update(ev("object_deleted", "Sketch"))
    assert "Sketch" not in c.summary("freecad")
    c.update(ev("document_closed"))
    assert c.summary("freecad").endswith("objects: none")


def test_platforms_are_separate():
    c = ContextTracker()
    c.update(ev("object_created", "A", "box"))
    assert c.summary("autocad").endswith("objects: none")


# ----- full CAD state (cad_state messages) ----------------------------------------------------

BASE = {"workbench": "PartDesignWorkbench", "active_document": "Plate", "edit": None, "selection": [],
        "documents": [{"name": "Plate", "label": "Plate", "file": "", "objects": [
            {"name": "Body", "label": "Body", "type": "PartDesign::Body", "parent": None,
             "props": {"features": ["Sketch"], "tip": "Sketch"}},
            {"name": "Sketch", "label": "Sketch", "type": "Sketcher::SketchObject", "parent": "Body",
             "props": {"geometry": 5, "constraints": 6, "dof": 4, "named": {"Width": 80.0}, "on": "XY_Plane"}}]}]}


def state(**changes):
    s = copy.deepcopy(BASE)
    s.update(changes)
    return s


def obj(s, name):
    return next(o for o in s["documents"][0]["objects"] if o["name"] == name)


def test_nothing_open_means_start_from_a_new_document():
    c = ContextTracker()
    c.set_state("freecad", {"workbench": "StartWorkbench", "documents": [], "active_document": None},
                "connect")
    text = c.summary("freecad")
    assert "Open documents: none." in text
    assert text.endswith("Starting point: nothing is open, so the plan must start by creating a new document.")
    assert "already had work open" not in text


def test_model_open_before_apex_is_described_in_full():
    c = ContextTracker()
    c.set_state("freecad", state(), "connect")
    text = c.summary("freecad")
    assert "Workbench: PartDesign." in text and "Open documents: Plate (active, 2 objects, never saved)." in text
    assert "- Body [PartDesign::Body]: tip Sketch\n  - Sketch [Sketcher::SketchObject]: 5 geometry, " \
           "6 constraints, 4 degrees of freedom left, named Width=80, on XY_Plane" in text
    assert "already had work open" in text and "(2 objects in 1 document)" in text
    assert "already has a model in Plate (2 objects)" in text
    assert c.history("freecad") == []


def test_changes_are_recorded_in_order():
    c = ContextTracker()
    c.set_state("freecad", state(), "connect")
    s = state(workbench="SketcherWorkbench", edit={"document": "Plate", "object": "Sketch"})
    c.set_state("freecad", s)
    s = copy.deepcopy(s)
    obj(s, "Sketch")["props"].update(constraints=7, dof=0, fully_constrained=True, named={"Width": 100.0})
    s["edit"] = None
    s["documents"][0]["objects"].append({"name": "Pad", "label": "Pad", "type": "PartDesign::Pad",
                                         "parent": "Body", "props": {"Length": "10 mm"}})
    c.set_state("freecad", s)
    assert c.history("freecad") == [
        "switched to the Sketcher workbench",
        "opened Sketch for editing",
        "added Pad (PartDesign::Pad) in Body",
        "Sketch: constraints 6 -> 7; dof 4 -> 0; Width 80 -> 100",
        "closed Sketch",
    ]
    assert "Recent changes by the user (oldest first):\n- switched to the Sketcher workbench" in c.summary("freecad")


def test_repeated_edits_of_one_object_merge_and_a_revert_disappears():
    c = ContextTracker()
    c.set_state("freecad", state(), "connect")
    for dof in (3, 2, 1):
        s = state()
        obj(s, "Sketch")["props"]["dof"] = dof
        c.set_state("freecad", s)
    assert c.history("freecad") == ["Sketch: dof 4 -> 1"]
    c.set_state("freecad", state())
    assert c.history("freecad") == []


def test_errors_deletions_and_new_documents():
    c = ContextTracker()
    c.set_state("freecad", state(), "connect")
    s = state()
    obj(s, "Sketch")["error"] = True
    s["documents"].append({"name": "Unnamed", "label": "Unnamed", "objects": [{"name": "Box", "type": "Part::Box"}]})
    c.set_state("freecad", s)
    s = copy.deepcopy(s)
    s["documents"][0]["objects"] = s["documents"][0]["objects"][:1]
    c.set_state("freecad", s)
    assert c.history("freecad") == ["opened document Unnamed", "Sketch now fails to recompute", "deleted Sketch"]


def test_failing_objects_are_flagged_in_the_tree():
    c = ContextTracker()
    s = state()
    obj(s, "Sketch")["error"] = True
    c.set_state("freecad", s, "connect")
    assert "XY_Plane  FAILS TO RECOMPUTE" in c.summary("freecad")


def test_empty_document_and_no_active_document():
    c = ContextTracker()
    c.set_state("freecad", {"documents": [{"name": "Unnamed", "objects": []}], "active_document": "Unnamed"})
    assert "Model tree of Unnamed: empty." in c.summary("freecad")
    assert "is open and empty; build in it" in c.summary("freecad")
    c.set_state("freecad", {"documents": [{"name": "A", "objects": []}, {"name": "B", "objects": []}],
                            "active_document": None})
    assert "none is active" in c.summary("freecad")


def test_bad_state_is_ignored_and_other_platforms_keep_the_event_summary():
    c = ContextTracker()
    c.set_state("freecad", None)
    c.set_state("freecad", state(), "connect")
    c.update(Event(1, "autocad", "object_created", "L1", "line"))
    assert c.summary("autocad") == "mode: unknown; objects: L1 (line)"
    assert c.summary("freecad").startswith("Workbench: PartDesign.")


# ----- which sketch a request should change ---------------------------------------------------

def with_second_sketch(s):
    s["documents"][0]["objects"].append(
        {"name": "Sketch001", "label": "Holes", "type": "Sketcher::SketchObject", "parent": "Body",
         "props": {"geometry": 1, "constraints": 1}})
    return s


def focus(s):
    from apex.guide.context import sketch_focus
    return sketch_focus(s, s["documents"][0])


def test_sketch_being_edited_is_the_default():
    s = with_second_sketch(state(edit={"document": "Plate", "object": "Sketch", "type": "Sketcher::SketchObject"}))
    text = focus(s)
    assert text.startswith("Sketch Sketch is open for editing now.")
    assert "do not create a new sketch" in text and "do not tell them to open it" in text


def test_selected_sketch_beats_the_last_one():
    s = with_second_sketch(state(selection=["Plate.Sketch.Edge1"]))
    assert focus(s).startswith("Sketch Sketch is selected; no sketch is open for editing.")


def test_last_sketch_is_opened_first():
    text = focus(with_second_sketch(state()))
    assert text.startswith("Sketch Holes (Sketch001) is the most recent sketch")
    assert "begin with a step that opens it (double-click it in the model tree), then continue" in text


def test_no_sketch_needs_a_new_one():
    s = state()
    s["documents"][0]["objects"] = s["documents"][0]["objects"][:1]
    assert focus(s).startswith("There is no sketch yet")


def test_starting_point_names_the_current_sketch():
    c = ContextTracker()
    c.set_state("freecad", state(edit={"document": "Plate", "object": "Sketch", "type": "Sketcher::SketchObject"}))
    assert "Sketch Sketch is open for editing now." in c.summary("freecad").split("Starting point: ")[1]


def test_open_task_panel_fields_are_in_the_context():
    c = ContextTracker()
    c.set_state("freecad", state(task_panel={"title": "", "fields": ["Length", "Reversed", "OK", "Cancel"]}))
    assert "Open task panel, fields and buttons: Length, Reversed, OK, Cancel." in c.summary("freecad")


def test_sketch_constraints_are_listed_and_over_constraint_is_reported():
    c = ContextTracker()
    s = state()
    obj(s, "Sketch")["props"].update(shape=[{"kind": "line", "start": [0, 0], "end": [80, 0]}], constraint_list=[
        {"i": 0, "type": "DistanceX", "refs": [["g0", "start"], ["g0", "end"]], "value": 80.0, "name": "Width"}])
    c.set_state("freecad", s, "connect")
    text = c.summary("freecad")
    assert "4 degrees of freedom left, on XY_Plane" in text and "named Width" not in text
    assert "      constraints (as named in the Constraints list):\n" \
           "        Width: Horizontal distance from point (0, 0) to point (80, 0) = 80 mm" in text
    s = copy.deepcopy(s)
    obj(s, "Sketch")["props"].update(conflicting=[0], constraint_list=[])
    c.set_state("freecad", s)
    assert c.history("freecad") == ["Sketch: now over-constrained"]
    assert "OVER-CONSTRAINED (1 conflicting)" in c.summary("freecad")
