"""Standalone Qt workspace and its loopback-only APEX service."""
import argparse
import importlib.util
import logging
import os
import socket
import sqlite3
import subprocess
import sys
import threading
from tempfile import TemporaryDirectory
from pathlib import Path
from dataclasses import replace

from PySide6 import QtGui

from cangi_freecad.plan import plan
from cangi_freecad.qt import QtCore, QtWidgets
from cangi_freecad.voice_shortcut import MODIFIERS, SHORTCUT_LABEL, SHORTCUT_SETTING, PushToTalkShortcut, chord, read_shortcut
from cangi_freecad.workspace import WorkspaceWindow, button, label
from cangi_freecad.workspace_visuals import brand_pixmap
from cangi import logs
from cangi.protocol import log_config_frame

from .app import ApexApp
from .brain.api import BrainAPI
from .desktop_learning import ChatHistoryPanel, SkillsPage
from .desktop_options import OptionsEditor
from .desktop_profile import ProfilePage
from .history import ChatHistory
from .lessons import lesson_plan
from .guide.api import GuideAPI
from .guide.chat import MAX_TURNS
from .guideapps import GUIDE_APP_SETTING, GUIDE_APPS, auto_label, guide_app
from .guide import voice
from . import voicepack
from .guide.llm import LLMConfig, LLMError, OpenAICompatClient
from .cloudmodel import cloud_config, describe as describe_cloud
from .rag.index import KnowledgeBase


class VoicePackDownload(QtCore.QObject):
    """Downloads the voice pack on a worker thread; the signals arrive on the GUI thread."""
    progress = QtCore.Signal(int, int)
    finished = QtCore.Signal(str)
    failed = QtCore.Signal(str)

    def start(self):
        threading.Thread(target=self._run, name="apex-voice-pack", daemon=True).start()

    def _run(self):
        try:
            path = voicepack.download(progress=lambda done, total: self.progress.emit(done, total))
        except (voicepack.VoicePackError, OSError) as exc:
            self.failed.emit(str(exc))
        else:
            self.finished.emit(str(path))


