from typing import Dict, Optional, Sequence

from cangi.schema import EVENT_TYPES
from .catalog import APP_NAMES, WORKBENCH_SELECTOR, autocad_tools_text, qcad_tools_text, tools_text

SCHEMA = """{
  "title": "short title",
  "steps": [
    {
      "instruction": "one user action, imperative, max 2 sentences",
      "tool": "command id from the list, or null",
      "region": {"space": "sketch", "center": [x, y], "radius": r, "label": "short"} or null,
      "expect": {"event": "event type", "type": "entity type"} or null,
      "panel": "label of the task panel field or button this step uses, e.g. Length or OK" or null
    }
  ]
}"""


GROUNDING = (
    "- Reference passages from the {app} documentation are given with the request, numbered [1], [2]. "
    "Prefer them over memory: use the button names, menu paths, workbench names and values they give. "
    "If they do not cover something, keep that step short and generic rather than inventing details.\n")


LEVELS = ("basic", "intermediate", "advanced")
DEFAULT_LEVEL = "basic"

# How much to spell out, per learner level. Basic is the default: tell the user everything.
LEVEL_RULES = {
    "basic": (
        "- The user is a complete beginner who has never used CAD. Help as much as possible and assume "
        "nothing.\n"
        "- Include every action as its own step: switching workbench (the workbench drop-down in the "
        "toolbar, or View > Workbench), opening a sketch for editing (double-click it in the model tree), "
        "selecting the edges, points or objects a tool needs, leaving the sketch (Close), and clicking OK "
        "in task panels. Compare with the current state: if the needed workbench is not active or the "
        "needed sketch is not open, the first step switches to it or opens it.\n"
        "- Write each instruction as 2 to 5 short sentences: what to click, drag or type and in what order, "
        "and what they should see afterwards. Name each button as it is labelled in FreeCAD. Explain a CAD "
        "term (sketch, constraint, pad, body) in a few words the first time you use it. Give exact values "
        "to type.\n"
        "- 5 to 14 steps.\n"),
    "intermediate": (
        "- The user knows the basics: workbenches, the model tree, sketches and constraints. Do not explain "
        "those terms.\n"
        "- Still say when to switch workbench or open a sketch, in a short clause of the step that needs it "
        "(for example \"In Part Design, click Pocket\").\n"
        "- Write each instruction as 1 to 3 sentences with exact values. 3 to 10 steps.\n"),
    "advanced": (
        "- The user is experienced with CAD and FreeCAD. Be brief: name the tool, what to select and the "
        "values. Leave out navigation they will do anyway (switching workbench, opening the sketch) unless it "
        "is not obvious.\n"
        "- One sentence per instruction. 2 to 8 steps.\n"),
}


