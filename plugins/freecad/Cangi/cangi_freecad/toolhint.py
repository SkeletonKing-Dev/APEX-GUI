"""What to tell the user when a step's toolbar button is not on screen. Pure logic, no Qt.

FreeCAD shows a command's toolbar button only in the workbenches that have it, and the Sketcher's
drawing and constraint tools only while a sketch is open for editing. When the guide's step needs
such a tool, the plugin highlights the workbench selector and says what to do first.
"""

# Command prefix -> (workbenches whose toolbars have it, workbench to suggest, its menu name)
WORKBENCHES = (
    ("PartDesign_", ("PartDesignWorkbench",), "PartDesignWorkbench", "Part Design"),
    ("Part_", ("PartWorkbench",), "PartWorkbench", "Part"),
    ("Sketcher_NewSketch", ("PartDesignWorkbench", "SketcherWorkbench", "PartWorkbench"),
     "PartDesignWorkbench", "Part Design"),
    ("Sketcher_", ("PartDesignWorkbench", "SketcherWorkbench", "PartWorkbench"),
     "PartDesignWorkbench", "Part Design"),
)

# Shown only while a sketch is in edit mode, whatever the workbench.
EDIT_ONLY_PREFIX = "Sketcher_"
EDIT_ANYWHERE = ("Sketcher_NewSketch", "Sketcher_EditSketch")


def _label(command):
    return command.split("_", 1)[-1] if "_" in command else command


def _workbench_name(workbench):
    return workbench[:-len("Workbench")] if workbench.endswith("Workbench") else workbench


def missing_tool(command, workbench, editing_sketch):
    """Why command's button is not visible and what to do: {"switch_to": workbench id or None,
    "text": message for the dock}. None when the command has no known place (just not shown)."""
    if not workbench:
        return None   # unknown (e.g. while switching): say nothing rather than something wrong
    for prefix, homes, suggest, menu in WORKBENCHES:
        if not command.startswith(prefix):
            continue
        if workbench not in homes:
            return {"switch_to": suggest,
                    "text": "The %s tool is in the %s workbench. Choose %s in the highlighted workbench "
                            "drop-down first (now: %s)." % (_label(command), menu, menu,
                                                            _workbench_name(workbench) or "none")}
        if command.startswith(EDIT_ONLY_PREFIX) and command not in EDIT_ANYWHERE and not editing_sketch:
            return {"switch_to": None,
                    "text": "The %s tool appears while a sketch is open. Double-click the sketch in the "
                            "model tree to open it first." % _label(command)}
        return None
    return None


def hidden_tool(command, toolbars, menu_path):
    """Message when the command's button exists but is not shown (its toolbar is hidden or full).
    toolbars: names of the toolbars holding it; menu_path: menu titles leading to it, or []."""
    text = "The %s button is not shown" % _label(command)
    if toolbars:
        text += " (toolbar %s is hidden; right-click the toolbar area to show it)" % toolbars[0]
    text += "."
    if menu_path:
        text += " Use the menu %s instead." % " > ".join(menu_path)
    return text


def grouped_tool(entry):
    """Message when the tool is inside a highlighted button's drop-down (FreeCAD 1.x tool groups)."""
    return ("%s is in the drop-down of the highlighted button: click the small arrow next to it and choose %s."
            % (entry, entry))
