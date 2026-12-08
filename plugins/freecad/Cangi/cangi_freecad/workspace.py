"""Native navigation for the live APEX session in the dock or desktop app."""
import json
import platform
from pathlib import Path

from . import chatview
from .mic import Microphone
from .panel import GUIDE_LEVELS, DiagnosticPanel, HintCard
from .plan import status_text
from .qt import QtCore, QtGui, QtWidgets
from .recorder import MISSING
from .voice_shortcut import read_shortcut
from .workspace_visuals import PlateIllustration


THEME = """
QWidget#ApexWorkspace, QWidget#WorkspacePage { background: #10151d; color: #eaf0f8; }
QWidget#ApexWorkspace QWidget { color: #eaf0f8; font-size: 11pt; }
QFrame#WorkspaceSidebar { background: #151d28; border-right: 1px solid #2b3748; }
QFrame#WorkspaceHeader { background: #151d28; border-bottom: 1px solid #2b3748; }
QFrame#ApexCard, QFrame#WorkspaceCard {
    background: #171f2b; border: 1px solid #303e50; border-radius: 9px;
}
QFrame#WorkspaceHero {
    background: qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 #162838,stop:1 #144049);
    border: 1px solid #32616b; border-radius: 13px;
}
QFrame#ApexHint { background: #1d2634; border-left: 4px solid #69a9fd; }
QFrame#ApexHint[status="violated"] { border-left-color: #fd8585; }
QFrame#ApexHint[status="possible_violation"] { border-left-color: #f4bc67; }
QWidget#ApexWorkspace QLabel#WorkspaceBrand { font-size: 16pt; font-weight: 700; }
QWidget#ApexWorkspace QLabel#WorkspaceMark {
    background: #84e5d0; color: #132237; font-size: 17pt; font-weight: 800;
    border-radius: 8px;
}
QWidget#ApexWorkspace QLabel#WorkspaceMetric { color: #84e5d0; font-size: 17pt; font-weight: 700; }
QWidget#ApexWorkspace QLabel#WorkspaceHeroTitle { font-size: 27pt; font-weight: 700; }
QWidget#ApexWorkspace QLabel#WorkspaceNavGroup { color: #8a9db3; font-size: 9pt; font-weight: 700; }
QLabel#WorkspaceConnection { color: #ffd39d; background: #272935; border-radius: 6px; padding: 6px 10px; }
QLabel#WorkspaceConnection[online="true"] { color: #a0f2d7; background: #193a35; }
QWidget#ApexWorkspace QTabWidget::pane { border: 1px solid #303e50; border-radius: 6px; }
QWidget#ApexWorkspace QTabBar::tab { background: #192332; color: #aebdd0; padding: 8px 14px; }
QWidget#ApexWorkspace QTabBar::tab:selected { background: #263b4d; color: #eaf0f8; }
QWidget#ApexWorkspace QLabel#WorkspaceTitle { font-size: 24pt; font-weight: 700; }
QWidget#ApexWorkspace QLabel#WorkspaceSection, QWidget#ApexWorkspace QLabel#ApexSection,
QWidget#ApexWorkspace QLabel#ApexHintTitle {
    font-size: 12pt; font-weight: 650;
}
QWidget#ApexWorkspace QLabel#WorkspaceMuted, QWidget#ApexWorkspace QLabel#ApexMuted,
QWidget#ApexWorkspace QLabel#ApexHeadline { color: #aebdd0; }
QWidget#ApexWorkspace QPushButton {
    background: #243249; border: 1px solid #3b4e68; border-radius: 6px;
    padding: 7px 12px;
}
QWidget#ApexWorkspace QPushButton:hover { background: #304564; }
QWidget#ApexWorkspace QPushButton:focus,
QWidget#ApexWorkspace QLineEdit:focus, QWidget#ApexWorkspace QListWidget:focus {
    border: 1px solid #84e5d0;
}
QWidget#ApexWorkspace QPushButton:disabled { color: #7e8da0; background: #1d293b; }
QWidget#ApexWorkspace QPushButton#WorkspacePrimary {
    background: #84e5d0; color: #132237; font-weight: 700; border-color: #84e5d0;
}
QWidget#ApexWorkspace QPushButton#WorkspacePrimary:disabled {
    background: #26364a; color: #93a4bc; border-color: #3b4e68;
}
QWidget#ApexWorkspace QPushButton#WorkspaceNav {
    text-align: left; background: transparent; border-color: transparent; padding: 8px 10px;
}
QWidget#ApexWorkspace QPushButton#WorkspaceNav:hover { background: #243249; }
QWidget#ApexWorkspace QPushButton#WorkspaceNav:checked {
    background: #253c5d; border-color: #42638d; color: #b4d7ff; font-weight: 650;
}
QWidget#ApexWorkspace QLineEdit, QWidget#ApexWorkspace QTextBrowser,
QWidget#ApexWorkspace QComboBox, QWidget#ApexWorkspace QListWidget,
QWidget#ApexWorkspace QDoubleSpinBox, QWidget#ApexWorkspace QSpinBox {
    background: #111924; border: 1px solid #394b62; border-radius: 6px; padding: 6px;
    selection-background-color: #315787; selection-color: #ffffff;
}
QWidget#ApexWorkspace QComboBox QAbstractItemView { background: #172232; color: #eaf0f8; }
QWidget#ApexWorkspace QListWidget::item { padding: 8px; }
QWidget#ApexWorkspace QListWidget::item:selected { background: #334e75; color: #f1f6ff; }
QWidget#ApexWorkspace QProgressBar {
    background: #101722; border: 1px solid #394b62; border-radius: 4px;
    min-height: 7px; max-height: 7px;
}
QWidget#ApexWorkspace QProgressBar::chunk { background: #84e5d0; border-radius: 3px; }
QWidget#ApexWorkspace QScrollBar:vertical { background: #10151d; width: 10px; }
QWidget#ApexWorkspace QScrollBar::handle:vertical { background: #394b62; border-radius: 4px; min-height: 24px; }
QWidget#ApexWorkspace QScrollBar::add-line:vertical,
QWidget#ApexWorkspace QScrollBar::sub-line:vertical { height: 0; }
"""

