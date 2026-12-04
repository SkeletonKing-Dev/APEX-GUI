import json
import math
import re
from dataclasses import dataclass
from typing import Any, Collection, Optional, Tuple

from cangi.schema import EVENT_TYPES

MAX_STEPS = 12
MAX_TEXT = 400
MAX_RADIUS = 1e6
SPACES = ("sketch", "world")
TOOL_LABELS = {
    "Std_New": r"new (?:document|file)",
    "Sketcher_NewSketch": r"(?:create|new|start)(?: a)?(?: new)? sketch",
    "Sketcher_CreateCircle": r"circle(?: from center)?",
    "Sketcher_CreateRectangle": r"rectangle",
    "Sketcher_CreateLine": r"line",
    "PartDesign_Pad": r"pad|extrude(?: the| a)? sketch",
    "PartDesign_Pocket": r"pocket",
    "Part_Box": r"box primitive|create (?:a )?(?:cube|box)",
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


@dataclass(frozen=True)
class GuidePlan:
    title: str
    steps: Tuple[GuideStep, ...]
    answer: str = ""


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


def _expect(raw: Any) -> Optional[Expect]:
    if not isinstance(raw, dict) or raw.get("event") not in EVENT_TYPES:
        return None
    return Expect(raw["event"], _text(raw.get("type")).lower())


def _instruction_tool(instruction: str, tools: Collection[str]) -> Optional[str]:
    exact = set(re.findall(r"\b\w+\b", instruction)).intersection(tools)
    if exact:
        return next(iter(exact)) if len(exact) == 1 else None
    text = instruction.lower()
    if not re.match(r"(?:first[ ,]+)?(?:click|select|choose|use|draw|create|open|extrude)\b", text):
        return None
    # Inspect the immediate action, since later clauses can name a different tool.
    action = re.split(r"[,;.!?]|\bthen\b|\bto\b", text, maxsplit=1)[0]
    matches = [tool for tool, label in TOOL_LABELS.items()
               if tool in tools and re.search(r"\b(?:" + label + r")\b", action)]
    return matches[0] if len(matches) == 1 else None


def parse_plan(text: str, tools: Collection[str]) -> GuidePlan:
    """Validate a reply that supplies an answer, a walkthrough, or both."""
    data = extract_json(text)
    if not isinstance(data, dict) or not isinstance(data.get("steps"), list):
        raise PlanError('JSON must be an object with a "steps" list')
    steps = []
    for raw in data["steps"][:MAX_STEPS]:
        if not isinstance(raw, dict):
            continue
        instruction = _text(raw.get("instruction"))
        if not instruction or instruction.lower().rstrip(".") == "one action the user performs":
            continue
        tool = raw.get("tool")
        steps.append(GuideStep(
            instruction=instruction,
            tool=tool if isinstance(tool, str) and tool in tools else _instruction_tool(instruction, tools),
            region=_region(raw.get("region")),
            expect=_expect(raw.get("expect"))))
    answer = data.get("answer")
    answer = answer.strip()[:1200] if isinstance(answer, str) else ""
    if not steps and not answer:
        raise PlanError("plan has no usable steps")
    return GuidePlan(_text(data.get("title")) or "Guide", tuple(steps), answer)


def walkthrough_from_answer(plan: GuidePlan, tools: Collection[str], *,
                            numbered_only: bool = False) -> GuidePlan:
    """Use a procedural prose answer as manual steps when structured steps are unavailable."""
    instructions = re.findall(r"(?m)^\s*\d+[.)]\s+(.+)$", plan.answer)
    if not instructions and not numbered_only:
        instructions = re.split(r"(?<=[.!?])\s+|\n+", plan.answer)
    steps = []
    for instruction in instructions:
        instruction = _text(re.sub(r"^\s*(?:[-*]\s+|\d+[.)]\s+)", "", instruction))
        if instruction and not instruction.endswith(":"):
            tool = _instruction_tool(instruction, tools)
            steps.append(GuideStep(instruction, tool))
    if not steps:
        raise PlanError("the guide did not provide an actionable instruction")
    return GuidePlan(plan.title, tuple(steps[:MAX_STEPS]))
