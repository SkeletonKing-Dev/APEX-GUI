"""The guide conversation as one JSON state, shared by every UI (FreeCAD dock, dashboard).

Pure data; no threads or I/O. The service owns one ChatLog and publishes its state() after every
change, so all UIs render the same prompts, plans, current step and status.
"""
from typing import Dict, List, Optional

from .plan import GuidePlan
from .session import GuideSession

MAX_TURNS = 30


def plan_dict(plan: GuidePlan) -> Dict:
    return {"title": plan.title,
            "steps": [{"instruction": s.instruction, "tool": s.tool,
                       "region": s.region.label if s.region else None,
                       "expect": s.expect.event_type if s.expect else None} for s in plan.steps]}


class ChatLog:
    def __init__(self):
        self.turns: List[Dict] = []
        self._next_id = 0

    def _add(self, turn: Dict) -> Dict:
        self._next_id += 1
        turn["id"] = self._next_id
        self.turns.append(turn)
        del self.turns[:-MAX_TURNS]
        return turn

    def user(self, text: str, platform: str, origin: str) -> Dict:
        return self._add({"role": "user", "text": text, "platform": platform, "origin": origin})

    def plan(self, plan: GuidePlan, sources: Optional[List[Dict]] = None) -> Dict:
        return self._add(dict({"role": "assistant", "kind": "plan", "sources": list(sources or [])},
                              **plan_dict(plan)))

    def error(self, text: str) -> Dict:
        return self._add({"role": "assistant", "kind": "error", "text": text})

    def note(self, text: str) -> Dict:
        return self._add({"role": "assistant", "kind": "note", "text": text})

    def clear(self) -> None:
        self.turns = []

    def restore(self, turns) -> None:
        self.turns = [dict(turn) for turn in turns[-MAX_TURNS:]]
        self._next_id = max((turn["id"] for turn in self.turns), default=0)

    def recent_requests(self, n: int = 3) -> List[str]:
        """The learner's last few prompts, oldest first (context for a follow-up request)."""
        return [t["text"] for t in self.turns if t["role"] == "user"][-n:]

    def state(self, session: Optional[GuideSession], session_turn: Optional[int], status: Dict,
              enabled: bool = True, backend: str = "", level: str = "basic") -> Dict:
        active = None
        if session is not None:
            active = {"turn": session_turn, "index": session.index, "total": len(session.plan.steps),
                      "title": session.plan.title, "platform": session.platform}
            if session.lesson_id is not None:
                active.update(lesson=session.lesson_id, furthest=session.furthest)
        return {"enabled": enabled, "backend": backend, "level": level, "status": dict(status),
                "turns": [dict(t) for t in self.turns], "active": active}
