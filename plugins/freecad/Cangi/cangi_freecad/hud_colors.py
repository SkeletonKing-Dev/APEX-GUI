"""Shared preference keys and validation for the desktop and FreeCAD HUD."""
import re

DEFAULT_TOOL = "#ffc800"
DEFAULT_GEOMETRY = "#2f7fe0"


def valid_color(value):
    return bool(re.fullmatch(r"#[0-9a-fA-F]{6}", value))


def rgb(color):
    return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))


def read_colors(settings):
    tool = settings.value("hud/toolColor", DEFAULT_TOOL, type=str)
    geometry = settings.value("hud/geometryColor", DEFAULT_GEOMETRY, type=str)
    return (tool if valid_color(tool) else DEFAULT_TOOL,
            geometry if valid_color(geometry) else DEFAULT_GEOMETRY)