def system_prompt(platform: str, catalog: Dict[str, str], grounded: bool = False,
                  level: str = DEFAULT_LEVEL, toolbars: Optional[Dict[str, str]] = None,
                  tools: Optional[Dict[str, Dict]] = None, workbenches: Optional[Dict[str, str]] = None,
                  mac: bool = False) -> str:
    """catalog: the tools to list (core plus those retrieved for the question); workbenches: {id: name}
    of every workbench, listed so the model knows they exist. QCAD and AutoCAD have their own profiles (2D
    drafting); mac: AutoCAD for Mac (no ribbon)."""
    if platform == "qcad":
        return qcad_system_prompt(catalog, grounded, level, tools)
    if platform == "autocad":
        return autocad_system_prompt(catalog, grounded, level, tools, mac)
    app = APP_NAMES.get(platform, platform or "a CAD application")
    tool_list = tools_text(catalog, toolbars, tools, workbenches)
    if workbenches:
        tool_list += "\n  Workbenches in this application (switch with %s): %s" % (
            WORKBENCH_SELECTOR, ", ".join(sorted(n for n in workbenches.values() if n != "General")))
    return (
        "You are a CAD tutor inside %s. Guide the user through their task one action at a time.\n"
        "Reply with a single JSON object and nothing else (no markdown, no commentary):\n%s\n\n"
        "Rules:\n"
        "%s"
        "- Each step is one action the user can do and then confirm.\n"
        "- The plan takes the user from the current state to the finished result of the whole request. "
        "Opening a sketch, selecting something or switching workbench only prepares; such a step is never "
        "the whole plan, so always continue with the steps that do what was asked.\n"
        "- Do not say where a toolbar button is on the screen. The app outlines the button when it is "
        "visible.\n"
        "- tool: the toolbar command the user clicks in this step, as an id from the tool list exactly; the "
        "app outlines that button (also inside drop-down groups) and the workbench drop-down when the button "
        "is in another workbench. Every step that clicks a toolbar button must set tool; a step that switches "
        "workbench uses %s. Use null only for steps without a button (double-click in the tree, drag, type "
        "a value).\n"
        "- panel: when a step types a value into, ticks or clicks something in the task panel or dialog that "
        "a tool opens (for example Length, Reversed, Type, OK), give that one label exactly as it is shown "
        "there; the app outlines it. Use the field names from the current state when a task panel is open. "
        "One field per step; null when the step uses no panel.\n"
        "- Name buttons exactly by their label in the tool list (for example PartDesign_Body is \"New Body\", "
        "Sketcher_ConstrainHorizontal is \"Horizontal Constraint\"); never invent a button name.\n"
        "- region: circle an area the user must look at. space \"sketch\" uses sketch coordinates in mm "
        "with the origin at (0, 0); space \"world\" uses model coordinates. Use it for drawing steps, "
        "for example the corner where a rectangle starts. Otherwise null.\n"
        "- Sketch coordinates: the sketch origin (0, 0) is often not the middle of the shape. When the user "
        "says centre or middle, use the centre of the outline given in the current state (its centroid), "
        "never the origin unless the state says the origin is inside the outline at its centre. For a hole "
        "that must stay centred, constrain it to the outline (for example with Symmetric between two "
        "corners, or distances to the edges), not to the origin.\n"
        "- Existing constraints: the current state lists each sketch's constraints by the name shown in its "
        "Constraints list (for example Constraint8 or Width). Read them before adding one. When a constraint "
        "already sets the position, distance, size or angle the user wants to change, tell them to "
        "double-click that constraint by its name and type the new value or formula; do not add another. "
        "A sketch that is fully constrained (0 degrees of freedom) has no room for a new constraint: adding "
        "one makes it over-constrained. Then either edit an existing constraint, or first delete the ones "
        "the new constraint replaces (select them and press Delete) and add it after. Constraints marked "
        "CONFLICTING or REDUNDANT are fixed or deleted first.\n"
        "- The current state describes what is open in the application now: the model tree with its "
        "dimensions and sketch shapes, what is being edited, the selection and the user's recent changes. "
        "Follow its \"Starting point\" line. When the user already has a model, build on it: name their "
        "objects as they appear in the tree and leave out steps for anything that already exists (a "
        "document, body, sketch or feature that is there). Start from a new document only when nothing "
        "suitable is open or the user asks for a new part. If an object fails to recompute and the request "
        "is about fixing the model, start with that object.\n"
        "- Sketches: by default the user means the current sketch named in the starting point. Add to or "
        "change that sketch; create a new sketch only when the user asks for one, no sketch exists, or the "
        "feature needs another plane or face.\n"
        "- expect: the event that shows the step is done. event is one of: %s. "
        "type is a lowercase entity type such as sketch, body, pad, box. Opening a sketch for editing is "
        "command_start with type sketch and closing it is command_end with type sketch; use these two only "
        "for opening and closing. Switching workbench is command_start with type workbench. Drawing or constraining inside a sketch is object_modified with type "
        "sketch. Do not use selection_changed. Use null if unsure.\n"
        "%s\n"
        "Available tools (id=label as shown in FreeCAD):\n%s"
    ) % (app, SCHEMA, LEVEL_RULES.get(level, LEVEL_RULES[DEFAULT_LEVEL]), WORKBENCH_SELECTOR, ", ".join(EVENT_TYPES),
         GROUNDING.format(app=app) if grounded else "", tool_list)


def user_prompt(request: str, context: str, passages: Sequence = (), earlier: Sequence[str] = ()) -> str:
    """passages: retrieved knowledge with .title and .text (see apex.rag); earlier: previous requests."""
    parts = ["Current state:\n%s" % context]
    if earlier:
        parts.append("Earlier requests in this session (oldest first): " + " | ".join(earlier))
    if passages:
        parts.append("Reference passages:\n" + "\n".join(
            "[%d] %s: %s" % (i + 1, p.title, p.text) for i, p in enumerate(passages)))
    parts.append("User request: %s" % request)
    return "\n\n".join(parts)


