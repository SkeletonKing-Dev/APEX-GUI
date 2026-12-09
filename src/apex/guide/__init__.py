"""Temporary LLM-backed walkthrough guide (mid-evaluation feature).

Off by default; `apex run --guide` enables it. It must stay out of the offline diagnostic demo:
the APEX brain is the authoritative diagnostic path, and this package is kept only as an
optional, separately reviewed helper. Everything LLM specific lives here.
"""
import importlib

# Imported on first use, not here: importing any submodule (apex.guide.voice, catalog, ...) runs this file,
# and loading the LLM client and service would also load the command catalog, which reads its data files.
_EXPORTS = {"ChatClient": "llm", "LLMConfig": "llm", "LLMError": "llm", "OpenAICompatClient": "llm",
            "GuideService": "service"}

__all__ = sorted(_EXPORTS)


def __getattr__(name):
    if name in _EXPORTS:
        return getattr(importlib.import_module("." + _EXPORTS[name], __name__), name)
    raise AttributeError("module %r has no attribute %r" % (__name__, name))
