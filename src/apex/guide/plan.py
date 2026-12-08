import json
import math
import re
from dataclasses import dataclass
from typing import Any, Collection, Optional, Tuple

from cangi.schema import EVENT_TYPES
from .catalog import WORKBENCH_SELECTOR

MAX_STEPS = 12
MAX_TEXT = 400
MAX_PANEL = 60
MAX_RADIUS = 1e6
SPACES = ("sketch", "world")
COMMAND_ID = re.compile(r"\b[A-Za-z][A-Za-z0-9]*_[A-Za-z0-9_]+\b")

PLAN_SCHEMA = {
    "type": "object",
    "required": ["title", "steps"],
    "additionalProperties": False,
    "properties": {
        "title": {"type": "string", "minLength": 1, "maxLength": MAX_TEXT},
        "steps": {
            "type": "array", "minItems": 1, "maxItems": MAX_STEPS,
            "items": {
                "type": "object", "required": ["instruction"], "additionalProperties": False,
                "properties": {
                    "instruction": {"type": "string", "minLength": 1, "maxLength": MAX_TEXT},
                    "tool": {"type": ["string", "null"]},
                    "panel": {"type": ["string", "null"], "maxLength": MAX_PANEL},
                    "region": {"anyOf": [{"type": "null"}, {
                        "type": "object", "required": ["space", "center", "radius"], "additionalProperties": False,
                        "properties": {
                            "space": {"enum": list(SPACES)},
                            "center": {"type": "array", "minItems": 2, "maxItems": 3, "items": {"type": "number"}},
                            "radius": {"type": "number"},
                            "label": {"type": "string"},
                        },
                    }]},
                    "expect": {"anyOf": [{"type": "null"}, {
                        "type": "object", "required": ["event"], "additionalProperties": False,
                        "properties": {"event": {"enum": sorted(EVENT_TYPES)}, "type": {"type": "string"}},
                    }]},
                },
            },
        },
    },
}


class PlanError(ValueError):
    pass


@dataclass(frozen=True)
class Region:
    space: str
    center: Tuple[float, float, float]
    radius: float
    label: str = ""


@dataclass(frozen=True)
class Expect:
    event_type: str
    entity_type: str = ""


@dataclass(frozen=True)
class GuideStep:
    instruction: str
    tool: Optional[str] = None
    region: Optional[Region] = None
    expect: Optional[Expect] = None
    panel: Optional[str] = None     # label of a field or button in the task panel (e.g. "Length", "OK")


@dataclass(frozen=True)
class GuidePlan:
    title: str
    steps: Tuple[GuideStep, ...]


def extract_json(text: str) -> Any:
    """Parse the first JSON value in a model reply, tolerating code fences and surrounding prose."""
    text = (text or "").strip()
    candidates = [text]
    fenced = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
    if fenced:
        candidates.append(fenced.group(1).strip())
    start, end = text.find("{"), text.rfind("}")
    if 0 <= start < end:
        candidates.append(text[start:end + 1])
    for c in candidates:
        try:
            return json.loads(c)
        except ValueError:
            continue
    raise PlanError("reply contains no valid JSON")


def _number(v: Any) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise ValueError("not a finite number")
    return float(v)


def _text(v: Any) -> str:
    return v.strip()[:MAX_TEXT] if isinstance(v, str) else ""


def _region(raw: Any) -> Optional[Region]:
    try:
        space = raw["space"]
        center = [_number(c) for c in raw["center"]]
        radius = _number(raw["radius"])
        if space not in SPACES or len(center) not in (2, 3) or not 0 < radius <= MAX_RADIUS:
            return None
        center += [0.0] * (3 - len(center))
        return Region(space, tuple(center), radius, _text(raw.get("label")))
    except (KeyError, TypeError, ValueError):
        return None


# Selecting is not proof that a step is done (clicking a sketch in the tree would finish "open the
# sketch" at once), so a selection_changed expectation is dropped and the user presses Next instead.
WEAK_EVENTS = ("selection_changed",)


def _expect(raw: Any) -> Optional[Expect]:
    if not isinstance(raw, dict) or raw.get("event") not in EVENT_TYPES or raw.get("event") in WEAK_EVENTS:
        return None
    return Expect(raw["event"], _text(raw.get("type")).lower())


def _switches_workbench(instruction: str) -> bool:
    text = instruction.lower()
    return "workbench" in text and any(w in text for w in ("switch", "choose", "select", "change", "open the"))


def parse_plan(text: str, tools: Collection[str]) -> GuidePlan:
    """Validate a model reply. Unusable optional parts are dropped; a plan needs at least one step."""
    data = extract_json(text)
    if not isinstance(data, dict) or not isinstance(data.get("steps"), list):
        raise PlanError('JSON must be an object with a "steps" list')
    steps = []
    for raw in data["steps"][:MAX_STEPS]:
        if not isinstance(raw, dict):
            continue
        instruction = _text(raw.get("instruction"))
        if not instruction:
            continue
        tool = raw.get("tool")
        tool = tool if isinstance(tool, str) and tool in tools else None
        expect = _expect(raw.get("expect"))
        named_tools = {match for match in COMMAND_ID.findall(instruction) if match in tools}
        if len(named_tools) == 1:
            named_tool = named_tools.pop()
            if named_tool != tool:
                # A step explicitly naming one command must highlight that command. An event
                # inferred for the other command could advance this step before it is done.
                tool = named_tool
                expect = None
        if tool is None and WORKBENCH_SELECTOR in tools and _switches_workbench(instruction):
            tool = WORKBENCH_SELECTOR   # the model often leaves this out; the drop-down is still the button
        steps.append(GuideStep(
            instruction=instruction,
            tool=tool,
            region=_region(raw.get("region")),
            expect=expect,
            panel=_text(raw.get("panel"))[:MAX_PANEL] or None))
    if not steps:
        raise PlanError("plan has no usable steps")
    return GuidePlan(_text(data.get("title")) or "Guide", tuple(steps))