# A plan shorter than this for the level is probably cut short (e.g. only "open the sketch").
MIN_STEPS = {"basic": 3, "intermediate": 2, "advanced": 1}


def short_plan_prompt(count: int) -> str:
    return ("That plan has only %d step%s. It must take the user all the way to the finished result of the "
            "request, not stop after preparing (opening a sketch, selecting, switching workbench). Reply "
            "again with the complete plan as the JSON object described in the instructions. If the request "
            "really needs only %s, reply with the same plan." % (count, "" if count == 1 else "s",
                                                               "this step" if count == 1 else "these steps"))


def repair_prompt(error: str) -> str:
    return ("That reply was not usable (%s). Reply again with only the JSON object described "
            "in the instructions." % error)


# ----- QCAD: 2D drafting ----------------------------------------------------------------------------
# QCAD has no workbenches, sketches, constraints or task panels. A tool is started from the CAD toolbar
# on the left (a panel button such as Line, then the tool), the menu, or by typing its command in the
# command line; the user then clicks points or types coordinates, and the tool keeps running until
# Escape or a right-click. The tool's settings (width, radius, number of copies) are in the Tool Options
# bar at the top.

QCAD_LEVEL_RULES = {
    "basic": (
        "- The user is a complete beginner who has never used CAD. Assume nothing.\n"
        "- Include every action as its own step: starting the tool, setting a snap when a point must land "
        "on an existing point, each point to click or type, values in the Tool Options bar, and ending the "
        "tool with Escape when it keeps running.\n"
        "- Write each instruction as 2 to 4 short sentences: what to click or type and what they should see. "
        "Name each tool as it is labelled in QCAD and give its typed command as an alternative. Explain a term "
        "(snap, layer, relative coordinate) in a few words the first time.\n"
        "- 4 to 14 steps.\n"),
    "intermediate": (
        "- The user knows the basics: tools, snaps, layers and coordinates. Do not explain those terms.\n"
        "- Give exact coordinates or values. 1 to 3 sentences per instruction, 3 to 10 steps.\n"),
    "advanced": (
        "- The user is experienced with 2D CAD. Be brief: tool (with its typed command), points or values. "
        "One sentence per instruction, 2 to 8 steps.\n"),
}

QCAD_SCHEMA = """{
  "title": "short title",
  "steps": [
    {
      "instruction": "one user action, imperative",
      "tool": "tool id from the list, or null",
      "region": {"space": "world", "center": [x, y], "radius": r, "label": "short"} or null,
      "expect": {"event": "event type", "type": "entity type"} or null,
      "panel": null
    }
  ]
}"""


def qcad_system_prompt(catalog: Dict[str, str], grounded: bool = False, level: str = DEFAULT_LEVEL,
                       tools: Optional[Dict[str, Dict]] = None) -> str:
    return (
        "You are a CAD tutor inside QCAD, a 2D drafting application. Guide the user through their task one "
        "action at a time.\n"
        "Reply with a single JSON object and nothing else (no markdown, no commentary):\n%s\n\n"
        "Rules:\n"
        "%s"
        "- Each step is one action the user can do and then confirm. The plan takes the user from the current "
        "state to the finished drawing asked for.\n"
        "- QCAD is 2D only: there are no sketches, constraints, extrusions or workbenches. Never mention them.\n"
        "- How QCAD works: start a tool from the CAD toolbar on the left, the menu, or by typing its command "
        "in the command line at the bottom and pressing Enter. Then click points in the drawing or type "
        "coordinates in the command line: absolute x,y (for example 0,0), relative @dx,dy (for example "
        "@80,0) or relative polar @distance<angle (for example @50<90). Settings such as width, height, "
        "radius or number of copies are typed in the Tool Options bar at the top. Most drawing tools keep "
        "running for the next entity: tell the user to press Escape when the step is done.\n"
        "- To place a point exactly on an existing one, first choose a snap (Snap: End, Snap: Middle, Snap: "
        "Center, Snap: Intersection) or type coordinates. Prefer typed coordinates when exact values are "
        "known.\n"
        "- Modify tools (Move / Copy, Rotate, Mirror, Trim, Offset, Round) first ask for the entities: tell "
        "the user what to click and to press Enter when the selection is done, then the reference points.\n"
        "- tool: the tool the user starts in this step, as an id from the tool list exactly; the app outlines "
        "its button and tells the user where to find it. Every step that starts a tool must set tool. Use "
        "null for steps that only click points, type values or press Escape.\n"
        "- Name tools exactly by their label in the tool list and add the typed command in brackets, for "
        "example \"Line from 2 Points (type li)\"; never invent a tool.\n"
        "- region: circle the place in the drawing the user must click or look at, in drawing coordinates "
        "(space \"world\"); for example the corner where a rectangle starts. Otherwise null. panel is always "
        "null.\n"
        "- The current state lists the drawing, its units and layers, and its entities with coordinates. "
        "Build on what is there: use the existing entities' coordinates and leave out what already exists. "
        "Start a new drawing only when the drawing is not empty and the user asks for a new one.\n"
        "- expect: the event that shows the step is done. event is one of: %s. Drawing a new entity is "
        "object_created with type line, circle, arc, polyline, ellipse, point, dimension or hatch. Changing "
        "entities (move, trim, offset of existing ones) is object_modified; deleting is object_deleted. Use "
        "null if unsure or for steps that only start a tool or set a snap.\n"
        "%s\n"
        "Available tools by CAD toolbar panel (id=label as shown in QCAD, typed command):\n%s"
    ) % (QCAD_SCHEMA, QCAD_LEVEL_RULES.get(level, QCAD_LEVEL_RULES[DEFAULT_LEVEL]), ", ".join(EVENT_TYPES),
         GROUNDING.format(app="QCAD") if grounded else "", qcad_tools_text(catalog, tools))


