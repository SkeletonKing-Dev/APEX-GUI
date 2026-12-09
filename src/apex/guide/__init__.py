"""Temporary LLM-backed walkthrough guide (mid-evaluation feature).

Off by default; `apex run --guide` enables it. It must stay out of the offline diagnostic demo:
the APEX brain is the authoritative diagnostic path, and this package is kept only as an
optional, separately reviewed helper. Everything LLM specific lives here.
"""
# Imported on first use, not here: importing any submodule (apex.guide.voice, catalog, ...) runs this file,
# and loading the LLM client and service would also load the command catalog, which reads its data files.
# Plain import statements, not importlib, so PyInstaller still sees and bundles llm and service.
__all__ = ["ChatClient", "GuideService", "LLMConfig", "LLMError", "OpenAICompatClient"]


def __getattr__(name):
    if name == "GuideService":
        from .service import GuideService
        return GuideService
    if name in __all__:
        from . import llm
        return getattr(llm, name)
    raise AttributeError("module %r has no attribute %r" % (__name__, name))
