"""Bundled exercise declarations (JSON). Each binds a relationship to the holes of a plate sketch."""
import json
from pathlib import Path
from typing import Dict

from ..intent.declared import TaskDeclaration

HERE = Path(__file__).parent


def available() -> Dict[str, Dict]:
    return {p.stem: json.loads(p.read_text()) for p in sorted(HERE.glob("*.json"))}


def load(name_or_path: str) -> TaskDeclaration:
    path = Path(name_or_path)
    if not path.exists():
        path = HERE / (name_or_path + ".json")
    return TaskDeclaration.from_dict(json.loads(path.read_text()))
