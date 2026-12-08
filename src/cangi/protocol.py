"""Wire format shared with the CAD plugins. Newline-delimited JSON.

plugin -> core, event:  {"platform", "ts", "kind", "id", "type", "props", "cmd"}
plugin -> core, guide:  {"platform", "op": "guide", "action": "ask" | "next" | "back" | "stop", "text": str}
plugin -> core, voice:  {"platform", "op": "guide", "action": "ask_audio", "audio": base64 PCM}
                        push-to-talk: up to 20 s of mono signed 16-bit little-endian PCM at 16 kHz,
                        sent only to a core on this machine and transcribed there
plugin -> core, log:    {"platform", "op": "log", "level": "DEBUG" | "INFO" | "WARN" | "ERROR",
                         "source": "<platform>/<module>", "message": str}
core -> plugin:         {"op": "overlay", "seq": int, "steps": [step, ...], "status": status}
core -> plugin, on connect: {"op": "log_config", "levels": {"freecad": "INFO", "autocad": ..., "qcad": ...}}

An overlay frame always carries the full set of active steps. An empty list clears the overlay.
status is {"state": "idle" | "transcribing" | "thinking" | "error" | "done", "text": str}.
Step kinds and payloads:
  highlight  {"tool": <platform command id>, "subtle": bool}
  arrow      {"world": [x, y, z], "text": str}
  region     {"space": "sketch" | "world", "center": [x, y] or [x, y, z], "radius": float, "text": str}
  panel      {"lines": [str, ...]}
  chat       the guide's chat state (apex.guide.chat.ChatLog.state): the conversation shown in the docks
  intent     {"scope", "declared", "holes": [...], "headline", "inferred_warnings"}  intent in use (APEX brain)
Plugins ignore step kinds they do not support.
"""
import json
from typing import Iterable, Optional

from .walkthrough import Step


def encode(obj: dict) -> bytes:
    return (json.dumps(obj, separators=(",", ":")) + "\n").encode("utf-8")


IDLE = {"state": "idle", "text": ""}


def log_config_frame() -> dict:
    """The level each plugin should log at, from the core's log settings (see cangi.logs)."""
    from . import logs
    settings = logs.settings()
    return {"op": "log_config", "levels": {p: settings.plugin_level(p) for p in logs.PLUGINS}}


def overlay_frame(seq: int, steps: Iterable[Step], status: Optional[dict] = None) -> dict:
    return {"op": "overlay", "seq": seq, "steps": [s.to_wire() for s in steps],
            "status": status or IDLE}
