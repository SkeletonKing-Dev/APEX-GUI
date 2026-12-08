"""The cloud model for the desktop app, configured like `apex run --guide`: from a .env file.

The desktop never stores the API token. It reads CANGI_LLM_API_KEY, CANGI_LLM_BASE_URL and
CANGI_LLM_MODEL from the chosen .env (or the default locations, see apex.envfile); variables set in
the environment win. The file is read on each use without changing this process's environment, so
editing it and saving Settings picks up the change.
"""
import os
from pathlib import Path
from typing import Mapping, Optional, Tuple

from . import envfile
from .guide.llm import LLMConfig, LLMError

KEYS = ("CANGI_LLM_API_KEY", "CANGI_LLM_BASE_URL", "CANGI_LLM_MODEL")


def find_env(chosen: str = "") -> Optional[Path]:
    """The .env to read: the chosen file, else the first default location that exists."""
    if chosen:
        path = Path(chosen).expanduser()
        if not path.is_file():
            raise LLMError("settings file not found: %s" % path)
        return path
    return next((p for p in envfile.default_candidates() if p.is_file()), None)


def cloud_config(chosen: str = "", environ: Optional[Mapping[str, str]] = None) -> Tuple[LLMConfig, Optional[Path]]:
    """(config, the .env used or None). Raises LLMError naming what is missing and where it looked."""
    environ = os.environ if environ is None else environ
    path = find_env(chosen)
    values = envfile.parse(path.read_text(encoding="utf-8")) if path else {}
    values.update({k: environ[k] for k in KEYS if environ.get(k)})
    missing = [k for k in KEYS if not values.get(k)]
    if missing:
        where = str(path) if path else "the environment or a .env in " + ", ".join(
            str(p.parent) for p in envfile.default_candidates())
        raise LLMError("set %s in %s" % (", ".join(missing), where))
    base_url = values["CANGI_LLM_BASE_URL"].rstrip("/")
    if not base_url.startswith("https://"):
        raise LLMError("CANGI_LLM_BASE_URL must be an https:// address")
    return LLMConfig(api_key=values["CANGI_LLM_API_KEY"], base_url=base_url,
                     model=values["CANGI_LLM_MODEL"]), path


def describe(config: LLMConfig, path: Optional[Path]) -> str:
    """One line for Settings: model, host and source, never the token."""
    from urllib.parse import urlsplit
    host = urlsplit(config.base_url).hostname or config.base_url
    return "%s at %s, from %s" % (config.model, host, path or "the environment")
