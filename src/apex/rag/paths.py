"""Where generated RAG data lives: outside the repository, in the user's data and cache folders."""
import os
from pathlib import Path


def data_dir() -> Path:
    base = os.environ.get("APEX_DATA") or os.path.join(
        os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "apex")
    return Path(base)


def wiki_dir() -> Path:
    """Imported FreeCAD wiki pages (apex rag import-wiki)."""
    return data_dir() / "rag" / "wiki"


def cache_dir() -> Path:
    base = os.environ.get("APEX_CACHE") or os.path.join(
        os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "apex")
    return Path(base)
