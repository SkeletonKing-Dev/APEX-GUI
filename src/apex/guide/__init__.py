"""Temporary LLM-backed walkthrough guide (mid-evaluation feature).

Off by default; `apex run --guide` enables it. It must stay out of the offline diagnostic demo:
the APEX brain is the authoritative diagnostic path, and this package is kept only as an
optional, separately reviewed helper. Everything LLM specific lives here.
"""
from .llm import ChatClient, LLMConfig, LLMError, OpenAICompatClient
from .service import GuideService

__all__ = ["ChatClient", "GuideService", "LLMConfig", "LLMError", "OpenAICompatClient"]
