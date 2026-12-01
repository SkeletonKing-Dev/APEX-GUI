"""Synthetic learner sessions for developing the learned intent model.

THIS IS NOT EVALUATION EVIDENCE ABOUT REAL LEARNERS. The plan requires labelled FreeCAD sessions
from a consented pilot; until they exist, simulated sessions exercise the same pipeline (snapshots
-> reducer -> features -> model) so the code, splits and metrics are ready for real data.

Each simulated participant has a skill level. A session builds the plate sketch step by step for a
declared intent (the label), may resize the width, and may react to the resize. Two constructions are
built to be observationally identical: a centred hole dimensioned 40 mm from the left edge (the
defect) and a hole intended to stay 40 mm from the left edge. Only history can separate them, and
only sometimes, so a calibrated model must abstain there.
"""
import random
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from ..contracts import Scope, SketchSnapshot
from ..records import CENTERED, FIXED_LEFT, FREE
from ..sketches import rect_with_hole
from ..state import StateStore
from .features import extract

CLASSES = (CENTERED, FIXED_LEFT, FREE)

# Design families: (width, height, radius). The last one is held out as unfamiliar.
FAMILIES = {"plate_80": (80.0, 50.0, 5.0), "plate_60": (60.0, 40.0, 4.0), "plate_100": (100.0, 60.0, 6.0),
            "bracket_90": (90.0, 30.0, 4.0), "plate_120": (120.0, 70.0, 8.0)}
UNFAMILIAR = "plate_120"


@dataclass
class Checkpoint:
    revision: int
    features: Dict[str, float]
    label: str
    ambiguous: bool


@dataclass
class Session:
    id: str
    participant: str
    family: str
    label: str
    distance_mm: Optional[float]
    checkpoints: List[Checkpoint] = field(default_factory=list)
    snapshots: List[SketchSnapshot] = field(default_factory=list)


class _Builder:
    """Emits successive snapshots of one simulated sketch through a real StateStore."""

    def __init__(self, scope: Scope, family: str):
        self.scope = scope
        self.W, self.H, self.r = FAMILIES[family]
        self.rev = 0
        self.store = StateStore()
        self.state = {"hole": False, "mode": "free", "x": self.W / 2, "value": None}
        self.out: List[SketchSnapshot] = []

    def emit(self, cause: str = "commit", **changes) -> SketchSnapshot:
        self.state.update(changes)
        self.rev += 1
        s = self.state
        snap = rect_with_hole(width=self.W, height=self.H, hole_x=s["x"], hole_y=self.H / 2, radius=self.r,
                              hole_mode=s["mode"], hole_value=s["value"], scope=self.scope, revision=self.rev,
                              cause=cause, with_solver=False, with_hole=s["hole"])
        assert self.store.accept(snap).accepted
        self.out.append(snap)
        return snap


def _round5(v: float) -> float:
    return 5.0 * round(v / 5.0)


def simulate(rng: random.Random, sid: str, participant: str, skill: float, family: str, label: str) -> Session:
    W = FAMILIES[family][0]
    b = _Builder(Scope("synth", participant, sid), family)
    session = Session(sid, participant, family, label, None)
    b.emit()                                                   # rectangle, dimensioned
    if label == CENTERED:
        x0 = W / 2 + rng.gauss(0, 0.02 * W)
    elif label == FIXED_LEFT:
        d = W / 2 if rng.random() < 0.35 else _round5(rng.uniform(0.2 * W, 0.8 * W))
        session.distance_mm = d
        x0 = d + rng.gauss(0, 0.02 * W)
    else:
        x0 = rng.uniform(0.2 * W, 0.8 * W)
    b.emit(hole=True, mode="free", x=x0)                       # hole drawn, x not yet fixed

    if label == CENTERED:
        if rng.random() < 0.15 + 0.6 * skill:
            b.emit(mode=rng.choice(["expression_half", "expression_half", "symmetric"]), x=W / 2, value=None)
        else:
            b.emit(mode="fixed_left", x=W / 2, value=W / 2)   # looks centred, enforces an offset
    elif label == FIXED_LEFT:
        mode = "fixed_origin" if rng.random() < 0.15 else "fixed_left"
        b.emit(mode=mode, x=session.distance_mm, value=session.distance_mm)
    else:
        if rng.random() < 0.5:
            b.emit(x=rng.uniform(0.2 * W, 0.8 * W))           # dragged around
        if rng.random() < 0.25:
            v = _round5(b.state["x"])
            b.emit(mode="fixed_left", x=v, value=v)
            b.emit(mode="free", value=None)                    # constraint removed again

    if rng.random() < 0.6:                                     # a width change episode
        old = W
        new = W + rng.choice([-20.0, -10.0, 10.0, 20.0])
        b.W = new
        mode = b.state["mode"]
        x = b.state["x"]
        if mode in ("expression_half", "symmetric"):
            x = new / 2
        b.emit(x=x)
        if label == CENTERED and mode == "fixed_left" and rng.random() < 0.3 + 0.5 * skill:
            b.emit(x=new / 2, value=new / 2)                   # re-centred by hand
        elif label == FREE and rng.random() < 0.4:
            b.emit(x=rng.uniform(0.2 * new, 0.8 * new))
        if rng.random() < 0.3:                                 # changes their mind, undoes
            b.W = old
            x = old / 2 if b.state["mode"] in ("expression_half", "symmetric") else b.state["x"]
            b.emit(cause="undo", x=x)

    for snap in b.out:
        if not b.state["hole"] or not any(g.key == "g4" for g in snap.geometry):
            continue
        history = [a for a in b.store.history(snap.scope) if a.revision <= snap.revision]
        f = extract(snap, "g4", history)
        if f is None:
            continue
        ambiguous = f["con_x_value_is_half"] == 1.0 and f["con_x_from_left"] == 1.0 and f["hist_recentered"] == 0.0
        session.checkpoints.append(Checkpoint(snap.revision, f, label, ambiguous))
    session.snapshots = b.out
    return session


def generate(n_participants: int = 60, sessions_per_participant: int = 10, seed: int = 7) -> List[Session]:
    rng = random.Random(seed)
    sessions = []
    families = list(FAMILIES)
    for p in range(n_participants):
        participant = "P%03d" % p
        skill = rng.random()
        for k in range(sessions_per_participant):
            label = rng.choice(CLASSES)
            family = rng.choice(families)
            sessions.append(simulate(rng, "S%03d_%02d" % (p, k), participant, skill, family, label))
    return sessions
