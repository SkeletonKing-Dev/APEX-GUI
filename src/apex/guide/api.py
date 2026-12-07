"""JSON facade over the guide for user interfaces (the dashboard today).

Same idea as apex.brain.api: a UI depends on this module only, so it can move without touching the
guide. When the guide is switched off, DisabledGuide answers with the reason instead.
"""
from typing import Callable, Dict

OFF_TEXT = "The guide is off. Start apex run with --guide (needs a model service, see README)."


class GuideAPI:
    def __init__(self, service):
        self.service = service

    def state(self) -> Dict:
        return self.service.state()

    def send(self, message: Dict) -> bool:
        """Forward a guide action. Dashboard asks are for the CAD app the learner is using."""
        msg = dict(message, op="guide")
        msg.setdefault("origin", "dashboard")
        self.service.handle_message(msg)
        return True

    def subscribe(self, listener: Callable[[Dict], None]) -> None:
        self.service.subscribe(listener)

    def context(self, platform: str = "freecad") -> Dict:
        """What the guide would tell the model about the learner's CAD session right now."""
        ctx = self.service.context
        return {"enabled": True, "platform": platform, "has_state": ctx.state(platform) is not None,
                "text": ctx.summary(platform), "history": ctx.history(platform),
                "tools": self.service.last_tools.get(platform)}


class DisabledGuide:
    def __init__(self, reason: str = OFF_TEXT):
        self.reason = reason

    def state(self) -> Dict:
        return {"enabled": False, "reason": self.reason, "turns": [], "active": None, "level": "basic",
                "status": {"state": "idle", "text": ""}, "backend": ""}

    def send(self, message: Dict) -> bool:
        return False

    def context(self, platform: str = "freecad") -> Dict:
        return {"enabled": False, "platform": platform, "has_state": False, "text": "", "history": [],
                "reason": self.reason}

    def subscribe(self, listener: Callable[[Dict], None]) -> None:
        pass