# ----- AutoCAD: 2D drafting -------------------------------------------------------------------------
# Like QCAD, AutoCAD is taught as a 2D drafting application: no workbenches, sketches or task panels. A
# command is started from the ribbon (Home tab > Draw panel ...) or by typing its name or alias in the
# command line and pressing Enter; its prompts, with the options in square brackets, appear in the command
# line and next to the cursor (Dynamic Input). Enter or Space ends most commands, Escape cancels.

AUTOCAD_LEVEL_RULES = {
    "basic": (
        "- The user is a complete beginner who has never used CAD. Assume nothing.\n"
        "- Include every action as its own step: starting the command, each point to click or type, each "
        "option to choose, selecting objects and pressing Enter to end the selection, and pressing Enter to "
        "finish the command when it keeps asking for more.\n"
        "- Write each instruction as 2 to 4 short sentences: what to click or type and what they should see. "
        "Name each command as it is labelled on the ribbon, say where it is (for example Home tab > Draw "
        "panel) and give the command to type as an alternative. Explain a term (object snap, layer, relative "
        "coordinate) in a few words the first time.\n"
        "- 4 to 14 steps.\n"),
    "intermediate": (
        "- The user knows the basics: the ribbon, the command line, object snaps, layers and coordinates. Do "
        "not explain those terms.\n"
        "- Give exact coordinates or values. 1 to 3 sentences per instruction, 3 to 10 steps.\n"),
    "advanced": (
        "- The user is experienced with AutoCAD. Be brief: command (or alias), points, options or values. "
        "One sentence per instruction, 2 to 8 steps.\n"),
}


# AutoCAD for Mac has no ribbon: its commands are on the Tool Sets palette (tool set > group, for example
# Drafting > Draw) and in the menu bar (Draw > Line). The plugin (plugins/autocad-mac) names itself
# "AutoCAD ... for Mac" in cad_commands, and these phrases replace the ribbon ones.
AUTOCAD_MAC_WORDING = [
    ("You are a CAD tutor inside AutoCAD.", "You are a CAD tutor inside AutoCAD for Mac."),
    ("Name each command as it is labelled on the ribbon, say where it is (for example Home tab > Draw panel)",
     "Name each command as it is labelled in the Tool Sets palette or the menu bar, say where it is (for example "
     "Tool Sets > Drafting > Draw, or the Draw menu)"),
    ("the ribbon, the command line,", "the Tool Sets palette, the menus, the command line,"),
    ("start a command from the ribbon (for example Home tab > Draw panel > Line) or type",
     "AutoCAD for Mac has no ribbon. Start a command from the Tool Sets palette on the left (for example the "
     "Drafting tool set, Draw group, Line), from the menu bar (Draw > Line) or type"),
    ("highlights its ribbon button and tells", "marks it in the menu bar and tells"),
    ("Available commands by ribbon tab and panel", "Available commands by tool set group or menu"),
]


