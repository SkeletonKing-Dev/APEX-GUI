"""The first-demo fixtures from the plan, with their expected outcomes.

Rectangle with its left edge at x = 0, width 80 mm, hole centred at x = 40 mm, vertical position
constrained, trial width 100 mm. The first two fixtures are the identifiability pair: identical CAD
observations, different declared intent.
"""
from dataclasses import dataclass
from typing import Dict, List, Optional

from .contracts import Scope, SketchSnapshot
from .intent.declared import TaskDeclaration
from .records import CENTERED, FIXED_LEFT, FREE
from .sketches import rect_with_hole


@dataclass(frozen=True)
class DemoFixture:
    id: str
    title: str
    story: str
    hole_mode: str
    relation: Optional[str]
    distance_mm: Optional[float] = None
    phase: str = "committed"
    expected_outcome: Optional[str] = None     # probe outcome, None when no probe should run
    expected_auto: str = "silent"               # decision on an ordinary commit
    expected_on_request: str = "show_on_request"
    pair: Optional[str] = None

    def snapshot(self, revision: int = 1, scope: Optional[Scope] = None) -> SketchSnapshot:
        return rect_with_hole(hole_mode=self.hole_mode, phase=self.phase, revision=revision,
                              scope=scope or Scope("sim", "Fixture", self.id))

    def declaration(self) -> Optional[TaskDeclaration]:
        if self.relation is None:
            return None
        return TaskDeclaration(self.relation, distance_mm=self.distance_mm, trial_width_mm=100.0,
                               exercise=self.id, title=self.title)

    def to_dict(self) -> Dict:
        return {"id": self.id, "title": self.title, "story": self.story, "hole_mode": self.hole_mode,
                "relation": self.relation, "distance_mm": self.distance_mm, "phase": self.phase,
                "expected_outcome": self.expected_outcome, "expected_auto": self.expected_auto,
                "expected_on_request": self.expected_on_request, "pair": self.pair}


DEMO_FIXTURES: List[DemoFixture] = [
    DemoFixture("genuine_defect", "Genuine defect",
                "Task: keep the hole centred. The centre is dimensioned 40 mm from the left edge.",
                "fixed_left", CENTERED, expected_outcome="violated", expected_auto="warn",
                expected_on_request="warn", pair="identifiability"),
    DemoFixture("valid_alternative", "Valid alternative",
                "Task: keep the hole 40 mm from the left edge. Same geometry and constraints as the defect.",
                "fixed_left", FIXED_LEFT, 40.0, expected_outcome="preserved", pair="identifiability"),
    DemoFixture("robust_alternative", "Robust alternative (expression)",
                "Task: keep the hole centred. Its dimension is the expression Width / 2.",
                "expression_half", CENTERED, expected_outcome="preserved"),
    DemoFixture("robust_symmetric", "Robust alternative (symmetry)",
                "Task: keep the hole centred. It is symmetric between opposite corners.",
                "symmetric", CENTERED, expected_outcome="preserved"),
    DemoFixture("unintended_freedom", "Unintended freedom",
                "Task: keep the hole centred. Its horizontal position is unconstrained.",
                "free", CENTERED, expected_outcome="possible_violation", expected_auto="warn",
                expected_on_request="warn"),
    DemoFixture("intentionally_free", "Intentionally flexible",
                "Task: the hole may sit anywhere along the width.",
                "free", FREE),
    DemoFixture("unknown_intent", "No stated intent",
                "No positional intent is given. The brain must not guess from the picture.",
                "fixed_left", None, expected_on_request="clarify"),
    DemoFixture("in_progress", "Still drawing",
                "Task: keep the hole centred, but the sketch is mid-edit.",
                "fixed_left", CENTERED, phase="editing"),
]

BY_ID = {f.id: f for f in DEMO_FIXTURES}
