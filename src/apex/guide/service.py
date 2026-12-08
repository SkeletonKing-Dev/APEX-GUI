"""Guide service: asks the model for a plan, steps through it, and keeps every UI in sync.

Messages (from a CAD plugin over the hub, or from the dashboard):
  {"op": "guide", "action": "ask", "text": str, "platform": str}
  {"op": "guide", "action": "ask_audio", "audio": base64 PCM, "platform": str}
                                                             push-to-talk: transcribed here, then asked
  {"op": "guide", "action": "next" | "back" | "stop" | "clear"}
  {"op": "guide", "action": "goto", "index": int}           jump to a step of the active plan
  {"op": "guide", "action": "level", "level": "basic" | "intermediate" | "advanced"}
                                                             how much the plans spell out

After every change the service publishes one chat state (see chat.ChatLog.state): to the CAD
plugins as a "chat" overlay step next to the usual panel/highlight/region steps, and to listeners
such as the dashboard. Both sides therefore show the same prompts, steps and current position.
"""
import logging
import threading
from typing import Callable, Dict, List, Optional, Set

from cangi.presenter import OverlayPresenter
from cangi.protocol import IDLE
from cangi.schema import Event
from cangi.walkthrough import Step, WalkthroughController
from . import prompts, toolsearch
from . import catalog as tool_catalog
from .catalog import CATALOGS
from .chat import ChatLog
from .context import ContextTracker
from .llm import ChatClient, LLMError
from .plan import GuidePlan, PlanError, parse_plan
from .session import FOREVER, GuideSession
from .voice import VoiceError, decode_audio

log = logging.getLogger("apex.guide")

CHAT_ID = "guide:chat"
DEFAULT_PLATFORM = "freecad"

Executor = Callable[[Callable[[], None]], None]
Listener = Callable[[Dict], None]


def thread_executor(fn: Callable[[], None]) -> None:
    threading.Thread(target=fn, name="apex-guide", daemon=True).start()


def _status(state: str, text: str = "") -> dict:
    return {"state": state, "text": text}