class DesktopSession:
    def __init__(self, settings, port=None):
        self.settings = settings
        self.default_model = LLMConfig.local().model
        self.core = None
        self.guide = None
        self.brain = None
        self.frame = {}
        self.last_display = None
        self.error = ""
        self.history = self.init_history()
        self.conversation_id = settings.value("history/current", 0, type=int) or None
        self.history_turns = []
        self.history_panel = ChatHistoryPanel(self.history, self.open_conversation, self.delete_conversation)
        self.skills_page = SkillsPage(settings, self.ask_about_skill, self.start_learning)
        self.profile = ProfilePage(settings.value("profile/displayName", "", type=str),
                                   settings.value("guideLevel", "basic", type=str), self.save_profile)
        self.profile.update_progress(self.skills_page.progress)

        self.has_local_voice = importlib.util.find_spec("faster_whisper") is not None
        self._voice_key = None
        self.transcriber = None
        preferences = self.settings_panel(port)
        self.options = self.options_editor.options()
        logs.setup(self.options.log_level, file_name="desktop.log")
        self.transcriber = self.voice_transcriber()
        pages = (("skills", "Skill tree", "Build from your first sketch to an intermediate mounting plate.",
                  self.skills_page),
                 ("profile", "Profile", "Personalise your local workspace and see your practice progress.",
                  self.profile))
        self.window = WorkspaceWindow(None, self.send_guide, self.send_diagnostic, self.send_audio, preferences,
                                      desktop_pages=pages, on_new_conversation=self.new_conversation,
                                      chat_history=self.history_panel)
        self.shortcut = None
        if self.window._voice is not None:
            self.shortcut = PushToTalkShortcut(
                self.window, self.window, self.window._voice,
                reveal=self.show_chat_for_voice,
                ready=lambda: self.core is not None and self.window._voice.available and self.transcriber is not None,
            )
        self.app_choice = QtWidgets.QComboBox()
        self.app_choice.setAccessibleName("CAD application for questions")
        self.app_choice.setToolTip("Which CAD application the guide plans for. Auto uses the connected "
                                   "application you used last; choose one to override it.")
        self.app_choice.addItem(auto_label({}), "auto")
        for key, name in GUIDE_APPS:
            self.app_choice.addItem(name, key)
        saved = self.app_choice.findData(settings.value(GUIDE_APP_SETTING, "auto", type=str))
        self.app_choice.setCurrentIndex(max(saved, 0))
        self.app_choice.currentIndexChanged.connect(
            lambda _: self.settings.setValue(GUIDE_APP_SETTING, self.app_choice.currentData()))
        self.window.add_composer_widget(self.app_choice)
        self.window.set_profile_name(self.profile.name.text())
        self.update_appearance()
        self.window.show_page(self.start_page.currentData())
        if settings.value("appearance/startPage", "home", type=str) == "history":
            self.window.set_history_visible(True)
        self.timer = QtCore.QTimer(self.window)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(200)
        self.start_core()

    def init_history(self):
        if self.settings.format() == QtCore.QSettings.IniFormat:
            directory = Path(self.settings.fileName()).parent
            filename = Path(self.settings.fileName()).stem + "-chat.sqlite3"
        else:
            directory = Path(QtCore.QStandardPaths.writableLocation(QtCore.QStandardPaths.AppLocalDataLocation))
            filename = "chat-history.sqlite3"
        try:
            return ChatHistory(directory / filename)
        except (sqlite3.Error, OSError):
            logging.exception("Could not open local chat history")
            return None

    def set_conversation(self, key, turns):
        self.conversation_id, self.history_turns = key, turns
        self.settings.setValue("history/current", key or 0)
        self.settings.sync()
        self.history_panel.active = key

    def save_conversation(self, turns):
        if not self.history or turns == self.history_turns:
            return
        try:
            if turns:
                key = self.history.save(self.conversation_id, turns)
            elif self.conversation_id is not None:
                self.history.delete(self.conversation_id)
                key = None
            else:
                return
        except sqlite3.Error:
            self.history_panel.message.setText("Could not save the current chat.")
            return
        self.set_conversation(key, turns)
        self.history_panel.reload()

    def switch_conversation(self, key, turns):
        previous = self.core.guide.restore_conversation(turns)
        self.save_conversation(previous)
        self.set_conversation(key, turns[-MAX_TURNS:])
        self.history_panel.reload()
        self.refresh()

    def new_conversation(self):
        if self.guide:
            self.switch_conversation(None, [])
        self.window.show_question("")

    def open_conversation(self, key):
        if not self.guide:
            self.history_panel.message.setText("Start the local APEX service to continue this chat.")
            return
        if key != self.conversation_id:
            try:
                turns = self.history.turns(key)
            except sqlite3.Error:
                self.history_panel.message.setText("Could not open this chat.")
                return
            if not turns:
                self.history_panel.reload()
                return
            self.switch_conversation(key, turns)
        self.window.show_question("")

    def delete_conversation(self, key):
        if not self.history:
            return
        try:
            self.history.delete(key)
        except sqlite3.Error:
            self.history_panel.message.setText("Could not delete this chat.")
            return
        if key == self.conversation_id:
            self.set_conversation(None, [])
            if self.guide:
                self.core.guide.restore_conversation([])
                self.refresh()
        self.history_panel.reload()

    def save_profile(self, display_name, level):
        self.settings.setValue("profile/displayName", display_name)
        self.settings.setValue("guideLevel", level)
        self.settings.sync()
        self.window.set_profile_name(display_name)
        if self.guide:
            self.send_guide({"action": "level", "level": level})
        self.refresh()

    def start_learning(self, skill_id):
        if self.skills_page.progress.status(skill_id) == "Locked":
            return
        if (self.core is None or not self.core.pipeline.hub.client_count()
                or self.core.guide.context.state("freecad") is None):
            self.skills_page.lesson_message.setText("Open FreeCAD with the APEX adapter connected, then try again.")
            return
        active = self.guide.state().get("active") or {}
        if active.get("lesson") != skill_id:
            self.switch_conversation(None, [])
            self.core.guide.start_lesson(lesson_plan(skill_id), "freecad", skill_id)
        self.refresh()
        self.window.show_page("guide")

    def finish_lessons(self):
        finished = self.core.guide.take_finished_lessons()
        for skill_id in finished:
            self.skills_page.lesson_finished(skill_id)
        if finished:
            self.profile.update_progress(self.skills_page.progress)

    def ask_about_skill(self, question):
        self.window.show_question(question)

    def settings_panel(self, port):
        panel = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        tabs = QtWidgets.QTabWidget()
        layout.addWidget(tabs)

        def tab(title):
            page = QtWidgets.QWidget()
            form = QtWidgets.QFormLayout(page)
            form.setContentsMargins(12, 12, 12, 12)
            form.setSpacing(9)
            tabs.addTab(page, title)
            return form

        connection = tab("Model && connection")
        self.model = QtWidgets.QLineEdit(self.settings.value("model", self.default_model, type=str))
        self.port = QtWidgets.QSpinBox()
        self.port.setRange(1, 65535)
        self.port.setValue(port if port is not None else self.settings.value("port", 8765, type=int))
        self.rag = QtWidgets.QCheckBox("Include CAD reference passages in answers")
        self.rag.setChecked(self.settings.value("useReferences", True, type=bool))
        self.provider = QtWidgets.QComboBox()
        self.provider.addItem("Local (Ollama on this computer)", "local")
        self.provider.addItem("Cloud (Cloudflare, settings from .env)", "cloud")
        self.provider.setCurrentIndex(max(0, self.provider.findData(
            self.settings.value("model/provider", "local", type=str))))
        self.env_file = QtWidgets.QLineEdit(self.settings.value("model/envFile", "", type=str))
        self.env_file.setPlaceholderText("Default: .env here, in the project folder or in the APEX-GUI config folder")
        self.env_file.setAccessibleName("Cloud settings file")
        env_row = QtWidgets.QHBoxLayout()
        env_row.addWidget(self.env_file, 1)
        env_row.addWidget(button("Choose…", self.select_env_file))
        self.cloud_detail = label(role="WorkspaceMuted")
        connection.addRow("Model provider", self.provider)
        connection.addRow("Ollama model", self.model)
        connection.addRow("Cloud settings file", env_row)
        connection.addRow(self.cloud_detail)
        self.provider.currentIndexChanged.connect(lambda *_: self.update_provider())
        self.env_file.editingFinished.connect(self.update_provider)
        self.update_provider()
        connection.addRow("CAD connection port", self.port)
        connection.addRow(self.rag)
        connection.addRow(label("Run the selected model in Ollama on this computer. Use the same port in the CAD adapter.",
                                "WorkspaceMuted"))
        self.connection_detail = label(role="WorkspaceMuted")
        connection.addRow(self.connection_detail)

        voice = tab("Voice && shortcuts")
        self.voice_enabled = QtWidgets.QCheckBox("Enable push-to-talk shortcut")
        self.voice_key = QtWidgets.QKeySequenceEdit()
        self.voice_key.setAccessibleName("Push-to-talk shortcut")
        if hasattr(self.voice_key, "setMaximumSequenceLength"):
            self.voice_key.setMaximumSequenceLength(1)
        self._set_voice_key(read_shortcut(self.settings))
        self.voice_enabled.toggled.connect(self.voice_key.setEnabled)
        self.voice_key.setEnabled(self.voice_enabled.isChecked())
        voice.addRow(self.voice_enabled)
        voice.addRow("Hold to ask", self.voice_key)
        voice.addRow(button("Restore Alt+Space", lambda: self._set_voice_key(SHORTCUT_LABEL)))
        voice.addRow(label("Record one key combination. Hold it while the APEX window is focused and release to ask. "
                           "The updated CAD dock also reads this preference.", "WorkspaceMuted"))
        voice.addRow(label("Page search uses Ctrl+K. Voice capture requires a compatible microphone recorder.",
                           "WorkspaceMuted"))
        self.voice_runtime = QtWidgets.QLineEdit(self.settings.value("voice/python", "", type=str))
        self.voice_runtime.setPlaceholderText("Python with faster-whisper installed")
        runtime_row = QtWidgets.QHBoxLayout()
        runtime_row.addWidget(self.voice_runtime, 1)
        runtime_row.addWidget(button("Browse…", self.select_voice_runtime))
        self.voice_model = QtWidgets.QLineEdit(self.settings.value("voice/model", "base", type=str))
        self.voice_pack_status = label(role="WorkspaceMuted")
        self.voice_pack_button = button("Download voice pack", self.download_voice_pack)
        voice.addRow("Voice pack", self.voice_pack_status)
        voice.addRow(self.voice_pack_button)
        voice.addRow("Whisper model", self.voice_model)
        voice.addRow("External Python (advanced)", runtime_row)
        voice.addRow(label("The voice pack is a one-time download that transcribes speech on this computer; no "
                           "Python is needed. Advanced: an external Python with faster-whisper is used instead "
                           "when set. Enter a Faster Whisper model name or a local model folder; the model "
                           "downloads on first use.", "WorkspaceMuted"))
        self._pack_download = None
        self.update_voice_pack()

        appearance = tab("Appearance")
        self.accent = QtWidgets.QComboBox()
        for name, key in (("Poster blue", "Blue"), ("Drafting teal", "Mint"), ("Amber", "Amber")):
            self.accent.addItem(name, key)
        accent = self.accent.findData(self.settings.value("appearance/accent", "Blue", type=str))
        self.accent.setCurrentIndex(max(0, accent))
        self.start_page = QtWidgets.QComboBox()
        for name, route in (("Home", "home"), ("Chat", "chat"), ("Guide", "guide"), ("Diagnostic brain", "diagnostics")):
            self.start_page.addItem(name, route)
        self.start_page.addItem("Skill tree", "skills")
        route = self.settings.value("appearance/startPage", "home", type=str)
        index = self.start_page.findData("chat" if route == "history" else route)
        self.start_page.setCurrentIndex(max(0, index))
        self.show_activity = QtWidgets.QCheckBox("Show recent activity on Home")
        self.show_activity.setChecked(self.settings.value("appearance/showActivity", True, type=bool))
        appearance.addRow("Accent", self.accent)
        appearance.addRow("Open APEX on", self.start_page)
        appearance.addRow(self.show_activity)

        self.options_editor = OptionsEditor(
            self.settings, tab("Model tuning"), tab("Diagnostics"), tab("HUD colors"))
        footer = QtWidgets.QHBoxLayout()
        footer.addWidget(button("Save and apply", self.apply_settings, True))
        self.settings_status = label(role="WorkspaceMuted")
        footer.addWidget(self.settings_status, 1)
        layout.addLayout(footer)
        return panel

    def update_voice_pack(self):
        pack = voicepack.find()
        if pack is not None:
            self.voice_pack_status.setText("Installed: %s" % pack)
            self.voice_pack_button.setText("Download again")
        elif voicepack.asset_name() is None:
            self.voice_pack_status.setText("Not available for this system. Use an external Python with faster-whisper.")
            self.voice_pack_button.setEnabled(False)
        else:
            self.voice_pack_status.setText("Not installed.")

    def download_voice_pack(self):
        if self._pack_download is not None:
            return
        self._pack_download = download = VoicePackDownload()
        self.voice_pack_button.setEnabled(False)
        self.voice_pack_status.setText("Downloading…")
        download.progress.connect(lambda done, total: self.voice_pack_status.setText(
            "Downloading… %d of %d MB" % (done // 1_000_000, total // 1_000_000) if total
            else "Downloading… %d MB" % (done // 1_000_000)))
        download.finished.connect(self._voice_pack_ready)
        download.failed.connect(self._voice_pack_failed)
        download.start()

    def _voice_pack_ready(self, path):
        self._pack_download = None
        self.voice_pack_button.setEnabled(True)
        self.update_voice_pack()
        self.transcriber = self.voice_transcriber()   # picks the pack up (unless an external Python is set)
        if self.core is not None:
            self.core.guide.set_transcriber(self.transcriber)
        self.window.set_voice_runtime_ready(self.transcriber is not None)

    def _voice_pack_failed(self, message):
        self._pack_download = None
        self.voice_pack_button.setEnabled(True)
        self.voice_pack_status.setText("Download failed: %s" % message)

    def select_env_file(self):
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self.window, "Select the cloud settings file (.env)")
        if path:
            self.env_file.setText(path)
            self.update_provider()

    def update_provider(self):
        """Enable the fields of the chosen provider and say which cloud model would be used (never the token)."""
        cloud = self.provider.currentData() == "cloud"
        self.model.setEnabled(not cloud)
        self.env_file.setEnabled(cloud)
        if not cloud:
            self.cloud_detail.setText("")
            return
        try:
            config, path = cloud_config(self.env_file.text().strip())
        except LLMError as exc:
            self.cloud_detail.setText("Cloud model not ready: %s. Needs CANGI_LLM_API_KEY, CANGI_LLM_BASE_URL and "
                                      "CANGI_LLM_MODEL." % exc)
            return
        self.cloud_detail.setText("Uses %s. Questions and the CAD context go online to this service; voice is "
                                  "still transcribed on this computer. The token stays in the file." % describe_cloud(config, path))

    def select_voice_runtime(self):
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self.window, "Select the Python executable")
        if path:
            self.voice_runtime.setText(path)

    def voice_transcriber(self):
        """The transcriber for the current voice settings: reused while they are unchanged, so the
        Whisper model is loaded once, not on every question or settings save."""
        model = self.voice_model.text().strip() or "base"
        executable = self.voice_runtime.text().strip()
        key = (executable, model, self.has_local_voice, voicepack.find())
        if key == self._voice_key:
            return self.transcriber
        self.close_transcriber()
        self._voice_key = key
        transcriber = self.new_transcriber(executable, model)
        if transcriber is not None:
            threading.Thread(target=transcriber.warm_up, name="apex-voice-load", daemon=True).start()
        return transcriber

    def close_transcriber(self):
        close = getattr(self.transcriber, "close", None)
        if close is not None:
            close()
        self.transcriber = None
        self._voice_key = None

    def new_transcriber(self, executable, model):
        """Whisper from, in order: the external Python set in Settings (advanced), the voice pack, or
        faster-whisper in this app's own Python (running from a checkout with the voice extra)."""
        creationflags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        if not executable:
            pack = voicepack.find()
            if pack is not None:
                return voice.WorkerTranscriber(voicepack.command(pack, model), env=self.child_env(),
                                               creationflags=creationflags)
            return voice.WhisperTranscriber(model) if self.has_local_voice else None

        worker = Path(voice.__file__).with_suffix(".py")
        # One worker process for the session: it loads the model once (see voice.WorkerTranscriber).
        return voice.WorkerTranscriber([executable, str(worker), model], env=self.child_env(),
                                       creationflags=creationflags)

    @staticmethod
    def child_env():
        """Environment for a voice process: without this app's PyInstaller library and Python paths."""

        env = dict(os.environ)
        original_path = env.pop("LD_LIBRARY_PATH_ORIG", "")
        if original_path:
            env["LD_LIBRARY_PATH"] = original_path
        else:
            env.pop("LD_LIBRARY_PATH", None)
        env.pop("PYTHONPATH", None)
        return env

    def _set_voice_key(self, shortcut):
        self.voice_enabled.setChecked(bool(shortcut))
        self.voice_key.setKeySequence(QtGui.QKeySequence.fromString(shortcut or SHORTCUT_LABEL,
                                                                   QtGui.QKeySequence.PortableText))

    def update_appearance(self):
        shortcut = read_shortcut(self.settings)
        self.window.set_appearance(self.accent.currentData(), self.show_activity.isChecked())
        self.window.set_voice_shortcut(shortcut)
        self.window.set_voice_runtime_ready(self.transcriber is not None)
        if self.shortcut is not None:
            self.shortcut.set_shortcut(shortcut)

    def voice_preference(self):
        if not self.voice_enabled.isChecked():
            return ""
        sequence = self.voice_key.keySequence()
        text = sequence.toString(QtGui.QKeySequence.PortableText)
        modifier_mask = 0
        for modifier in MODIFIERS:
            if modifier != QtCore.Qt.ShiftModifier:
                modifier_mask |= getattr(modifier, "value", modifier)
        if not chord(sequence) & modifier_mask or text in {"Ctrl+K", "Alt+F4"}:
            raise ValueError("Choose one shortcut with Ctrl, Alt, or Meta. Ctrl+K and Alt+F4 are reserved.")
        return text

    def model_config(self):
        """The chosen model with the tuning from Settings. Raises LLMError when the cloud .env is incomplete."""
        tuning = dict(temperature=self.options.temperature, max_tokens=self.options.max_tokens,
                      timeout_s=self.options.timeout)
        if self.provider.currentData() == "cloud":
            config, _ = cloud_config(self.env_file.text().strip())
            return replace(config, **tuning)
        return replace(LLMConfig.local(), base_url=self.options.endpoint,
                       model=self.model.text().strip() or self.default_model, **tuning)

    @staticmethod
    def backend_label(config):
        return "%s · %s" % ("Local" if config.is_local else "Cloud", config.model)

    def start_core(self):
        notice = ""
        try:
            config = self.model_config()
        except LLMError as exc:
            # Keep the app usable: chat falls back to the local model until the cloud file is fixed.
            notice = f"Cloud model not ready ({exc}); using the local model."
            config = replace(LLMConfig.local(), base_url=self.options.endpoint,
                             model=self.model.text().strip() or self.default_model)
        try:
            core = ApexApp(port=self.port.value(), chat=OpenAICompatClient(config),
                           guide_backend=self.backend_label(config),
                           guide_level=self.settings.value("guideLevel", "basic", type=str),
                           knowledge=KnowledgeBase.load(k=self.options.references) if self.rag.isChecked() else None,
                           brain_config=self.options.diagnostics(),
                           transcribe=self.transcriber)
        except OSError as exc:
            self.error = f"Could not start APEX on port {self.port.value()}. {exc}"
        else:
            core.pipeline.presenter.sinks.append(self)
            self.core = core
            core.guide.tools_k = self.options.tools
            self.guide = GuideAPI(core.guide)
            self.brain = BrainAPI(core.brain)
            if self.history and self.conversation_id is not None:
                try:
                    turns = self.history.turns(self.conversation_id)
                    core.guide.restore_conversation(turns)
                    self.set_conversation(self.conversation_id if turns else None, turns[-MAX_TURNS:])
                except sqlite3.Error:
                    self.history_panel.message.setText("Could not restore the last open chat.")
            core.start()
            self.error = notice
        self.refresh()

    def apply_settings(self):
        try:
            shortcut = self.voice_preference()
            options = self.options_editor.options()
        except ValueError as exc:
            self.settings_status.setText(str(exc))
            return
        runtime = self.voice_runtime.text().strip()
        if runtime and (not Path(runtime).is_file() or not Path(runtime).is_absolute()):
            self.settings_status.setText("Choose the full path to a Python executable.")
            return
        logs_changed = options.log_level != self.options.log_level
        previous, self.options = self.options, options
        try:
            config = self.model_config()
        except LLMError as exc:
            self.options = previous
            self.settings_status.setText(f"Cloud model not ready: {exc}.")
            return
        self.options_editor.save(options)
        if config.is_local:
            self.model.setText(config.model)
            self.settings.setValue("model", config.model)
        self.settings.setValue("model/provider", self.provider.currentData())
        self.settings.setValue("model/envFile", self.env_file.text().strip())
        self.settings.setValue("port", self.port.value())
        self.settings.setValue(SHORTCUT_SETTING, shortcut)
        self.settings.setValue("voice/python", runtime)
        self.settings.setValue("voice/model", self.voice_model.text().strip() or "base")
        self.settings.setValue("useReferences", self.rag.isChecked())
        self.settings.setValue("appearance/accent", self.accent.currentData())
        self.settings.setValue("appearance/startPage", self.start_page.currentData())
        self.settings.setValue("appearance/showActivity", self.show_activity.isChecked())
        self.settings.sync()
        if logs_changed:
            logs.setup(options.log_level, file_name="desktop.log")
            if self.core is not None:
                self.core.pipeline.hub.broadcast_control(log_config_frame())
        self.transcriber = self.voice_transcriber()
        self.update_appearance()
        self.settings_status.setText("Preferences saved.")
        if self.core is None:
            self.start_core()
        else:
            if self.rag.isChecked() and self.core.guide.knowledge is None:
                self.core.guide.knowledge = KnowledgeBase.load(k=options.references)
            elif self.rag.isChecked():
                self.core.guide.knowledge.k = options.references
            else:
                self.core.guide.knowledge = None
            self.core.guide.tools_k = options.tools
            self.core.guide.set_transcriber(self.transcriber)
            self.core.guide.client = OpenAICompatClient(config)
            self.core.guide.backend = self.backend_label(config)
            self.error = ""
            restart = []
            if self.core.hub_address[1] != self.port.value():
                restart.append("CAD port")
            if self.core.brain.config != options.diagnostics():
                restart.append("diagnostics")
            self.error = "Reopen APEX-GUI to apply " + " and ".join(restart) + " settings." if restart else ""
            if restart:
                self.settings_status.setText(self.error)
            self.refresh()

    def send(self, frame):
        # Published by the core's worker threads. Only the Qt timer touches widgets.
        self.frame = frame

    def active_snapshot(self):
        if self.core is None or not self.core.pipeline.hub.client_count():
            return None
        state = self.core.brain.state
        focus = state.focus
        return state.latest(focus) if focus else None

    def show_chat_for_voice(self):
        """The voice shortcut keeps you on Chat or Voice, and from any other page opens Chat, where the
        question and its answer appear."""
        if self.window.current_page() not in ("chat", "voice"):
            self.window.show_page("chat")

    def connected_apps(self):
        return self.core.pipeline.hub.platforms() if self.core is not None else {}

    def send_guide(self, message):
        if self.guide is None:
            return False
        platform = guide_app(self.app_choice.currentData(), self.connected_apps())
        if platform:
            message = dict(message, platform=platform)
        sent = self.guide.send(dict(message, origin="desktop"))
        if sent and message.get("action") == "level":
            self.settings.setValue("guideLevel", self.guide.state()["level"])
        return sent

    def send_audio(self, audio):
        return self.send_guide({"action": "ask_audio", "audio": audio})

    def send_diagnostic(self, message):
        snapshot = self.active_snapshot()
        if snapshot:
            self.brain.send(dict(message, op="diagnostic", scope=snapshot.scope.to_dict()))

    def refresh(self):
        auto = auto_label(self.connected_apps())
        if self.app_choice.itemText(0) != auto:
            self.app_choice.setItemText(0, auto)
        count = self.core.pipeline.hub.client_count() if self.core else 0
        snapshot = self.active_snapshot()
        scope = dict(snapshot.scope.to_dict(), revision=snapshot.revision) if snapshot else None
        frame = self.frame
        chat = self.guide.state() if self.guide else {}
        if self.guide:
            level = chat["level"]
            if level != self.settings.value("guideLevel", "basic", type=str):
                self.settings.setValue("guideLevel", level)
            self.profile.set_level(level)
            self.finish_lessons()
            self.skills_page.set_active_lesson((chat.get("active") or {}).get("lesson"))
            self.save_conversation(chat["turns"])
        display = (count, scope, frame, chat, self.error)
        if display == self.last_display:
            return
        self.last_display = display
        view = plan(frame.get("steps", []), scope)
        view["chat"] = chat
        if self.core is None:
            status = self.error
        elif count:
            status = "Your CAD adapter is connected."
        else:
            status = "APEX is ready. Open your CAD application to connect a model, or ask a general question in Chat."
        self.window.set_desktop_status(self.core is not None, count, status)
        address = ":%d" % self.core.hub_address[1] if self.core else ""
        detail = f"Local CAD connection · 127.0.0.1{address}" if address else "Local CAD connection unavailable"
        self.connection_detail.setText(f"{detail}\n{self.error}" if self.error else detail)
        self.window.update_session(view, frame.get("status", {}), scope, "")

    def close(self):
        self.timer.stop()
        self.close_transcriber()
        if self.shortcut is not None:
            self.shortcut.close()
        if self.core is not None:
            self.finish_lessons()
            self.save_conversation(self.guide.state()["turns"])
            self.core.stop()


def main(argv=None):
    parser = argparse.ArgumentParser(description="Open the standalone APEX-GUI desktop workspace.")
    parser.add_argument("--port", type=int, help="override the local CAD connection port")
    parser.add_argument("--smoke-test", action="store_true", help="launch the workspace and verify its local CAD service")
    args = parser.parse_args(argv)
    if args.port is not None and not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")

    app = QtWidgets.QApplication([])
    app.setApplicationName("APEX-GUI")
    app.setOrganizationName("APEX")
    app.setWindowIcon(QtGui.QIcon(brand_pixmap(64, tile=True)))
    if args.smoke_test:
        with TemporaryDirectory(prefix="apex-desktop-smoke-") as directory:
            settings = QtCore.QSettings(str(Path(directory) / "preferences.ini"), QtCore.QSettings.IniFormat)
            session = DesktopSession(settings, args.port)
            try:
                session.window.show()
                app.processEvents()
                if not session.window.isVisible() or session.core is None:
                    logging.error("Desktop did not start: %s", session.error)
                    return 1
                with socket.create_connection(session.core.hub_address, timeout=3):
                    return 0
            except OSError:
                logging.exception("Desktop CAD service did not respond")
                return 1
            finally:
                session.close()
                session.window.close()
    session = DesktopSession(QtCore.QSettings(), args.port)
    app.aboutToQuit.connect(session.close)
    session.window.setWindowTitle("APEX-GUI")
    session.window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
