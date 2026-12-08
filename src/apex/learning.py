"""A self-paced CAD curriculum and its prerequisite rules."""
from dataclasses import dataclass
from functools import cache


@dataclass(frozen=True)
class Task:
    title: str
    action: str
    check: str


@dataclass(frozen=True)
class Skill:
    id: str
    title: str
    stage: int
    row: int
    outcome: str
    requires: tuple[str, ...]
    tasks: tuple[Task, ...]


STAGES = ("Novice", "Applied basics", "Intermediate")

SKILLS = (
    Skill("workspace", "CAD workspace", 0, 0, "Set up a document and move around a model confidently.", (), (
        Task("Start a project", "Create a new CAD document and save it as Sketch Practice.",
             "Close and reopen the saved file."),
        Task("Use standard views", "Switch between Top, Front and Isometric, then fit the view to the model or origin.",
             "Identify which axes are visible in Top view."),
        Task("Select through the model tree", "Create a temporary box, select it from the tree, and toggle its visibility twice.",
             "The body becomes hidden and visible without being deleted."),
    )),
    Skill("sketch", "Sketch geometry", 0, 1, "Create clean profiles on a plane.", ("workspace",), (
        Task("Open an XY sketch", "Create a sketch on the XY plane and rename it Plate Profile.",
             "Editing opens in Top view with the sketch origin visible."),
        Task("Draw a closed rectangle", "Draw a rectangle starting at the origin. Keep four connected sides.",
             "All four corners join and no segment overlaps another."),
        Task("Build a second profile", "On a separate sketch, draw a circle and place its centre on the origin.",
             "Dragging changes its size while the centre stays at the origin."),
    )),
    Skill("dimensions", "Dimensions", 0, 2, "Control the size of a sketch with editable constraints.", ("sketch",), (
        Task("Dimension a plate", "Set your rectangle to 80 mm wide and 50 mm high.",
             "Both dimensions appear on separate axes and can be edited."),
        Task("Specify a hole size", "Add a diameter constraint of 10 mm to your circle.",
             "The circle shows a diameter of 10 mm, equivalent to a 5 mm radius."),
        Task("Test an edit", "Change the plate width to 100 mm, recompute, then restore 80 mm.",
             "The height stays 50 mm and the sketch reports no conflicting constraints."),
    )),
    Skill("constraints", "Design intent", 1, 0, "Keep relationships intact when dimensions change.", ("dimensions",), (
        Task("Identify remaining freedom", "Open your plate sketch and try dragging a corner and the whole rectangle.",
             "Explain which geometry can move and why."),
        Task("Constrain the outline", "Anchor one corner and use horizontal, vertical and size constraints to fix the outer profile.",
             "The solver reports zero degrees of freedom for the outer profile."),
        Task("Keep a hole centred", "Tie a circle centre to the outline midpoint using symmetry or half-width and half-height dimensions.",
             "Changing the width from 80 to 100 mm moves the centre to 50 mm from the left edge."),
    )),
    Skill("solid", "Solid features", 1, 1, "Turn a closed sketch into a parametric solid.", ("dimensions",), (
        Task("Create a base solid", "Extrude the 80 × 50 mm rectangle by 8 mm. In FreeCAD, use Pad.",
             "The resulting solid measures 80 × 50 × 8 mm."),
        Task("Update thickness", "Edit the extrusion length to 12 mm and then restore 8 mm.",
             "The thickness changes while the plan view stays the same."),
        Task("Read the feature tree", "Rename the extrusion Base Plate and locate its source sketch.",
             "You can edit the source sketch and the extrusion as separate features."),
    )),
    Skill("pocket", "Cuts and finishing", 1, 2, "Create subtractive features and finish selected edges.", ("solid",), (
        Task("Sketch a cut", "Create a sketch on the upper plate face. Draw a Ø10 mm circle near the centre.",
             "The cut profile is closed and lies inside the plate."),
        Task("Make a through-hole", "Cut the circle through the full thickness. In FreeCAD, use Pocket → Through all.",
             "The hole is visible from Top and Bottom and remains through when thickness changes."),
        Task("Chamfer the rim", "Apply a 0.5 mm chamfer to the top circular rim only.",
             "The other end stays square and the model recomputes."),
    )),
    Skill("parametric", "Parametric edits", 2, 0, "Change a model predictably and diagnose constraint problems.", ("constraints", "solid"), (
        Task("Drive a dimension", "Give the plate width a name and use half the width to position a feature.",
             "Editing the width updates the dependent position without editing it separately."),
        Task("Repair a redundant constraint", "On a copy, add a redundant dimension, inspect the solver message, and remove the duplicate.",
             "The model recomputes and the original design relationship still holds."),
        Task("Check a resize", "Change the width, compare expected and actual feature positions, then restore the original dimensions.",
             "Record which position moved, which dimension stayed fixed, and why."),
    )),
    Skill("capstone", "Mounting plate", 2, 2, "Combine sketch, solid, cut and verification skills in a finished part.",
          ("pocket", "parametric"), (
        Task("Build the base", "Create a new 100 × 60 × 8 mm plate from a constrained rectangle.",
             "The feature tree shows a named base sketch and extrusion, and the three sizes match."),
        Task("Cut two mounting holes", "Place two Ø8 mm through-holes, centred across the width and 20 mm in from the two short ends.",
             "Each hole has the required diameter and end offset. Both cuts pass through the plate."),
        Task("Prove the design intent", "Increase plate length to 120 mm and verify the offsets. Restore 100 mm and save the final CAD document.",
             "The hole spacing grows from 60 to 80 mm. Both end offsets remain 20 mm."),
    )),
)
BY_ID = {skill.id: skill for skill in SKILLS}
TASK_IDS = {f"{skill.id}/{index}" for skill in SKILLS for index in range(len(skill.tasks))}


class SkillProgress:
    def __init__(self, completed=()):
        self.completed = set(completed) & TASK_IDS

    def status(self, skill_id):
        @cache
        def status(node):
            skill = BY_ID[node]
            if any(status(required) != "Complete" for required in skill.requires):
                return "Locked"
            count = self.count(node)
            if count == len(skill.tasks):
                return "Complete"
            return "In progress" if count else "Available"

        return status(skill_id)

    def count(self, skill_id):
        return sum(f"{skill_id}/{index}" in self.completed for index in range(len(BY_ID[skill_id].tasks)))

    def finish_lesson(self, skill_id):
        if self.status(skill_id) == "Locked":
            return False
        self.completed.update(f"{skill_id}/{index}" for index in range(len(BY_ID[skill_id].tasks)))
        return True

    def set_task(self, skill_id, index, checked):
        key = f"{skill_id}/{index}"
        if key not in TASK_IDS or self.status(skill_id) == "Locked":
            return False
        if checked:
            self.completed.add(key)
        else:
            self.completed.discard(key)
        return True
