import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import List, Optional, Protocol

from .plan import PLAN_SCHEMA

DEFAULT_BASE_URL = "https://api.groq.com/openai/v1"
DEFAULT_MODEL = "openai/gpt-oss-20b"
LOCAL_BASE_URL = "http://127.0.0.1:11434/v1"
LOCAL_MODEL = "qwen3.5:4b"
USER_AGENT = "apex-gui/0.3"


class LLMError(Exception):
    def __init__(self, message: str, status: Optional[int] = None):
        super().__init__(message)
        self.status = status


@dataclass
class LLMConfig:
    api_key: str
    base_url: str = DEFAULT_BASE_URL
    model: str = DEFAULT_MODEL
    timeout_s: float = 60.0
    max_tokens: int = 4096
    temperature: float = 0.2
    reasoning_effort: Optional[str] = "low"
    structured_plan: bool = False

    @classmethod
    def from_env(cls) -> "LLMConfig":
        key = os.environ.get("CANGI_LLM_API_KEY") or os.environ.get("GROQ_API_KEY")
        if not key:
            raise LLMError("no API key: set CANGI_LLM_API_KEY (or GROQ_API_KEY)")
        return cls(
            api_key=key,
            base_url=os.environ.get("CANGI_LLM_BASE_URL", DEFAULT_BASE_URL),
            model=os.environ.get("CANGI_LLM_MODEL", DEFAULT_MODEL))

    @classmethod
    def local(cls) -> "LLMConfig":
        """A model served by Ollama on this machine. Thinking is switched off: small reasoning
        models otherwise spend the whole token budget thinking and return an empty reply."""
        return cls(api_key="ollama",
                   base_url=os.environ.get("APEX_LOCAL_LLM_URL", LOCAL_BASE_URL),
                   model=os.environ.get("APEX_LOCAL_LLM_MODEL", LOCAL_MODEL),
                   timeout_s=300.0, reasoning_effort="none", structured_plan=True)

    @property
    def is_local(self) -> bool:
        return self.base_url.startswith(("http://127.0.0.1", "http://localhost"))


class ChatClient(Protocol):
    def complete(self, messages: List[dict]) -> str: ...


class OpenAICompatClient:
    """Chat completions over any OpenAI-compatible endpoint, using only the standard library."""

    def __init__(self, config: LLMConfig):
        self.config = config

    def complete(self, messages: List[dict]) -> str:
        body = {"model": self.config.model, "messages": messages,
                "temperature": self.config.temperature, "max_tokens": self.config.max_tokens}
        if self.config.structured_plan:
            body["response_format"] = {
                "type": "json_schema", "json_schema": {"name": "apex_guide", "schema": PLAN_SCHEMA},
            }
        if self.config.reasoning_effort:
            body["reasoning_effort"] = self.config.reasoning_effort
        data = self._complete_with_fallback(body)
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            raise LLMError("unexpected response from the model service") from None
        if not content or not content.strip():
            raise LLMError("the model returned an empty reply")
        return content

    def _complete_with_fallback(self, body: dict) -> dict:
        # Older compatible servers may reject either optional request field.
        for option in ("reasoning_effort", "response_format"):
            if option in body:
                try:
                    return self._post(body)
                except LLMError as exc:
                    if exc.status != 400:
                        raise
                    body.pop(option)
        return self._post(body)

    def _post(self, body: dict) -> dict:
        req = urllib.request.Request(
            self.config.base_url.rstrip("/") + "/chat/completions",
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json", "User-Agent": USER_AGENT,
                     "Authorization": "Bearer " + self.config.api_key})
        try:
            with urllib.request.urlopen(req, timeout=self.config.timeout_s) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raise LLMError(_http_message(exc), exc.code) from exc
        except (urllib.error.URLError, OSError) as exc:
            raise LLMError("cannot reach the model service: %s" % getattr(exc, "reason", exc)) from exc
        except ValueError:
            raise LLMError("the model service returned invalid JSON") from None


def _http_message(exc: urllib.error.HTTPError) -> str:
    if exc.code in (401, 403):
        return "authentication failed, check the API key"
    if exc.code == 429:
        return "rate limited by the model service, try again shortly"
    try:
        snippet = exc.read().decode("utf-8", "replace")[:200]
    except OSError:
        snippet = ""
    return "model service error %d: %s" % (exc.code, snippet)
