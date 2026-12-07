from typing import Dict, Sequence

from cangi.schema import EVENT_TYPES
from .catalog import APP_NAMES

SCHEMA = """{
  "title": "short title",
  "steps": [
    {
      "instruction": "one user action, imperative, max 2 sentences",
      "tool": "command id from the list, or null",
      "region": {"space": "sketch", "center": [x, y], "radius": r, "label": "short"} or null,
      "expect": {"event": "event type", "type": "entity type"} or null
    }
  ]
}"""


GROUNDING = (
    "- Reference passages from the {app} documentation are given with the request, numbered [1], [2]. "
    "Prefer them over memory: use the button names, menu paths, workbench names and values they give. "
    "If they do not cover something, keep that step short and generic rather than inventing details.\n")


def system_prompt(platform: str, catalog: Dict[str, str], grounded: bool = False) -> str:
    app = APP_NAMES.get(platform, platform or "a CAD application")
    tools = "\n".join("  %s: %s" % (k, v) for k, v in catalog.items()) or "  (none)"
    return (
        "You are a CAD tutor inside %s. Guide the user through their task one action at a time.\n"
        "Reply with a single JSON object and nothing else (no markdown, no commentary):\n%s\n\n"
        "Rules:\n"
        "- The user is a complete beginner who has never used CAD. Write each instruction as 2 to 5 short "
        "sentences: what to click, drag or type and in what order, and what they should see afterwards. "
        "Name each button as it is labelled in FreeCAD. "
        "Explain a CAD term (sketch, constraint, pad, body) in a few words the first time you use it. "
        "Give exact values to type.\n"
        "- 5 to 14 steps. Each step is one action the user can do and then confirm.\n"
        "- Do not say where a toolbar button is on the screen. The app outlines the button and adds its "
        "location itself.\n"
        "- The user may be in any workbench. The app warns them when a tool needs another workbench or an "
        "open sketch, so do not add steps only for that.\n"
        "- tool: the toolbar command the user needs for this step. Use an id from the list exactly, or null.\n"
        "- region: circle an area the user must look at. space \"sketch\" uses sketch coordinates in mm "
        "with the origin at (0, 0); space \"world\" uses model coordinates. Use it for drawing steps, "
        "for example the corner where a rectangle starts. Otherwise null.\n"
        "- expect: the event that shows the step is done. event is one of: %s. "
        "type is a lowercase entity type such as sketch, body, pad, box. Use null if unsure.\n"
        "- Say which workbench is needed when it matters.\n"
        "- The current state describes what is open in the application now: the model tree with its "
        "dimensions, what is being edited, the selection and the user's recent changes. Follow its "
        "\"Starting point\" line. When the user already has a model, build on it: name their objects as "
        "they appear in the tree and leave out steps for anything that already exists (a document, body, "
        "sketch or feature that is there). Start from a new document only when nothing suitable is open or "
        "the user asks for a new part. If an object fails to recompute and the request is about fixing "
        "the model, start with that object.\n"
        "%s\n"
        "Available tools:\n%s"
    ) % (app, SCHEMA, ", ".join(EVENT_TYPES), GROUNDING.format(app=app) if grounded else "", tools)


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


def repair_prompt(error: str) -> str:
    return ("That reply was not usable (%s). Reply again with only the JSON object described "
            "in the instructions." % error)
