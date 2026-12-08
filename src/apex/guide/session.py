from typing import List, Optional

from cangi.schema import Event
from cangi.walkthrough import Step
from .plan import GuidePlan, GuideStep

FOREVER = float("inf")
PANEL_ID = "guide:panel"
TOOL_ID = "guide:tool"
REGION_ID = "guide:region"
FIELD_ID = "guide:field"
# One user action finishes at most one step. Drawing a rectangle sends a burst of events (4 lines and
# their automatic constraints, a few ms apart); without this, each event of the burst could finish the
# next step too and the guide would race to the end. After a step finishes by itself, events are part
# of the same action while they keep coming less than SETTLE_NS apart (at most SETTLE_MAX_NS in all).
SETTLE_NS = 400_000_000
SETTLE_MAX_NS = 2_000_000_000


class GuideSession:
    """Position in a plan. Pure state; no threads or I/O."""

    def __init__(self, plan: GuidePlan, platform: str, lesson_id: Optional[str] = None):
        self.plan = plan
        self.platform = platform
        self.index = 0
        self.furthest = 0
        self.lesson_id = lesson_id
        self._settle_until: Optional[int] = None
        self._settle_cap = 0

    @property
    def current(self) -> GuideStep:
        return self.plan.steps[self.index]

    def advance(self) -> bool:
        """Move to the next step. Returns False when the plan is finished."""
        if self.index + 1 >= len(self.plan.steps):
            return False
        self.index += 1
        self.furthest = max(self.index, self.furthest)
        return True

    def back(self) -> bool:
        if self.index == 0:
            return False
        self.index -= 1
        return True

    def goto(self, index: int) -> bool:
        if not 0 <= index < len(self.plan.steps) or index == self.index:
            return False
        if self.lesson_id is not None and index > self.furthest:
            return False
        self.index = index
        return True

    def completes(self, event: Event) -> bool:
        """True if the event finishes the current step and is not the rest of the action that finished
        the previous one (see SETTLE_NS)."""
        if event.platform != self.platform:
            return False
        t = event.timestamp_ns
        if self._settle_until is not None and t < self._settle_until:
            self._settle_until = min(t + SETTLE_NS, self._settle_cap)
            return False
        if not self.matches(event):
            return False
        self._settle_until, self._settle_cap = t + SETTLE_NS, t + SETTLE_MAX_NS
        return True

    def matches(self, event: Event) -> bool:
        """True if the event shows the current step is done."""
        e = self.current.expect
        if e is None or event.platform != self.platform or event.event_type != e.event_type:
            return False
        return not e.entity_type or event.entity_type == e.entity_type

    def overlay_steps(self) -> List[Step]:
        step = self.current
        header = "Step %d/%d" % (self.index + 1, len(self.plan.steps))
        out = [Step(PANEL_ID, "panel", 3, FOREVER, {"lines": [header, step.instruction]})]
        if step.tool:
            out.append(Step(TOOL_ID, "highlight", 5, FOREVER, {"tool": step.tool, "subtle": False}))
        if step.panel:
            out.append(Step(FIELD_ID, "field", 6, FOREVER, {"label": step.panel}))
        if step.region:
            r = step.region
            out.append(Step(REGION_ID, "region", 8, FOREVER, {
                "space": r.space, "center": list(r.center), "radius": r.radius, "text": r.label}))
        return out