PAGES = (
    ("home", "Home"), ("chat", "Chat"), ("guide", "Guide"), ("diagnostics", "Diagnostic brain"),
    ("voice", "Voice"), ("session", "Session report"), ("settings", "Settings"),
    ("help", "How to use"), ("tutorial", "Tutorial"), ("contact", "Contact us"), ("terms", "Terms & conditions"),
)

ICONS = dict(zip((key for key, _ in PAGES), ("⌂", "◇", "↳", "◎", "●", "▤", "⚙", "?", "▷", "↗", "§")))
REPO = "https://github.com/SkeletonKing-Dev/APEX-GUI"
FIRST_QUESTION = "How do I create a sketch on the XY plane?"
TOUR = (
    ("Open a model", "Return to CAD and open a document. APEX can also give general help without a selection."),
    ("Ask a question", "In Chat, describe what you want to do. Select a CAD object first if it matters to the answer."),
    ("Follow a guide step", "Choose a step in Guide and return to CAD to see any tool or geometry cue."),
    ("Check a sketch", "Open a supported sketch in edit mode. In Diagnostic brain, state the design relationship and "
     "select Check now to review the result."),
)


def label(text="", role=None):
    widget = QtWidgets.QLabel(text)
    widget.setTextFormat(QtCore.Qt.PlainText)
    widget.setWordWrap(True)
    if role:
        widget.setObjectName(role)
    return widget


def button(text, action, primary=False):
    widget = QtWidgets.QPushButton(text)
    if primary:
        widget.setObjectName("WorkspacePrimary")
    widget.clicked.connect(lambda *_: action())
    return widget


def card(layout, title, *, role="WorkspaceCard"):
    frame = QtWidgets.QFrame()
    frame.setObjectName(role)
    content = QtWidgets.QVBoxLayout(frame)
    content.setContentsMargins(16, 12, 16, 13)
    content.setSpacing(8)
    content.addWidget(label(title, "WorkspaceSection"))
    layout.addWidget(frame)
    return content