class GuideService:
    def __init__(self, client: ChatClient, controller: WalkthroughController,
                 presenter: OverlayPresenter, catalogs: Optional[Dict[str, Dict[str, str]]] = None,
                 executor: Executor = thread_executor, knowledge=None, backend: str = "",
                 extra_context: Optional[Callable[[], str]] = None, level: str = prompts.DEFAULT_LEVEL,
                 transcribe: Optional[Callable[[bytes], str]] = None):
        """knowledge: optional retriever with search(query, platform) -> list of passages (RAG).
        extra_context: optional text about the learner's current work (e.g. the brain's view of the
        active sketch), added to the prompt so the guide agrees with the diagnostic.
        transcribe: optional local speech-to-text (pcm -> text) for push-to-talk questions."""
        self.client = client
        self.controller = controller
        self.presenter = presenter
        self.catalogs = dict(CATALOGS if catalogs is None else catalogs)
        self.base_catalogs = dict(self.catalogs)   # before any live list from a plugin
        self.toolbars = dict(tool_catalog.TOOLBARS)
        self._command_summary: Dict[str, str] = {}
        self.mac: Set[str] = set()   # platforms whose plugin runs on macOS (AutoCAD for Mac: no ribbon)
        self.tools = {k: dict(v) for k, v in tool_catalog.TOOLS.items()}   # full info per platform, for retrieval
        self._tool_index: Dict[str, toolsearch.ToolIndex] = {}
        self.tools_k = toolsearch.DEFAULT_TOOLS
        self.last_tools: Dict[str, Dict] = {}   # what the last question's prompt listed (for the dashboard)
        self.knowledge = knowledge
        self.backend = backend
        self.extra_context = extra_context
        self.level = level if level in prompts.LEVELS else prompts.DEFAULT_LEVEL
        self.context = ContextTracker()
        self.chat = ChatLog()
        self._executor = executor
        self._transcribe = transcribe
        self._lock = threading.RLock()
        self._session: Optional[GuideSession] = None
        self._session_turn: Optional[int] = None
        self._finished_lessons: set[str] = set()
        self._status = IDLE
        self._token = 0
        self._listeners: List[Listener] = []

    # ----- observers ---------------------------------------------------------------------------

    def set_transcriber(self, transcribe):
        with self._lock:
            self._transcribe = transcribe

    def restore_conversation(self, turns):
        """Restore messages while invalidating in-flight answers and live CAD cues."""
        with self._lock:
            previous = list(self.chat.turns)
            self._token += 1
            self._end_locked()
            self.chat.restore(turns)
            self._status = IDLE
            self._publish_locked()
            return previous

    def start_lesson(self, plan: GuidePlan, platform: str, lesson_id: str) -> None:
        """Publish an authored practice plan to the CAD dock without asking an LLM."""
        with self._lock:
            self._token += 1
            self.chat.note(f"Started: {plan.title}")
            turn = self.chat.plan(plan)
            self._session = GuideSession(plan, platform, lesson_id=lesson_id)
            self._session_turn = turn["id"]
            self._status = IDLE
            self._publish_locked()

    def take_finished_lessons(self):
        with self._lock:
            finished = self._finished_lessons
            self._finished_lessons = set()
            return finished

    def subscribe(self, listener: Listener) -> None:
        self._listeners.append(listener)

    def state(self) -> Dict:
        with self._lock:
            return self._state_locked()

    def _state_locked(self) -> Dict:
        return self.chat.state(self._session, self._session_turn, self._status, True, self.backend, self.level)

    # ----- input -------------------------------------------------------------------------------

    def handle_message(self, msg: dict) -> None:
        if msg.get("op") != "guide":
            return
        action = msg.get("action")
        if action == "ask":
            platform = str(msg.get("platform") or DEFAULT_PLATFORM)
            self._ask(platform, str(msg.get("text", "")).strip(), str(msg.get("origin") or platform))
        elif action == "ask_audio":
            platform = str(msg.get("platform") or DEFAULT_PLATFORM)
            self._ask_audio(platform, msg.get("audio"), str(msg.get("origin") or platform))
        elif action in ("next", "back", "stop", "clear"):
            self._navigate(action)
        elif action == "level":
            self._set_level(str(msg.get("level", "")))
        elif action == "goto":
            try:
                self._goto(int(msg.get("index")))
            except (TypeError, ValueError):
                return

    def set_commands(self, platform: str, message: dict) -> None:
        """A plugin's live command list ({"op": "cad_commands"}): merged into the base list, so the model
        names buttons as this user's application does and can highlight their toolbar buttons too."""
        base = self.base_catalogs.get(platform, {})
        merged = tool_catalog.merge_live(base, tool_catalog.TOOLBARS.get(platform, {}),
                                         tool_catalog.KEEP.get(platform, set()),
                                         tool_catalog.qualify_live(platform, message))
        mac = "for mac" in str(message.get("version") or "").lower()
        if mac:
            # AutoCAD for Mac has no ribbon: its places (Drafting > Draw, Draw menu) replace the base list's
            # ribbon places, and a command it does not list has no place.
            places = {str(k): str(v[1]) for k, v in (message.get("toolbar") or {}).items()
                      if isinstance(v, (list, tuple)) and len(v) > 1 and v[1]}
            merged.toolbars = {k: places.get(k, "") for k in merged.labels}
        tools = dict(tool_catalog.TOOLS.get(platform, {}))
        for k, label in merged.labels.items():
            info = dict(tools.get(k) or {"tip": "", "workbenches": []})
            info.update(label=label, toolbar=merged.toolbars.get(k, info.get("toolbar", "")))
            tools[k] = info
        with self._lock:
            if mac:
                self.mac.add(platform)
            else:
                self.mac.discard(platform)
            self.catalogs[platform] = merged.labels
            self.toolbars[platform] = merged.toolbars
            self.tools[platform] = tools
            self._tool_index.pop(platform, None)   # rebuilt on the next question
        summary = merged.summary()
        level = logging.DEBUG if self._command_summary.get(platform) == summary else logging.INFO
        self._command_summary[platform] = summary
        log.log(level, "%s %s command list: %s", platform, message.get("version") or "", summary)
        if merged.dropped:
            log.debug("not in this %s: %s", platform, ", ".join(merged.dropped))

    def on_event(self, event: Event) -> None:
        self.context.update(event)
        with self._lock:
            if self._session and self._session.completes(event):
                log.debug("step %d done by %s %s", self._session.index + 1, event.event_type, event.entity_type)
                self._advance_locked()
                self._publish_locked()

    # ----- asking ------------------------------------------------------------------------------

    def _ask(self, platform: str, text: str, origin: str) -> None:
        if not text:
            return
        with self._lock:
            self._token += 1
            token = self._token
            self._end_locked()
            follow_up = self.chat.recent_requests()
            self.chat.user(text, platform, origin)
            self._status = _status("thinking", "Thinking...")
            self._publish_locked()
        self._executor(lambda: self._run_ask(token, platform, text, follow_up))

    def _ask_audio(self, platform: str, encoded: object, origin: str) -> None:
        """Push-to-talk: transcribe locally, then ask with the transcript like a typed question."""
        transcribe = self._transcribe
        if transcribe is None:
            self._set_status(_status("error", "Voice is off. Start apex run with --guide --voice."))
            return
        try:
            pcm = decode_audio(encoded)
        except VoiceError as exc:
            self._set_status(_status("error", str(exc)))
            return
        with self._lock:
            self._token += 1
            token = self._token
            self._end_locked()
            self._status = _status("transcribing", "Transcribing your question...")
            self._publish_locked()
        self._executor(lambda: self._run_audio(token, platform, pcm, origin, transcribe))

    def _run_audio(self, token: int, platform: str, pcm: bytes, origin: str, transcribe) -> None:
        try:
            text = (transcribe(pcm) or "").strip()
        except Exception:
            log.exception("local speech transcription failed")
            text, error = "", "Could not transcribe the recording. Check the voice install and model files."
        else:
            error = "" if text else "No speech detected. Hold the shortcut until you finish speaking."
        with self._lock:
            if token != self._token:   # asked, stopped or cleared meanwhile
                return
            if error:
                self._status = _status("error", error)
                self._publish_locked()
                return
        log.info("heard: %s", text)
        self._ask(platform, text, origin)

    def _set_status(self, status: dict) -> None:
        with self._lock:
            self._status = status
            self._publish_locked()

    def _run_ask(self, token: int, platform: str, text: str, earlier: List[str]) -> None:
        try:
            plan, sources = self._request_plan(platform, text, earlier)
        except (LLMError, PlanError) as exc:
            log.warning("guide request failed: %s", exc)
            self._finish_ask(token, None, [], platform, str(exc))
            return
        except Exception:
            log.exception("guide request crashed")
            self._finish_ask(token, None, [], platform, "unexpected error")
            return
        self._finish_ask(token, plan, sources, platform, "")

    def _request_plan(self, platform: str, text: str, earlier: List[str]):
        catalog = self.catalogs.get(platform, {})
        passages = []
        if self.knowledge is not None:
            try:
                passages = self.knowledge.search(text, platform)
            except Exception:
                log.exception("knowledge search failed; continuing without it")
        context = self.context.summary(platform)
        if self.extra_context is not None:
            try:
                extra = self.extra_context()
            except Exception:
                log.exception("extra context failed")
                extra = ""
            if extra:
                context += "\n" + extra
        shown = self._prompt_tools(platform, catalog, text, passages)
        messages = [
            {"role": "system", "content": prompts.system_prompt(
                platform, shown, grounded=bool(passages), level=self.level, toolbars=self.toolbars.get(platform),
                tools=self.tools.get(platform), workbenches=tool_catalog.WORKBENCHES.get(platform),
                mac=platform in self.mac)},
            {"role": "user", "content": prompts.user_prompt(text, context, passages, earlier)},
        ]
        log.debug("asking the model (%s level, %d passages, context %d chars): %s", self.level, len(passages),
                  len(context), text)
        reply = self.client.complete(messages)
        log.debug("model reply: %s", reply)
        try:
            plan = parse_plan(reply, catalog)
        except PlanError as exc:
            log.info("model reply unusable (%s); asking again", exc)
            messages += [{"role": "assistant", "content": reply},
                         {"role": "user", "content": prompts.repair_prompt(str(exc))}]
            reply = self.client.complete(messages)
            log.debug("model reply: %s", reply)
            plan = parse_plan(reply, catalog)
        minimum = prompts.MIN_STEPS.get(self.level, 1)
        if len(plan.steps) < minimum:
            log.info("plan has %d step(s), fewer than %d expected for the %s level; asking for the complete plan",
                     len(plan.steps), minimum, self.level)
            messages += [{"role": "assistant", "content": reply},
                         {"role": "user", "content": prompts.short_plan_prompt(len(plan.steps))}]
            try:
                reply = self.client.complete(messages)
                log.debug("model reply: %s", reply)
                longer = parse_plan(reply, catalog)
                if len(longer.steps) > len(plan.steps):
                    plan = longer
                else:
                    log.info("the model kept the %d-step plan", len(plan.steps))
            except Exception as exc:   # a usable plan is never lost to the retry
                log.warning("asking for the complete plan failed (%s); keeping the short plan", exc)
        self._log_plan(plan)
        return plan, [p.citation() for p in passages]

    def _prompt_tools(self, platform: str, catalog: Dict[str, str], text: str, passages) -> Dict[str, str]:
        """Core tools plus the ones retrieved for this question (see toolsearch); all tools when the
        platform has no tool info. The plan is still validated against the full catalog."""
        tools = self.tools.get(platform)
        core = tool_catalog.CORE.get(platform)
        if not tools or core is None:
            return catalog
        index = self._tool_index.get(platform)
        if index is None:
            index = self._tool_index[platform] = toolsearch.ToolIndex(tools, tool_catalog.WORKBENCHES.get(platform, {}))
        state = self.context.state(platform) or {}
        picks = index.select(text, passages, workbench=state.get("workbench") or "", k=self.tools_k, exclude=core)
        shown = toolsearch.prompt_tools(catalog, core, picks)
        self.last_tools[platform] = {"core": len([k for k in shown if k in core]),
                                     "retrieved": [{"tool": p.tool, "label": catalog.get(p.tool, ""), "reason": p.reason}
                                                   for p in picks if p.tool in catalog]}
        log.debug("tools in the prompt: %d core + %d retrieved: %s", self.last_tools[platform]["core"],
                  len(self.last_tools[platform]["retrieved"]), toolsearch.describe(picks))
        return shown

    def _log_plan(self, plan: GuidePlan) -> None:
        log.info('plan "%s": %d step%s (%s level)', plan.title, len(plan.steps),
                 "" if len(plan.steps) == 1 else "s", self.level)
        for i, step in enumerate(plan.steps, 1):
            log.debug("  %d. %s [tool %s, expect %s%s]", i, step.instruction, step.tool or "-",
                      "%s %s" % (step.expect.event_type, step.expect.entity_type) if step.expect else "Next button",
                      ", region" if step.region else "")

    def _finish_ask(self, token: int, plan: Optional[GuidePlan], sources: list, platform: str,
                    error: str) -> None:
        with self._lock:
            if token != self._token:
                return
            if plan is None:
                self.chat.error(error)
                self._status = _status("error", error)
            else:
                turn = self.chat.plan(plan, sources)
                self._session = GuideSession(plan, platform)
                self._session_turn = turn["id"]
                self._status = IDLE
            self._publish_locked()

    # ----- navigation --------------------------------------------------------------------------

    def _navigate(self, action: str) -> None:
        with self._lock:
            if action in ("stop", "clear"):
                self._token += 1
                self._end_locked()
                if action == "clear":
                    self.chat.clear()
                self._status = IDLE
            elif self._session is None:
                return
            elif action == "next":
                self._advance_locked()
            elif not self._session.back():
                return
            self._publish_locked()

    def _set_level(self, level: str) -> None:
        """Applies to the next question; the current plan is kept."""
        if level not in prompts.LEVELS:
            return
        with self._lock:
            if level == self.level:
                return
            self.level = level
            self._publish_locked()

    def _goto(self, index: int) -> None:
        with self._lock:
            if self._session is None or not self._session.goto(index):
                return
            self._publish_locked()

    def _advance_locked(self) -> None:
        session = self._session
        if session.advance():
            return
        title = session.plan.title
        if session.lesson_id is not None:
            self._finished_lessons.add(session.lesson_id)
        self._end_locked()
        self.chat.note("Finished: " + title)
        self._status = _status("done", "Finished: " + title)

    def _end_locked(self) -> None:
        self._session = None
        self._session_turn = None

    # ----- output ------------------------------------------------------------------------------

    def _publish_locked(self) -> None:
        """Send the whole guide state: overlay steps to the plugins, chat state to listeners."""
        state = self._state_locked()
        steps = self._session.overlay_steps() if self._session else []
        if self.chat.turns or self._session or self.level != prompts.DEFAULT_LEVEL:
            steps.append(Step(CHAT_ID, "chat", 0, FOREVER, state))
        self.controller.show_guide(steps)
        self.presenter.refresh(self._status)
        for fn in list(self._listeners):
            try:
                fn({"type": "chat", **state})
            except Exception:
                log.exception("chat listener failed")
