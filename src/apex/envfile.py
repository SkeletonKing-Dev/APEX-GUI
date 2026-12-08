"""Read KEY=VALUE settings from a .env file into the environment (standard library only).

Looked for in the current folder, then in the project folder, then in the user's APEX-GUI config
folder (CONFIG_DIR, for installed and packaged copies). Variables already set in the environment win,
so `CANGI_LLM_MODEL=... apex run --guide` still overrides the file.
"""
import os
import sys
from pathlib import Path
from typing import Dict, Iterable, List, Optional

PROJECT = Path(__file__).resolve().parents[2]


def config_dir() -> Path:
    """The user's APEX-GUI config folder: $XDG_CONFIG_HOME/apex-gui (default ~/.config/apex-gui) on
    Linux, ~/Library/Application Support/APEX-GUI on macOS, %APPDATA%\\APEX-GUI on Windows."""
    home = Path.home()
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA") or home / "AppData" / "Roaming") / "APEX-GUI"
    if sys.platform == "darwin":
        return home / "Library" / "Application Support" / "APEX-GUI"
    return Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config") / "apex-gui"


def default_candidates() -> List[Path]:
    """Where a .env is looked for, in order."""
    return [Path.cwd() / ".env", PROJECT / ".env", config_dir() / ".env"]


def parse(text: str) -> Dict[str, str]:
    out = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if key.startswith("export "):
            key = key[len("export "):].strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        elif " #" in value:
            value = value.split(" #", 1)[0].rstrip()
        if key:
            out[key] = value
    return out


def load(candidates: Optional[Iterable[Path]] = None) -> Optional[Path]:
    """Load the first .env found; returns its path, or None when there is none."""
    for path in candidates if candidates is not None else default_candidates():
        if path.is_file():
            for key, value in parse(path.read_text(encoding="utf-8")).items():
                os.environ.setdefault(key, value)
            return path
    return None
