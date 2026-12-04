import re
from typing import Dict, Optional

from cangi.schema import EVENT_TYPES
from .catalog import APP_NAMES

SCHEMA = """{
  "title": "short title",
  "answer": "concise answer to the user's question",
  "steps": [
    {
      "instruction": "one action the user performs",
      "tool": null,
      "region": null,
      "expect": null
    }
  ]
}"""


def system_prompt(platform: str, catalog: Dict[str, str]) -> str:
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
        "- Answer CAD questions in answer. For a conceptual question, give an explanation and set steps to [].\n"
        "- For a how-to question, briefly answer and give 1 to 12 steps in the intended order. Each step is "
        "one action the user performs manually. You cannot execute CAD actions, run macros or change a model.\n"
        "- Do not say where a toolbar button is on the screen. The app outlines the button and adds its "
        "location itself.\n"
        "- The user may be in any workbench. The app warns them when a tool needs another workbench or an "
        "open sketch, so do not add steps only for that.\n"
        "- tool: the toolbar command the user needs for this step. Use an id from the list exactly, or null.\n"
        "- region: circle an area the user must look at. space \"sketch\" uses sketch coordinates in mm "
        "with the origin at (0, 0); space \"world\" uses model coordinates. Use it for drawing steps, "
        "for example the corner where a rectangle starts. The object has space, center, radius and label "
        "fields. Center is an array of 2 or 3 numbers. Otherwise use null.\n"
        "- expect: the event that shows the step is done. The object has event and type fields. "
        "Event is one of: %s. Type is a lowercase entity type such as sketch, body, pad, box. "
        "Use null if unsure.\n"
        "- Say which workbench is needed when it matters.\n\n"
        "Available tools:\n%s"
    ) % (app, SCHEMA, ", ".join(EVENT_TYPES), tools)


def wants_walkthrough(request: str) -> bool:
    return bool(re.search(
        r"\bhow (?:do|can|should|would) (?:i|we)\b|^how to\b|\b(?:show me how|walk me through|guide me through)\b"
        r"|^(?:(?:please|(?:can|could|would) you|help me|i (?:want|need) to)\s+)?"
        r"(?:create|draw|design|model|build|fix|constrain|set up|add|make|extrude|pad|pocket)\b",
        request, re.IGNORECASE))


def user_prompt(request: str, context: str, require_steps: bool = False) -> str:
    text = "Current state: %s\n\nUser request: %s" % (context, request)
    if require_steps:
        text += (
            "\n\nThis is a how-to request. Put a short summary in answer and put each action "
            "in its own object in the steps array. The steps array must not be empty. "
            "Write the specific action the user should take in each instruction. Use null for "
            "tool, region, or expect if unsure."
        )
    return text


def repair_prompt(error: str) -> str:
    return ("That reply was not usable (%s). Reply again with only the JSON object described "
            "in the instructions." % error)


def walkthrough_prompt(platform: str, request: str, context: str,
                       catalog: Optional[Dict[str, str]] = None) -> list:
    app = APP_NAMES.get(platform, platform or "CAD")
    words = set(re.findall(r"\b\w{4,}\b", request.lower()))
    words -= {"want", "need", "help", "show", "create", "draw", "model", "make",
              "build", "design", "what", "does", "with", "should", "please"}
    if "cube" in words:
        words.add("box")
    tools = [f"{tool} ({label})" for tool, label in (catalog or {}).items()
             if words.intersection(re.findall(r"\b\w+\b", label.lower()))]
    hint = (" If relevant, include these exact button IDs on the corresponding lines: "
            + ", ".join(tools[:6]) + ".") if tools else ""
    return [
        {"role": "system", "content": (
            f"You are a {app} tutor. Give actionable, concise instructions for {app}. "
            "Return only a numbered list of 2 to 5 short steps, one concrete action per line. "
            "Use the names of the buttons the user should click." + hint
        )},
        {"role": "user", "content": user_prompt(request, context)},
    ]