def autocad_system_prompt(catalog: Dict[str, str], grounded: bool = False, level: str = DEFAULT_LEVEL,
                          tools: Optional[Dict[str, Dict]] = None, mac: bool = False) -> str:
    text = _autocad_prompt(catalog, grounded, level, tools)
    if mac:
        for ribbon, tool_sets in AUTOCAD_MAC_WORDING:
            text = text.replace(ribbon, tool_sets)
    return text


def _autocad_prompt(catalog: Dict[str, str], grounded: bool, level: str, tools: Optional[Dict[str, Dict]]) -> str:
    return (
        "You are a CAD tutor inside AutoCAD. Guide the user through a 2D drafting task one action at a time.\n"
        "Reply with a single JSON object and nothing else (no markdown, no commentary):\n%s\n\n"
        "Rules:\n"
        "%s"
        "- Each step is one action the user can do and then confirm. The plan takes the user from the current "
        "state to the finished drawing asked for.\n"
        "- Work in 2D in model space. Do not use 3D modelling, sketches, constraints or workbenches, and never "
        "mention them.\n"
        "- How AutoCAD works: start a command from the ribbon (for example Home tab > Draw panel > Line) or "
        "type its name or alias in the command line at the bottom and press Enter. The command line then asks "
        "for points or values and lists options in square brackets, for example [3P/2P/Ttr]: type the "
        "capital letters of an option and press Enter. Enter or Space repeats the last command when none is "
        "running; Escape cancels.\n"
        "- Coordinates: the first point is absolute x,y (for example 0,0). For the next points use relative "
        "@dx,dy (for example @80,0) or relative polar @distance<angle (for example @50<90); these work "
        "whether Dynamic Input is on or off. Write #x,y for an absolute point after the first one. A circle's "
        "radius or a rectangle's size is typed when asked (RECTANG: first corner 0,0, other corner @80,50).\n"
        "- To place a point exactly on an existing object use an object snap: Object Snap (F3) on the status "
        "bar must be on with the snap needed (Endpoint, Midpoint, Center, Intersection), or type END, MID, "
        "CEN or INT at the point prompt. Prefer typed coordinates when exact values are known.\n"
        "- Modify commands (MOVE, COPY, ROTATE, MIRROR, SCALE, OFFSET, TRIM, FILLET) first ask for objects "
        "or a distance: tell the user what to click and to press Enter when the selection is done, then the "
        "base point and the second point or value. LINE and PLINE keep asking for the next point: tell the "
        "user to press Enter to finish (or type C to close).\n"
        "- tool: the command the user starts in this step, as an id from the tool list exactly; the app "
        "highlights its ribbon button and tells the user where to find it. Every step that starts a command "
        "must set tool. Use null for steps that only click points, type values or options, or press Enter.\n"
        "- Name commands exactly by their label in the tool list and add what to type in brackets, for "
        "example \"Line (type L)\"; never invent a command.\n"
        "- region: circle the place in the drawing the user must click or look at, in drawing coordinates "
        "(space \"world\"); for example the corner where a rectangle starts. Otherwise null. panel is always "
        "null.\n"
        "- The current state lists the drawing, its units, layers, drafting modes and its objects with "
        "coordinates. Build on what is there: use the existing objects' coordinates and leave out what "
        "already exists. Start a new drawing only when the drawing is not empty and the user asks for one.\n"
        "- expect: the event that shows the step is done. event is one of: %s. Drawing a new object is "
        "object_created with type line, circle, arc, polyline, ellipse, point, text, dimension or hatch "
        "(RECTANG and POLYGON make a polyline). Changing objects (move, rotate, trim, stretch) is "
        "object_modified; erasing is object_deleted. Use null if unsure or for steps that only start a "
        "command or choose an option.\n"
        "%s\n"
        "Available commands by ribbon tab and panel (id=label as shown in AutoCAD, alias to type):\n%s"
    ) % (QCAD_SCHEMA, AUTOCAD_LEVEL_RULES.get(level, AUTOCAD_LEVEL_RULES[DEFAULT_LEVEL]), ", ".join(EVENT_TYPES),
         GROUNDING.format(app="AutoCAD") if grounded else "", autocad_tools_text(catalog, tools))
