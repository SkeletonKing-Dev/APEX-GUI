"""Advanced options exposed in the desktop settings."""
from dataclasses import dataclass
from urllib.parse import urlsplit

import re

from PySide6 import QtGui, QtWidgets

from cangi import logs

from ..brain import explain
from ..brain.policy import PolicyConfig
from ..brain.service import ServiceConfig
from ..guide.llm import LOCAL_BASE_URL
from ..guide.toolsearch import DEFAULT_TOOLS
from .widgets import label

# Highlight colours, saved as hud/toolColor and hud/geometryColor. The FreeCAD dock reads the same keys
# (cangi_freecad/hud_colors.py) with the same defaults.
DEFAULT_TOOL = "#ffc800"
DEFAULT_GEOMETRY = "#2f7fe0"


def valid_color(value):
    return bool(re.fullmatch(r"#[0-9a-fA-F]{6}", value))


@dataclass(frozen=True)
class DesktopOptions:
    endpoint: str
    temperature: float
    max_tokens: int
    timeout: int
    tools: int
    references: int
    backend: str
    feedback: str
    cooldown: int
    expiry: int
    log_level: str
    tool_color: str
    geometry_color: str

    def diagnostics(self):
        return ServiceConfig(backend=self.backend, feedback_level=self.feedback,
                             policy=PolicyConfig(cooldown_s=self.cooldown, finding_expiry_s=self.expiry or None))


def loopback_endpoint(value):
    try:
        url = urlsplit(value)
        port = url.port
    except ValueError:
        url = None
    if (url is None or url.scheme not in ("http", "https") or url.hostname not in ("127.0.0.1", "localhost", "::1")
            or port == 0 or url.username is not None or url.password is not None or url.query or url.fragment
            or url.path.rstrip("/") != "/v1"):
        raise ValueError("Model endpoint must be a loopback URL ending in /v1, such as " + LOCAL_BASE_URL + ".")
    return value.rstrip("/")


class OptionsEditor:
    def __init__(self, preferences, model, diagnostics, hud):
        self.preferences = preferences
        self.endpoint = self.line(model, "Model endpoint", "model/endpoint", LOCAL_BASE_URL)
        try:
            loopback_endpoint(self.endpoint.text().strip())
        except ValueError:
            self.endpoint.setText(LOCAL_BASE_URL)
        self.temperature = QtWidgets.QDoubleSpinBox()
        self.temperature.setRange(0, 2)
        self.temperature.setSingleStep(.1)
        self.temperature.setValue(preferences.value("model/temperature", .2, type=float))
        model.addRow("Temperature", self.temperature)
        self.max_tokens = self.number(model, "Maximum response tokens", "model/maxTokens", 4096, 128, 32768)
        self.timeout = self.number(model, "Model request timeout (s)", "model/timeout", 300, 5, 900)
        self.tools = self.number(model, "Additional CAD tools per question", "rag/tools", DEFAULT_TOOLS, 0, 100)
        self.references = self.number(model, "Reference passages per question", "rag/references", 4, 1, 12)

        diagnostics.addRow(label("Diagnostic settings take effect after reopening APEX-GUI.", "WorkspaceMuted"))
        self.backend = self.choice(diagnostics, "Probe backend", "diagnostics/backend", ("analytic", "freecad"), "analytic")
        self.feedback = self.choice(diagnostics, "Hint detail", "diagnostics/feedback", explain.LEVELS, explain.DEFAULT_LEVEL)
        self.cooldown = self.number(diagnostics, "Repeat-hint cooldown (s)", "diagnostics/cooldown", 20, 0, 600)
        self.expiry = self.number(diagnostics, "Hide finding after (s)", "diagnostics/expiry", 0, 0, 3600)
        self.expiry.setSpecialValueText("Keep visible")
        self.log_level = self.choice(diagnostics, "Log level", "logging/level", ("WARNING", "INFO", "DEBUG", "ERROR"), "WARNING")

        hud.addRow(label("Use six-digit HEX colors. Changes apply to the updated FreeCAD adapter.", "WorkspaceMuted"))
        self.tool_color = self.color(hud, "Tool and field highlight", "hud/toolColor", DEFAULT_TOOL)
        self.geometry_color = self.color(hud, "Geometry marker", "hud/geometryColor", DEFAULT_GEOMETRY)

    def line(self, form, name, key, default):
        widget = QtWidgets.QLineEdit(self.preferences.value(key, default, type=str))
        widget.setAccessibleName(name)
        form.addRow(name, widget)
        return widget

    def color(self, form, name, key, default):
        saved = self.preferences.value(key, default, type=str)
        widget = QtWidgets.QLineEdit(saved if valid_color(saved) else default)
        widget.setAccessibleName(name)
        choose = QtWidgets.QPushButton("Choose…")
        choose.setAccessibleName("Choose " + name.lower() + " color")

        def pick():
            color = QtWidgets.QColorDialog.getColor(QtGui.QColor(widget.text()), widget, name)
            if color.isValid():
                widget.setText(color.name())

        choose.clicked.connect(pick)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(widget, 1)
        row.addWidget(choose)
        form.addRow(name, row)
        return widget

    def number(self, form, name, key, default, minimum, maximum):
        widget = QtWidgets.QSpinBox()
        widget.setRange(minimum, maximum)
        widget.setValue(self.preferences.value(key, default, type=int))
        form.addRow(name, widget)
        return widget

    def choice(self, form, name, key, values, default):
        widget = QtWidgets.QComboBox()
        widget.addItems(values)
        saved = self.preferences.value(key, default, type=str)
        widget.setCurrentText(saved if saved in values else default)
        form.addRow(name, widget)
        return widget

    def options(self):
        colors = self.tool_color.text().strip(), self.geometry_color.text().strip()
        if not all(valid_color(color) for color in colors):
            raise ValueError("Enter both HUD colors as six-digit HEX values, for example #2f7fe0.")
        log_level = self.log_level.currentText()
        logs.level_of(log_level)
        return DesktopOptions(loopback_endpoint(self.endpoint.text().strip()), self.temperature.value(),
                              self.max_tokens.value(), self.timeout.value(), self.tools.value(),
                              self.references.value(), self.backend.currentText(), self.feedback.currentText(),
                              self.cooldown.value(), self.expiry.value(), log_level, *colors)

    def save(self, opts):
        values = {
            "model/endpoint": opts.endpoint, "model/temperature": opts.temperature,
            "model/maxTokens": opts.max_tokens, "model/timeout": opts.timeout,
            "rag/tools": opts.tools, "rag/references": opts.references,
            "diagnostics/backend": opts.backend, "diagnostics/feedback": opts.feedback,
            "diagnostics/cooldown": opts.cooldown, "diagnostics/expiry": opts.expiry,
            "logging/level": opts.log_level,
            "hud/toolColor": opts.tool_color, "hud/geometryColor": opts.geometry_color,
        }
        for key, value in values.items():
            self.preferences.setValue(key, value)
