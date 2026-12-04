import logging
import threading
from typing import Callable, Dict, Optional

from cangi.presenter import OverlayPresenter
from cangi.protocol import IDLE
from cangi.schema import Event
from cangi.walkthrough import WalkthroughController
from . import prompts
from .catalog import CATALOGS
from .context import ContextTracker
from .llm import ChatClient, LLMError, OpenAICompatClient
from .plan import GuidePlan, PlanError, parse_plan, walkthrough_from_answer
from .session import GuideSession
from .voice import VoiceError, decode_audio

log = logging.getLogger("cangi.guide")

Executor = Callable[[Callable[[], None]], None]


def thread_executor(fn: Callable[[], None]) -> None:
    threading.Thread(target=fn, name="cangi-guide", daemon=True).start()


def _status(state: str, text: str = "") -> dict:
    return {"state": state, "text": text}


class GuideService:
    """Handles guide messages from plugins: asks the model for a plan, then steps through it."""

    def __init__(self, client: ChatClient, controller: WalkthroughController,
                 presenter: OverlayPresenter, catalogs: Optional[Dict[str, Dict[str, str]]] = None,
                 executor: Executor = thread_executor,
                 transcribe: Optional[Callable[[bytes], str]] = None):
        self.client = client
        self.controller = controller
        self.presenter = presenter
        self.catalogs = CATALOGS if catalogs is None else catalogs
        self.context = ContextTracker()
        self._executor = executor
        self._transcribe = transcribe
        self._lock = threading.RLock()
        self._session: Optional[GuideSession] = None
        self._token = 0

    def handle_message(self, msg: dict) -> None:
        if msg.get("op") != "guide":
            return
        action = msg.get("action")
        if action == "ask":
            self._ask(str(msg.get("platform", "")), str(msg.get("text", "")).strip())
        elif action == "ask_audio" and msg.get("platform") == "freecad":
            self._ask_audio(msg.get("audio"))
        elif action in ("next", "back", "stop"):
            self._navigate(action)

    def on_event(self, event: Event) -> None:
        self.context.update(event)
        with self._lock:
            if self._session and self._session.matches(event):
                self._advance_locked()

    def _ask(self, platform: str, text: str) -> None:
        if not text:
            return
        token = self._begin_ask("thinking", "Thinking...")
        self._executor(lambda: self._run_ask(token, platform, text))

    def _begin_ask(self, state: str, message: str) -> int:
        with self._lock:
            self._token += 1
            self._end_locked()
            self.presenter.refresh(_status(state, message))
            return self._token

    def _ask_audio(self, encoded: object) -> None:
        if self._transcribe is None:
            self.presenter.refresh(_status("error", "Voice is off. Start apex run with --guide --voice."))
            return
        try:
            pcm = decode_audio(encoded)
        except VoiceError as exc:
            self.presenter.refresh(_status("error", str(exc)))
            return
        token = self._begin_ask("transcribing", "Transcribing locally...")
        self._executor(lambda: self._run_audio(token, pcm))

    def _run_audio(self, token: int, pcm: bytes) -> None:
        with self._lock:
            if token != self._token:
                return
        try:
            text = self._transcribe(pcm).strip()
        except Exception:
            log.exception("local speech transcription failed")
            self._finish_ask(token, None, "Whisper could not transcribe. Check the voice installation and model files.")
            return
        if not text:
            self._finish_ask(token, None, "No speech detected. Hold the button until you finish speaking.")
            return
        with self._lock:
            if token != self._token:
                return
            self.presenter.refresh(_status("thinking", "Heard: " + text + "\nThinking..."))
        self._run_ask(token, "freecad", text)

    def _run_ask(self, token: int, platform: str, text: str) -> None:
        try:
            plan = self._request_plan(platform, text)
        except (LLMError, PlanError) as exc:
            log.warning("guide request failed: %s", exc)
            self._finish_ask(token, None, str(exc))
            return
        except Exception:
            log.exception("guide request crashed")
            self._finish_ask(token, None, "unexpected error")
            return
        self._finish_ask(token, plan, "", platform)

    def _request_plan(self, platform: str, text: str) -> GuidePlan:
        catalog = self.catalogs.get(platform, {})
        require_steps = prompts.wants_walkthrough(text)
        context = self.context.summary(platform)
        if (require_steps and isinstance(self.client, OpenAICompatClient)
                and self.client.config.compact_walkthroughs):
            reply = self.client.complete(prompts.walkthrough_prompt(platform, text, context, catalog))
            return walkthrough_from_answer(GuidePlan("Guide", (), reply[:1200]), catalog, numbered_only=True)

        messages = [
            {"role": "system", "content": prompts.system_prompt(platform, catalog)},
            {"role": "user", "content": prompts.user_prompt(text, context, require_steps)},
        ]
        reply = self.client.complete(messages)
        answer_only = None
        try:
            plan = parse_plan(reply, catalog)
            if plan.steps or not require_steps:
                return plan
            answer_only = plan
            raise PlanError("a how-to request needs actionable objects in the steps array")
        except PlanError as exc:
            if require_steps:
                messages = prompts.walkthrough_prompt(platform, text, context)
            else:
                messages += [{"role": "assistant", "content": reply},
                             {"role": "user", "content": prompts.repair_prompt(str(exc))}]
        try:
            repaired = self.client.complete(messages)
            try:
                plan = parse_plan(repaired, catalog)
            except PlanError:
                if not require_steps:
                    raise
                title = answer_only.title if answer_only else "Guide"
                return walkthrough_from_answer(
                    GuidePlan(title, (), repaired[:1200]), catalog, numbered_only=True)
        except (LLMError, PlanError):
            if answer_only is None:
                raise
            plan = answer_only
        if require_steps and not plan.steps:
            return walkthrough_from_answer(answer_only or plan, catalog)
        return plan

    def _finish_ask(self, token: int, plan: Optional[GuidePlan], error: str, platform: str = "") -> None:
        with self._lock:
            if token != self._token:
                return
            if plan is None:
                self.presenter.refresh(_status("error", error))
                return
            if not plan.steps:
                self.presenter.refresh(_status("answer", plan.answer))
                return
            self._session = GuideSession(plan, platform)
            self._show_locked()

    def _navigate(self, action: str) -> None:
        with self._lock:
            if action == "stop":
                self._token += 1
                self._end_locked()
                self.presenter.refresh(IDLE)
            elif self._session is None:
                return
            elif action == "next":
                self._advance_locked()
            elif self._session.back():
                self._show_locked()

    def _advance_locked(self) -> None:
        session = self._session
        if session.advance():
            self._show_locked()
            return
        title = session.plan.title
        self._end_locked()
        self.presenter.refresh(_status("done", "Finished: " + title))

    def _show_locked(self) -> None:
        self.controller.show_guide(self._session.overlay_steps())
        answer = self._session.plan.answer
        self.presenter.refresh(_status("answer", answer) if answer else IDLE)

    def _end_locked(self) -> None:
        self._session = None
        self.controller.clear_guide()