class WorkspaceWindow(QtWidgets.QMainWindow):
    """Larger view of the same guide conversation and scoped diagnostic state as the CAD dock."""

    def __init__(self, host, on_guide, on_diagnostic, on_voice=None, desktop_settings=None):
        super().__init__(host)
        self.setWindowFlag(QtCore.Qt.Window, True)
        self.setWindowTitle("APEX-GUI Workspace")
        self.resize(1160, 760)
        self.setMinimumSize(740, 520)
        self._host = host
        self._on_guide = on_guide
        self._on_diagnostic = on_diagnostic
        self._online = False
        self._tour_index = 0
        self._step_keys = []
        self._model = {}
        self._last_chat_html = None
        self._voice = None
        self._voice_runtime_ready = True

        root = QtWidgets.QWidget()
        root.setObjectName("ApexWorkspace")
        root.setStyleSheet(THEME)
        self.setCentralWidget(root)
        shell = QtWidgets.QHBoxLayout(root)
        shell.setContentsMargins(0, 0, 0, 0)
        shell.setSpacing(0)
        sidebar = QtWidgets.QFrame()
        sidebar.setObjectName("WorkspaceSidebar")
        sidebar.setFixedWidth(198)
        nav = QtWidgets.QVBoxLayout(sidebar)
        nav.setContentsMargins(12, 15, 12, 14)
        nav.setSpacing(5)
        brand = QtWidgets.QHBoxLayout()
        mark = label("A", "WorkspaceMark")
        mark.setFixedSize(32, 32)
        mark.setAlignment(QtCore.Qt.AlignCenter)
        brand.addWidget(mark)
        brand.addWidget(label("APEX-GUI", "WorkspaceBrand"))
        nav.addLayout(brand)
        nav.addSpacing(15)
        self._nav = {}
        group = QtWidgets.QButtonGroup(self)
        for key, name in PAGES:
            if key in {"home", "settings", "help"}:
                if key != "home":
                    nav.addSpacing(8)
                group_title = {"home": "WORKSPACE", "settings": "PREFERENCES", "help": "SUPPORT"}[key]
                nav.addWidget(label(group_title, "WorkspaceNavGroup"))
            visible_name = name.replace("&", "&&")
            item = button(f"{ICONS[key]}   {visible_name}", lambda route=key: self.show_page(route))
            item.setObjectName("WorkspaceNav")
            item.setAccessibleName(name)
            item.setCheckable(True)
            group.addButton(item)
            nav.addWidget(item)
            self._nav[key] = item
        nav.addStretch(1)
        if host is not None:
            nav.addWidget(button("Back to CAD", self.return_to_cad))
        shell.addWidget(sidebar)

        main = QtWidgets.QWidget()
        main_layout = QtWidgets.QVBoxLayout(main)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)
        header = QtWidgets.QFrame()
        header.setObjectName("WorkspaceHeader")
        header_content = QtWidgets.QHBoxLayout(header)
        header_content.setContentsMargins(23, 13, 20, 13)
        self._header = label(role="WorkspaceSection")
        self._header.setWordWrap(False)
        self._host_status = label("CAD · Disconnected", "WorkspaceConnection")
        self._host_status.setWordWrap(False)
        header_content.addWidget(self._header, 1)
        header_content.addWidget(self._host_status)
        jump = button("Go to…", self._page_picker)
        jump.setShortcut("Ctrl+K")
        jump.setToolTip("Open a workspace page (Ctrl+K)")
        header_content.addWidget(jump)
        main_layout.addWidget(header)
        self._stack = QtWidgets.QStackedWidget()
        main_layout.addWidget(self._stack, 1)
        shell.addWidget(main, 1)
        self._pages = {}
        self._home()
        self._chat()
        self._guide()
        self._diagnostics()
        self._voice_page(on_voice)
        self._session()
        self._settings(desktop_settings)
        self._help()
        self._tutorial()
        self._support()
        self.show_page("home")
        if host is None:
            self.set_desktop_status(False, 0, "Starting the local APEX service…")
        else:
            self.set_connected(False)

    def _page(self, key, title, blurb=""):
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        body = QtWidgets.QWidget()
        body.setObjectName("WorkspacePage")
        layout = QtWidgets.QVBoxLayout(body)
        layout.setContentsMargins(24, 19, 24, 20)
        layout.setSpacing(13)
        if title:
            layout.addWidget(label(title, "WorkspaceTitle"))
        if blurb:
            layout.addWidget(label(blurb, "WorkspaceMuted"))
        scroll.setWidget(body)
        self._stack.addWidget(scroll)
        self._pages[key] = scroll
        return layout

    def show_page(self, key):
        if self._voice is not None and self._stack.currentWidget() is self._pages["voice"] and key != "voice":
            self._voice.cancel()
        self._nav[key].setChecked(True)
        self._stack.setCurrentWidget(self._pages[key])
        self._header.setText(dict(PAGES)[key])
        if key == "voice" and self._host is not None:
            self.set_voice_shortcut(read_shortcut())

    def _page_picker(self):
        names = [name for _, name in PAGES]
        selection, accepted = QtWidgets.QInputDialog.getItem(
            self, "Go to page", "Page", names, self._stack.currentIndex(), False)
        if accepted:
            self.show_page(PAGES[names.index(selection)][0])

    def return_to_cad(self):
        self.hide()
        self._host.show()
        self._host.activateWindow()

    def hideEvent(self, event):
        if self._voice is not None:
            self._voice.cancel()
        super().hideEvent(event)

    def _home(self):
        layout = self._page("home", "")
        hero = QtWidgets.QFrame()
        hero.setObjectName("WorkspaceHero")
        hero_row = QtWidgets.QHBoxLayout(hero)
        hero_row.setContentsMargins(24, 17, 18, 17)
        intro = QtWidgets.QVBoxLayout()
        intro.addWidget(label("Welcome to APEX-GUI", "WorkspaceHeroTitle"))
        intro.addWidget(label("Ask about your model, work through a CAD operation, or check a sketch before you edit it."))
        self._home_state = label(role="WorkspaceMuted")
        intro.addWidget(self._home_state)
        actions = QtWidgets.QHBoxLayout()
        actions.addWidget(button("Ask APEX", lambda: self.show_page("chat"), True))
        actions.addWidget(button("Start tutorial", lambda: self.show_page("tutorial")))
        actions.addStretch(1)
        intro.addLayout(actions)
        hero_row.addLayout(intro, 5)
        hero_row.addWidget(PlateIllustration(), 4)
        layout.addWidget(hero)

        tiles = QtWidgets.QHBoxLayout()
        self._home_stats = {}
        for key, title in (("adapter", "CAD connection"), ("question", "Questions"), ("plan", "Guide plans")):
            tile = card(tiles, title)
            value = label("—", "WorkspaceMetric")
            tile.addWidget(value)
            self._home_stats[key] = value
        layout.addLayout(tiles)

        panels = QtWidgets.QHBoxLayout()
        guide = card(panels, "Current guide")
        self._home_step = label(role="WorkspaceMuted")
        guide.addWidget(self._home_step)
        guide.addStretch(1)
        self._resume = button("View guide", lambda: self.show_page(self._resume_route))
        guide.addWidget(self._resume, 0, QtCore.Qt.AlignLeft)
        check = card(panels, "Sketch diagnostics")
        self._home_scope = label(role="WorkspaceMuted")
        check.addWidget(self._home_scope)
        check.addStretch(1)
        check.addWidget(button("Open diagnostics", lambda: self.show_page("diagnostics")), 0, QtCore.Qt.AlignLeft)
        layout.addLayout(panels)

        activity = card(layout, "Recent activity")
        self._activity_card = activity.parentWidget()
        self._activity = label(role="WorkspaceMuted")
        activity.addWidget(self._activity)
        layout.addStretch(1)

    def set_appearance(self, accent, show_activity=True):
        colors = {"Mint": "#84e5d0", "Blue": "#80b8ff", "Amber": "#f2c284"}
        self.centralWidget().setStyleSheet(THEME.replace("#84e5d0", colors.get(accent, colors["Mint"])))
        self._activity_card.setVisible(show_activity)

    def _chat(self):
        layout = self._page("chat", "Chat", "Ask a CAD question, then open the guide to follow the answer.")
        prompts = QtWidgets.QHBoxLayout()
        for title, question in (
            ("Create a sketch", FIRST_QUESTION),
            ("Model a plate", "How do I model a plate with a centred hole?"),
            ("Check constraints", "How can I tell whether my sketch is fully constrained?"),
        ):
            prompts.addWidget(button(title, lambda text=question: self._example(text)))
        prompts.addStretch(1)
        layout.addLayout(prompts)
        self._transcript = QtWidgets.QTextBrowser()
        self._transcript.setOpenLinks(False)
        self._transcript.setMinimumHeight(225)
        self._transcript.setAccessibleName("Guide conversation")
        self._transcript.anchorClicked.connect(self._chat_link)
        layout.addWidget(self._transcript, 1)
        self._chat_status = label(role="WorkspaceMuted")
        layout.addWidget(self._chat_status)
        row = QtWidgets.QHBoxLayout()
        self._question = QtWidgets.QLineEdit()
        self._question.setPlaceholderText("Ask about a CAD operation")
        self._question.setAccessibleName("CAD question")
        self._question.returnPressed.connect(self._submit)
        self._ask = button("Ask", self._submit, True)
        self._clear = button("Clear chat", self._clear_chat)
        row.addWidget(self._question, 1)
        row.addWidget(self._ask)
        row.addWidget(self._clear)
        layout.addLayout(row)

    def _clear_chat(self):
        choice = QtWidgets.QMessageBox.question(self, "Clear the current chat?",
                                               "This also clears the active guide in the CAD dock.")
        if choice == QtWidgets.QMessageBox.Yes:
            self._send_guide({"action": "clear"})

    def _submit(self):
        question = self._question.text().strip()
        if question and self._send_guide({"action": "ask", "text": question}):
            self._question.clear()

    def _chat_link(self, url):
        index = chatview.goto_index(url.toString())
        if index is not None and self._send_guide({"action": "goto", "index": index}):
            self.show_page("guide")

    def _guide(self):
        layout = self._page("guide", "Guide and step selector",
                            "Follow the steps in CAD. Select any step to move the current highlight.")
        current = card(layout, "Current step")
        self._step_label = label()
        current.addWidget(self._step_label)
        self._progress = QtWidgets.QProgressBar()
        self._progress.setTextVisible(False)
        self._steps_title = label("Steps", "WorkspaceSection")
        self._progress.setAccessibleName("Current guide progress")
        current.addWidget(self._progress)
        self._tool_note = label(role="WorkspaceMuted")
        current.addWidget(self._tool_note)
        self._steps = QtWidgets.QListWidget()
        self._steps.setWordWrap(True)
        self._steps.setAccessibleName("Guide steps")
        self._steps.setMinimumHeight(150)
        self._steps.itemActivated.connect(lambda item: self._select_step(self._steps.row(item)))
        layout.addWidget(self._steps_title)
        layout.addWidget(self._steps, 1)
        row = QtWidgets.QHBoxLayout()
        self._back = button("Back", lambda: self._send_guide({"action": "back"}))
        self._next = button("Next", lambda: self._send_guide({"action": "next"}), True)
        self._stop = button("Stop guide", lambda: self._send_guide({"action": "stop"}))
        self._jump = button("Go to step", lambda: self._select_step(self._steps.currentRow()))
        for control in (self._back, self._next, self._jump, self._stop):
            row.addWidget(control)
        row.addStretch(1)
        if self._host is not None:
            row.addWidget(button("View in CAD", self.return_to_cad))
        layout.addLayout(row)

    def _select_step(self, index):
        if index >= 0:
            self._send_guide({"action": "goto", "index": index})

    def _diagnostics(self):
        layout = self._page("diagnostics", "Diagnostic brain", "Check a design relationship before changing the model.")
        context = card(layout, "Active sketch")
        self._scope = label(role="WorkspaceMuted")
        context.addWidget(self._scope)
        self._hint = HintCard(lambda finding: self._send_diagnostic({"action": "dismiss", "finding_id": finding}))
        layout.addWidget(self._hint)
        self._diagnostic = DiagnosticPanel(self._send_diagnostic)
        layout.addWidget(self._diagnostic)
        rule = card(layout, "Hole placement during a width change")
        rule.addWidget(label("APEX checks whether the hole remains centred or keeps a specified offset in a supported rectangular sketch."))
        rule.addWidget(label("Open the sketch in edit mode, choose the intended relationship, and select Check now. The trial uses a sketch snapshot.", "WorkspaceMuted"))
        layout.addStretch(1)

    def _voice_page(self, on_voice):
        layout = self._page("voice", "Voice questions",
                            "Hold the control while speaking. Release it to submit a question.")
        controls = card(layout, "Push to talk")
        self._voice_status = label(role="WorkspaceMuted")
        self._voice_button = QtWidgets.QPushButton("Hold to Ask")
        self._voice_button.setObjectName("WorkspacePrimary")
        if on_voice is not None:
            self._voice = Microphone(self, on_voice, self._voice_status.setText)
            self._voice_button.pressed.connect(self._voice.press)
            self._voice_button.released.connect(self._voice.release)
        controls.addWidget(self._voice_button, 0, QtCore.Qt.AlignLeft)
        controls.addWidget(self._voice_status)
        self._voice_chord = label(role="WorkspaceMetric")
        self.set_voice_shortcut(read_shortcut())
        controls.addWidget(self._voice_chord)
        controls.addWidget(button("Change voice shortcut", lambda: self.show_page("settings")), 0, QtCore.Qt.AlignLeft)
        controls.addWidget(label("Microphone audio is transcribed locally. The transcript is added to Chat."))
        layout.addStretch(1)

    def set_voice_runtime_ready(self, ready):
        self._voice_runtime_ready = ready
        self._refresh()

    def set_voice_shortcut(self, shortcut):
        self._voice_chord.setText(shortcut or "Keyboard shortcut off")

    def _session(self):
        layout = self._page("session", "Session report", "Summary of the conversation currently retained by APEX.")
        overview = card(layout, "Session activity")
        self._metrics = label()
        self._session_context = label(role="WorkspaceMuted")
        overview.addWidget(self._metrics)
        overview.addWidget(self._session_context)
        actions = QtWidgets.QHBoxLayout()
        actions.addWidget(button("Review chat", lambda: self.show_page("chat")))
        self._export = button("Export session", self._export_session)
        actions.addWidget(self._export)
        actions.addStretch(1)
        overview.addLayout(actions)
        layout.addStretch(1)

    def _export_session(self):
        filename, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Export session", "apex-session.json",
                                                            "JSON files (*.json)")
        if filename:
            try:
                Path(filename).write_text(json.dumps(self._model.get("chat") or {}, indent=2, ensure_ascii=False),
                                          encoding="utf-8")
            except OSError as exc:
                QtWidgets.QMessageBox.warning(self, "Could not save session", str(exc))

    def _settings(self, desktop_settings):
        layout = self._page("settings", "Settings")
        guide = card(layout, "Guide explanation")
        self._level = QtWidgets.QComboBox()
        self._level.setAccessibleName("Guide explanation level")
        for name, key in GUIDE_LEVELS:
            self._level.addItem(name, key)
        self._level.currentIndexChanged.connect(self._change_level)
        guide.addWidget(self._level)
        connection = card(layout, "Connection and host")
        self._backend = label()
        connection.addWidget(self._backend)
        if desktop_settings is None:
            connection.addWidget(label(f"FreeCAD adapter · {platform.system()}"))
            connection.addWidget(label("The guide model and voice options are configured when starting APEX."))
        else:
            connection.addWidget(desktop_settings)
        layout.addStretch(1)

    def _help(self):
        layout = self._page("help", "How to use APEX-GUI")
        connect = ("Open your CAD application with its APEX adapter enabled. Configure the local model in Settings."
                   if self._host is None else "Start the APEX core with apex run. Add --guide local for a configured "
                   "local guide or --guide for a configured hosted model.")
        for title, body in (
            ("Connect", connect),
            ("Ask and follow", "Open Chat and describe your goal. Select a guide step to update the CAD cue."),
            ("Check your model", "Open a supported sketch in edit mode, state the relationship you want to keep and "
             "select Check now in Diagnostic brain."),
        ):
            card(layout, title).addWidget(label(body))
        layout.addWidget(button("Open tutorial", lambda: self.show_page("tutorial"), True), 0, QtCore.Qt.AlignLeft)
        layout.addStretch(1)

    def _tutorial(self):
        layout = self._page("tutorial", "Tutorial", "Learn the interface on your own CAD model.")
        flow = card(layout, "First question")
        self._tour_title = label(role="WorkspaceSection")
        self._tour_text = label()
        flow.addWidget(self._tour_title)
        flow.addWidget(self._tour_text)
        row = QtWidgets.QHBoxLayout()
        self._tour_back = button("Back", lambda: self._set_tour(self._tour_index - 1))
        self._tour_next = button("Next", lambda: self._set_tour(self._tour_index + 1))
        row.addWidget(self._tour_back)
        row.addWidget(self._tour_next)
        row.addStretch(1)
        row.addWidget(button("Try an example question", self._example, True))
        flow.addLayout(row)
        self._set_tour(0)
        layout.addStretch(1)

    def _support(self):
        contact = self._page("contact", "Contact us", "Send feedback or report an issue to the APEX-GUI project team.")
        issue = card(contact, "Project support")
        issue.addWidget(label("Include your APEX version, operating system, CAD version, and the steps that led to the issue. Remove private model details before sharing."))
        issue.addWidget(button("Open GitHub Issues", lambda: self._open_url(REPO + "/issues"), True), 0, QtCore.Qt.AlignLeft)
        issue.addWidget(button("Copy support details", self._copy_support), 0, QtCore.Qt.AlignLeft)
        self._support_feedback = label(role="WorkspaceMuted")
        issue.addWidget(self._support_feedback)
        contact.addStretch(1)
        terms = self._page("terms", "Terms & conditions", "Usage information for this preview of APEX-GUI.")
        for title, text in (
            ("Review guidance before applying it",
             "APEX suggestions can be incomplete or incorrect. Check the suggested tools, dimensions, and results in CAD before applying changes."),
            ("Only share models you are allowed to use",
             "Obtain permission before opening someone else’s work with a connected adapter or sharing a model, transcript, or session export."),
            ("Local desktop data",
             "This desktop app uses a local connection for CAD data and Ollama requests. The current conversation is kept in memory unless you export it. Preferences are saved on this computer."),
        ):
            card(terms, title).addWidget(label(text))
        terms.addStretch(1)

    def _copy_support(self):
        QtWidgets.QApplication.clipboard().setText(
            f"APEX-GUI preview\nOS: {platform.platform()}\n{self._host_status.text()}\n"
            "CAD version: \nSteps to reproduce: ")
        self._support_feedback.setText("Support details copied.")

    @staticmethod
    def _open_url(url):
        QtGui.QDesktopServices.openUrl(QtCore.QUrl(url))

    def _set_tour(self, index):
        self._tour_index = index
        title, description = TOUR[index]
        if self._host is None and index == 0:
            description = "Open a document in your CAD application, or ask a general question without a CAD connection."
        self._tour_title.setText(f"{index + 1} of {len(TOUR)} · {title}")
        self._tour_text.setText(description)
        self._tour_back.setEnabled(index > 0)
        self._tour_next.setEnabled(index < len(TOUR) - 1)

    def _example(self, question=FIRST_QUESTION):
        self.show_page("chat")
        self._question.setText(question)
        self._question.setFocus()

    def _send_guide(self, message):
        if not self._online:
            return False
        return self._on_guide(message) is not False

    def _send_diagnostic(self, message):
        if self._online:
            self._on_diagnostic(message)

    def _change_level(self, _index):
        self._send_guide({"action": "level", "level": self._level.currentData()})

    def set_connected(self, online):
        self._online = online
        self._set_connection("CAD · Connected" if online else "CAD · Disconnected", online)
        self._home_state.setText("APEX is connected to FreeCAD." if online else
                                 "Start APEX to connect this CAD session.")
        self._ask.setEnabled(online)
        self._diagnostic.setEnabled(online)
        if not online and self._voice is not None:
            self._voice.cancel()
        self._refresh()

    def set_desktop_status(self, running, cad_count, detail):
        self._online = running
        self._set_connection(f"CAD · {cad_count} connected" if cad_count else "CAD · Disconnected", bool(cad_count))
        self._home_state.setText(detail)
        self._ask.setEnabled(running)
        self._diagnostic.setEnabled(bool(cad_count))
        self._refresh()

    def _set_connection(self, text, online):
        self._host_status.setText(text)
        self._host_status.setProperty("online", "true" if online else "false")
        style = self._host_status.style()
        style.unpolish(self._host_status)
        style.polish(self._host_status)
        self._home_stats["adapter"].setText("Connected" if online else "Waiting for CAD")

    def update_session(self, view, status, scope, tool_note):
        self._model = view
        self._status = status
        self._active_scope = scope
        self._diagnostic.set_context(scope)
        self._diagnostic.set_intent(view.get("intent"))
        self._hint.show_hint(view.get("hint"), view.get("message"))
        self.show_tool_hint(tool_note)
        self._refresh()

    def show_tool_hint(self, text):
        self._tool_note.setText(text)
        self._tool_note.setVisible(bool(text))

    def _refresh(self):
        state = self._model.get("chat") or {}
        active = state.get("active")
        status = getattr(self, "_status", {})
        scope = getattr(self, "_active_scope", None) or {}
        scope_text = " / ".join(p for p in (scope.get("document"), scope.get("sketch")) if p)
        self._scope.setText(scope_text or "Open a sketch in edit mode to check it.")
        rendered = chatview.render(state, link_color="#a9ceff", workspace=True)
        if rendered != self._last_chat_html:
            self._last_chat_html = rendered
            self._transcript.setHtml(rendered)
            scroll = self._transcript.verticalScrollBar()
            scroll.setValue(scroll.maximum())
        self._chat_status.setText(status_text(status))
        turns = state.get("turns", [])
        self._clear.setEnabled(self._online and bool(turns))
        self._refresh_steps(state, active, status)
        current = chatview.current_step(state)
        self._home_step.setText("\n".join(current) if current else "Ask a question to start a step-by-step guide.")
        self._resume.setText("Resume guide" if current else "Ask a question")
        self._resume_route = "guide" if current else "chat"
        finding = (self._model.get("hint") or {}).get("title", "")
        self._home_scope.setText(
            "\n".join(text for text in (scope_text, finding) if text) or
            "Open a sketch in edit mode to see checks for the current model.")
        question_count = sum(1 for turn in turns if turn.get("role") == "user")
        plan_count = sum(1 for turn in turns if turn.get("kind") == "plan")
        self._metrics.setText(f"Questions: {question_count}\nGuide plans: {plan_count}")
        self._home_stats["question"].setText(str(question_count))
        self._home_stats["plan"].setText(str(plan_count))
        self._export.setEnabled(bool(turns))
        activity = [t.get("text") if t.get("role") == "user" else t.get("title") for t in reversed(turns)]
        recent = [item for item in activity if item][:3]
        self._activity.setText("\n".join("•  " + item[:260] for item in recent) or
                               "Questions and guide plans from this session will appear here.")
        self._session_context.setText(scope_text or "No sketch is active.")
        self._backend.setText(state.get("backend") or "No guide backend reported.")
        level = self._level.findData(state.get("level"))
        if level >= 0:
            old = self._level.blockSignals(True)
            self._level.setCurrentIndex(level)
            self._level.blockSignals(old)
        self._level.setEnabled(self._online and bool(state.get("enabled")))
        available = self._voice is not None and self._voice.available
        self._voice_button.setEnabled(self._online and available and self._voice_runtime_ready)
        if not available:
            detail = MISSING if platform.system() == "Linux" and self._voice is not None else (
                "Microphone capture is unavailable in this build.")
            self._voice_status.setText(detail)
        elif not self._voice_runtime_ready:
            self._voice_status.setText("Set up local speech recognition in Settings → Voice & shortcuts.")
        elif not self._online:
            self._voice_status.setText("Connect to APEX to record a question.")
        elif status.get("state") in ("transcribing", "thinking", "error"):
            self._voice_status.setText(status_text(status))
        elif self._voice_status.text().startswith(("Connect", "Transcribing", "Thinking", "Sending", "Set up")):
            self._voice_status.clear()

    def _refresh_steps(self, state, active, status):
        turn = next((t for t in state.get("turns", []) if active and t.get("id") == active["turn"]), {})
        steps = [item.get("instruction", "") for item in turn.get("steps", [])]
        current_index = active["index"] if active else -1
        keys = [(turn.get("id"), i, instruction, current_index) for i, instruction in enumerate(steps)]
        if keys != self._step_keys:
            self._step_keys = keys
            self._steps.clear()
            for i, instruction in enumerate(steps):
                marker = "✓" if i < current_index else "▸" if i == current_index else "○"
                self._steps.addItem(f"{marker}   {i + 1}. {instruction}")
        step = chatview.current_step(state)
        self._step_label.setText("\n".join(step) if step else "Ask a question in Chat to start a guide.")
        can_step = self._online and step is not None
        self._steps.setEnabled(can_step)
        self._steps_title.setText(f"Guide steps · {len(steps)}" if steps else "Guide steps")
        if step:
            if self._steps.currentRow() != active["index"]:
                self._steps.setCurrentRow(active["index"])
            self._progress.setRange(0, active["total"])
            self._progress.setValue(active["index"] + 1)
        self._progress.setVisible(step is not None)
        self._back.setEnabled(can_step and active["index"] > 0)
        self._next.setEnabled(can_step)
        self._jump.setEnabled(can_step)
        self._stop.setEnabled(self._online and (bool(active) or status.get("state") in ("thinking", "transcribing")))
