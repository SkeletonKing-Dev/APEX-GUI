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
from .workspace_visuals import PlateIllustration, brand_pixmap


# Drafting colors sampled from the project poster's grid, section panels and CAD inset.
ACCENTS = {
    "Blue": ("#1b6ee5", "#145dbd", "#eaf2ff"),
    "Mint": ("#0e7168", "#0b665e", "#e5f3ef"),
    "Amber": ("#a75d10", "#854706", "#fff2df"),
}

THEME = """
QWidget#ApexWorkspace, QWidget#WorkspacePage { background: #f9fbfe; color: #10302e; }
QWidget#ApexWorkspace QWidget { color: #10302e; font-size: 10pt; }
QFrame#WorkspaceSidebar, QWidget#WorkspaceNavBody, QScrollArea#WorkspaceNavScroll { background: #0b3b46; }
QScrollArea#WorkspaceNavScroll { border: none; }
QScrollArea#WorkspaceNavScroll QScrollBar:vertical { background: #0b3b46; width: 6px; }
QFrame#WorkspaceHeader { background: #ffffff; border-bottom: 1px solid #dce5e9; }
QFrame#WorkspaceCard { border-top: 1px solid #d6e2e6; }
QFrame#WorkspaceActivity { border-top: 1px solid #d6e2e6; }
QFrame#WorkspaceMetricCell { border-left: 1px solid #d6e2e6; }
QFrame#WorkspaceHero { border-bottom: 1px solid #d6e2e6; }
QFrame#ApexCard { background: #eef4f6; }
QFrame#ApexHint { background: #e6f2f6; border-left: 3px solid @ACCENT@; }
QFrame#ApexHint[status="violated"] { background: #fff0ee; border-left-color: #ae3226; }
QFrame#ApexHint[status="possible_violation"] { background: #fff3de; border-left-color: #a75d10; }
QWidget#ApexWorkspace QLabel#WorkspaceBrand { color: #ffffff; font-size: 14pt; font-weight: 700; }
QWidget#ApexWorkspace QLabel#WorkspaceMetric { color: #0b3b46; font-size: 19pt; font-weight: 700; }
QWidget#ApexWorkspace QLabel#WorkspaceHeroTitle { color: #0b3b46; font-size: 30pt; font-weight: 700; }
QWidget#ApexWorkspace QLabel#WorkspaceNavGroup { color: #a7ced0; font-size: 9pt; font-weight: 650; padding-left: 9px; }
QWidget#ApexWorkspace QLabel#WorkspaceConnection { color: #586a73; padding: 3px 6px; }
QWidget#ApexWorkspace QLabel#WorkspaceConnection[online="true"] { color: #0e5753; }
QWidget#ApexWorkspace QLabel#WorkspaceTitle { color: #0b3b46; font-size: 24pt; font-weight: 700; }
QWidget#ApexWorkspace QLabel#WorkspaceSection, QWidget#ApexWorkspace QLabel#ApexSection,
QWidget#ApexWorkspace QLabel#ApexHintTitle { color: #0b3b46; font-size: 11pt; font-weight: 700; }
QWidget#ApexWorkspace QLabel#WorkspaceMuted, QWidget#ApexWorkspace QLabel#ApexMuted,
QWidget#ApexWorkspace QLabel#ApexHeadline { color: #4d646c; }
QWidget#ApexWorkspace QPushButton {
    background: transparent; border: 1px solid transparent; border-radius: 2px;
    color: @ACCENT_TEXT@; font-weight: 600; padding: 7px 10px;
}
QWidget#ApexWorkspace QPushButton:hover { background: @ACCENT_TINT@; }
QWidget#ApexWorkspace QPushButton:focus { border-color: @ACCENT@; }
QWidget#ApexWorkspace QPushButton:disabled { color: #667b82; background: transparent; border-color: transparent; }
QWidget#ApexWorkspace QPushButton#WorkspacePrimary { background: #0b3b46; color: #ffffff; border-color: #0b3b46; padding: 7px 14px; }
QWidget#ApexWorkspace QPushButton#WorkspacePrimary:hover { background: #0e5753; border-color: #0e5753; }
QWidget#ApexWorkspace QPushButton#WorkspacePrimary:focus { border-color: #76b7ff; }
QWidget#ApexWorkspace QPushButton#WorkspacePrimary:disabled { background: #dfe8eb; color: #455c65; border-color: #dfe8eb; }
QFrame#WorkspaceSidebar QPushButton#WorkspaceNav {
    color: #d5ece8; font-weight: 500; text-align: left; border: none; border-left: 3px solid transparent;
    border-radius: 0; padding: 8px 9px;
}
QFrame#WorkspaceSidebar QPushButton#WorkspaceNav:hover { background: #194b56; color: #ffffff; }
QFrame#WorkspaceSidebar QPushButton#WorkspaceNav:focus { border-bottom: 1px solid #93c7ff; }
QFrame#WorkspaceSidebar QPushButton#WorkspaceNav:checked {
    background: #1d525b; border-left-color: #56a4ff; color: #ffffff; font-weight: 700;
}
QFrame#WorkspaceSidebar QPushButton#WorkspaceBack {
    color: #d5ece8; text-align: left; border-top-color: #37616b;
}
QFrame#WorkspaceSidebar QPushButton#WorkspaceBack:hover { background: #194b56; color: #ffffff; }
QWidget#ApexWorkspace QTabWidget::pane { border: none; border-top: 1px solid #d6e2e6; }
QWidget#ApexWorkspace QTabBar::tab {
    background: transparent; color: #4d646c; padding: 9px 13px; border-bottom: 2px solid transparent;
}
QWidget#ApexWorkspace QTabBar::tab:hover { color: #0b3b46; background: #eef4f6; }
QWidget#ApexWorkspace QTabBar::tab:selected { border-bottom-color: @ACCENT@; color: @ACCENT_TEXT@; font-weight: 700; }
QWidget#ApexWorkspace QLineEdit, QWidget#ApexWorkspace QComboBox, QWidget#ApexWorkspace QSpinBox,
QWidget#ApexWorkspace QDoubleSpinBox {
    background: #ffffff; border: 1px solid #b9cbd0; border-radius: 2px; padding: 6px 8px;
    selection-background-color: @ACCENT_TEXT@; selection-color: #ffffff;
}
QWidget#ApexWorkspace QLineEdit:focus, QWidget#ApexWorkspace QComboBox:focus,
QWidget#ApexWorkspace QSpinBox:focus, QWidget#ApexWorkspace QDoubleSpinBox:focus { border-color: @ACCENT@; }
QWidget#ApexWorkspace QComboBox QAbstractItemView {
    background: #ffffff; color: #10302e; selection-background-color: @ACCENT_TEXT@; selection-color: #ffffff;
}
QWidget#ApexWorkspace QTextBrowser {
    background: #ffffff; border: none; border-top: 1px solid #d6e2e6; border-bottom: 1px solid #d6e2e6;
    padding: 5px 14px; selection-background-color: @ACCENT_TEXT@; selection-color: #ffffff;
}
QWidget#ApexWorkspace QListWidget { background: #ffffff; border: none; border-top: 1px solid #d6e2e6; outline: none; }
QWidget#ApexWorkspace QListWidget::item { padding: 8px 10px; border-bottom: 1px solid #e3ebef; }
QWidget#ApexWorkspace QListWidget::item:selected { background: @ACCENT_TINT@; color: #10302e; border-left: 3px solid @ACCENT@; }
QWidget#ApexWorkspace QListWidget:focus { border-top-color: @ACCENT@; }
QWidget#ApexWorkspace QProgressBar { background: #dce8ec; border: none; min-height: 4px; max-height: 4px; }
QWidget#ApexWorkspace QProgressBar::chunk { background: @ACCENT@; }
QWidget#ApexWorkspace QPushButton#SkillNode {
    background: #ffffff; border: 1px solid #b9cbd0; color: #0b3b46; padding: 7px 5px;
}
QWidget#ApexWorkspace QPushButton#SkillNode[skillState="Locked"] { background: #edf2f5; color: #526975; }
QWidget#ApexWorkspace QPushButton#SkillNode[skillState="Complete"] { background: #e5f3ef; color: #0b665e; }
QWidget#ApexWorkspace QPushButton#SkillNode[skillState="In progress"] { background: #fff2df; }
QWidget#ApexWorkspace QPushButton#SkillNode:hover { border-color: @ACCENT_TEXT@; }
QWidget#ApexWorkspace QPushButton#SkillNode[skillSelected="true"] { border: 2px solid @ACCENT_TEXT@; }
QWidget#ApexWorkspace QPushButton#SkillNode:focus { border-bottom: 3px solid @ACCENT_TEXT@; }
QWidget#ApexWorkspace QScrollBar:vertical { background: #f9fbfe; width: 10px; }
QWidget#ApexWorkspace QScrollBar::handle:vertical { background: #abbfc5; min-height: 24px; }
QWidget#ApexWorkspace QScrollBar::add-line:vertical, QWidget#ApexWorkspace QScrollBar::sub-line:vertical { height: 0; }
"""


def workspace_stylesheet(accent):
    primary, text, tint = ACCENTS.get(accent, ACCENTS["Blue"])
    return THEME.replace("@ACCENT@", primary).replace("@ACCENT_TEXT@", text).replace("@ACCENT_TINT@", tint)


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
    content.setContentsMargins(0, 14, 14, 13)
    if role in ("WorkspaceMetricCell", "WorkspaceMetricFirst"):
        content.setContentsMargins(18 if role == "WorkspaceMetricCell" else 0, 5, 8, 5)
    content.setSpacing(8)
    content.addWidget(label(title, "WorkspaceSection"))
    layout.addWidget(frame)
    return content


class WorkspaceWindow(QtWidgets.QMainWindow):
    """Larger view of the same guide conversation and scoped diagnostic state as the CAD dock."""

    def __init__(self, host, on_guide, on_diagnostic, on_voice=None, desktop_settings=None,
                 desktop_pages=(), on_new_conversation=None, chat_history=None):
        super().__init__(host)
        self.setWindowFlag(QtCore.Qt.Window, True)
        self.setWindowTitle("APEX-GUI Workspace")
        self.resize(1160, 760)
        self.setMinimumSize(740, 520)
        self._host = host
        self._on_guide = on_guide
        self._on_diagnostic = on_diagnostic
        self._on_new_conversation = on_new_conversation
        self._chat_history = chat_history
        self._routes = dict(PAGES)
        self._routes.update((key, title) for key, title, _, _ in desktop_pages)
        self._online = False
        self._tour_index = 0
        self._step_keys = []
        self._model = {}
        self._last_chat_html = None
        self._voice = None
        self._voice_runtime_ready = True

        root = QtWidgets.QWidget()
        root.setObjectName("ApexWorkspace")
        self._accent = "Blue"
        root.setStyleSheet(workspace_stylesheet(self._accent))
        self.setCentralWidget(root)
        shell = QtWidgets.QHBoxLayout(root)
        shell.setContentsMargins(0, 0, 0, 0)
        shell.setSpacing(0)
        sidebar = QtWidgets.QFrame()
        sidebar.setObjectName("WorkspaceSidebar")
        sidebar.setFixedWidth(198)
        nav_scroll = QtWidgets.QScrollArea()
        nav_scroll.setObjectName("WorkspaceNavScroll")
        nav_scroll.setWidgetResizable(True)
        nav_scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        nav_body = QtWidgets.QWidget()
        nav_body.setObjectName("WorkspaceNavBody")
        nav_scroll.setWidget(nav_body)
        sidebar_layout = QtWidgets.QVBoxLayout(sidebar)
        sidebar_layout.setContentsMargins(0, 0, 0, 0)
        sidebar_layout.addWidget(nav_scroll)
        nav = QtWidgets.QVBoxLayout(nav_body)
        nav.setContentsMargins(12, 15, 12, 14)
        nav.setSpacing(5)
        brand = QtWidgets.QHBoxLayout()
        brand.setSpacing(9)
        mark = QtWidgets.QLabel()
        mark.setPixmap(brand_pixmap(34))
        mark.setFixedSize(34, 34)
        brand.addWidget(mark)
        brand.addWidget(label("APEX-GUI", "WorkspaceBrand"), 1)
        nav.addLayout(brand)
        nav.addSpacing(15)
        self._nav = {}
        group = QtWidgets.QButtonGroup(self)
        route_order = [key for key, _ in PAGES]
        if "skills" in self._routes:
            route_order.insert(route_order.index("diagnostics") + 1, "skills")
        if "profile" in self._routes:
            route_order.insert(route_order.index("settings") + 1, "profile")
        for key in route_order:
            name = self._routes[key]
            if key in {"home", "settings", "help"}:
                if key != "home":
                    nav.addSpacing(8)
                group_title = {"home": "WORKSPACE", "settings": "PREFERENCES", "help": "SUPPORT"}[key]
                nav.addWidget(label(group_title, "WorkspaceNavGroup"))
            visible_name = name.replace("&", "&&")
            icon = ICONS.get(key, "◉" if key == "profile" else "⌘")
            item = button(f"{icon}   {visible_name}", lambda route=key: self.show_page(route))
            item.setObjectName("WorkspaceNav")
            item.setAccessibleName(name)
            item.setCheckable(True)
            group.addButton(item)
            nav.addWidget(item)
            self._nav[key] = item
        nav.addStretch(1)
        if host is not None:
            back = button("Back to CAD", self.return_to_cad)
            back.setObjectName("WorkspaceBack")
            nav.addWidget(back)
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
        indicator = label("○", "WorkspaceConnection")
        indicator.setAccessibleName("CAD connection indicator")
        self._connection_indicator = indicator
        self._host_status = label("CAD · Disconnected", "WorkspaceConnection")
        self._host_status.setWordWrap(False)
        header_content.addWidget(self._header, 1)
        connection = QtWidgets.QHBoxLayout()
        connection.setSpacing(0)
        connection.addWidget(indicator)
        connection.addWidget(self._host_status)
        header_content.addLayout(connection)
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
        for key, title, description, widget in desktop_pages:
            page = self._page(key, title, description)
            page.addWidget(widget)
            page.addStretch(1)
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
        layout.setContentsMargins(30, 24, 30, 24)
        layout.setSpacing(15)
        if title:
            layout.addWidget(label(title, "WorkspaceTitle"))
        if blurb:
            layout.addWidget(label(blurb, "WorkspaceMuted"))
        scroll.setWidget(body)
        self._stack.addWidget(scroll)
        self._pages[key] = scroll
        return layout

    def current_page(self):
        return next((key for key, page in self._pages.items() if page is self._stack.currentWidget()), None)

    def show_page(self, key):
        if self._voice is not None and self._stack.currentWidget() is self._pages["voice"] and key != "voice":
            self._voice.cancel()
        self._nav[key].setChecked(True)
        self._stack.setCurrentWidget(self._pages[key])
        self._header.setText(self._routes[key])
        if key == "voice" and self._host is not None:
            self.set_voice_shortcut(read_shortcut())

    def _page_picker(self):
        keys = list(self._nav)
        names = [self._routes[key] for key in keys]
        current = next(index for index, key in enumerate(keys) if self._pages[key] is self._stack.currentWidget())
        selection, accepted = QtWidgets.QInputDialog.getItem(self, "Go to page", "Page", names, current, False)
        if accepted:
            self.show_page(keys[names.index(selection)])

    def return_to_cad(self):
        self.hide()
        self._host.show()
        self._host.activateWindow()

    def hideEvent(self, event):
        if self._voice is not None:
            self._voice.cancel()
        super().hideEvent(event)

    def resizeEvent(self, event):
        if hasattr(self, "_illustration"):
            self._illustration.setVisible(event.size().width() >= 920)
        super().resizeEvent(event)

    def _home(self):
        layout = self._page("home", "")
        hero = QtWidgets.QFrame()
        hero.setObjectName("WorkspaceHero")
        hero_row = QtWidgets.QHBoxLayout(hero)
        hero_row.setContentsMargins(0, 8, 0, 22)
        hero_row.setSpacing(24)
        intro = QtWidgets.QVBoxLayout()
        intro.setSpacing(12)
        title = label("CAD workspace", "WorkspaceHeroTitle")
        title.setWordWrap(False)
        intro.addWidget(title)
        self._profile_greeting = label(role="WorkspaceSection")
        self._profile_greeting.hide()
        intro.addWidget(self._profile_greeting)
        intro.addWidget(label("Ask about your model, work through a CAD operation, or check a sketch before you edit it."))
        self._home_state = label(role="WorkspaceMuted")
        intro.addWidget(self._home_state)
        actions = QtWidgets.QHBoxLayout()
        actions.addWidget(button("Ask APEX", lambda: self.show_page("chat"), True))
        if "skills" in self._routes:
            actions.addWidget(button("Skill tree", lambda: self.show_page("skills")))
        else:
            actions.addWidget(button("Start tutorial", lambda: self.show_page("tutorial")))
        actions.addStretch(1)
        intro.addLayout(actions)
        hero_row.addLayout(intro, 5)
        self._illustration = PlateIllustration()
        self._illustration.setVisible(self.width() >= 920)
        hero_row.addWidget(self._illustration, 4)
        layout.addWidget(hero)

        tiles = QtWidgets.QHBoxLayout()
        self._home_stats = {}
        for key, title in (("adapter", "CAD connection"), ("question", "Questions"), ("plan", "Guide plans")):
            tile = card(tiles, title, role="WorkspaceMetricCell" if key != "adapter" else "WorkspaceMetricFirst")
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

        activity = card(layout, "Recent activity", role="WorkspaceActivity")
        self._activity_card = activity.parentWidget()
        self._activity = label(role="WorkspaceMuted")
        activity.addWidget(self._activity)
        layout.addStretch(1)

    def set_profile_name(self, display_name):
        self._profile_greeting.setVisible(bool(display_name))
        self._profile_greeting.setText(f"Welcome, {display_name}" if display_name else "")

    def set_appearance(self, accent, show_activity=True):
        self._accent = accent
        self.centralWidget().setStyleSheet(workspace_stylesheet(accent))
        self._activity_card.setVisible(show_activity)
        self._refresh()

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
        if self._on_new_conversation:
            conversation = QtWidgets.QHBoxLayout()
            conversation.addWidget(button("New chat", self._on_new_conversation))
            conversation.addStretch(1)
            self._history_toggle = QtWidgets.QPushButton("Show history")
            self._history_toggle.setCheckable(True)
            self._history_toggle.toggled.connect(self.set_history_visible)
            conversation.addWidget(self._history_toggle)
            layout.addLayout(conversation)
        chat_body = QtWidgets.QWidget()
        chat_layout = QtWidgets.QVBoxLayout(chat_body)
        chat_layout.setContentsMargins(0, 0, 0, 0)
        if self._chat_history is not None:
            split = QtWidgets.QSplitter(QtCore.Qt.Horizontal)
            split.setChildrenCollapsible(False)
            split.addWidget(self._chat_history)
            split.addWidget(chat_body)
            split.setSizes([225, 560])
            split.setStretchFactor(1, 1)
            layout.addWidget(split, 1)
            self._chat_history.hide()
        else:
            layout.addWidget(chat_body, 1)

        self._transcript = QtWidgets.QTextBrowser()
        self._transcript.setOpenLinks(False)
        self._transcript.setMinimumHeight(150)
        self._transcript.setAccessibleName("Guide conversation")
        self._transcript.anchorClicked.connect(self._chat_link)
        chat_layout.addWidget(self._transcript, 1)
        self._chat_status = label(role="WorkspaceMuted")
        chat_layout.addWidget(self._chat_status)
        row = QtWidgets.QHBoxLayout()
        self._question = QtWidgets.QLineEdit()
        self._question.setPlaceholderText("Ask about a CAD operation")
        self._question.setAccessibleName("CAD question")
        self._question.returnPressed.connect(self._submit)
        self._ask = button("Ask", self._submit, True)
        self._clear = button("Clear chat", self._clear_chat)
        self._chat_voice = QtWidgets.QPushButton("Hold to Ask")   # wired to the microphone in _voice_page
        self._chat_voice.setAccessibleName("Hold to ask by voice")
        self._chat_voice.setToolTip("Hold while you speak, release to ask. Transcribed on this computer.")
        row.addWidget(self._question, 1)
        row.addWidget(self._ask)
        row.addWidget(self._chat_voice)
        row.addWidget(self._clear)
        chat_layout.addLayout(row)
        self._composer = row

    def add_composer_widget(self, widget):
        """Put a widget at the start of the ask row (the desktop app's CAD app selector)."""
        self._composer.insertWidget(0, widget)

    def set_history_visible(self, visible):
        if self._chat_history is not None:
            self._chat_history.setVisible(visible)
            self._history_toggle.setChecked(visible)
            self._history_toggle.setText("Hide history" if visible else "Show history")

    def _clear_chat(self):
        detail = ("This deletes the current conversation from local history and clears its guide."
                  if self._on_new_conversation else "This also clears the active guide in the CAD dock.")
        choice = QtWidgets.QMessageBox.question(self, "Clear the current chat?", detail)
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
        self._steps.currentRowChanged.connect(self._refresh_step_jump)
        for control in (self._back, self._next, self._jump, self._stop):
            row.addWidget(control)
        row.addStretch(1)
        if self._host is not None:
            row.addWidget(button("View in CAD", self.return_to_cad))
        layout.addLayout(row)

    def _can_jump(self, index):
        active = (self._model.get("chat") or {}).get("active")
        return bool(self._online and active and 0 <= index <= active.get("furthest", active["total"] - 1))

    def _refresh_step_jump(self, index):
        self._jump.setEnabled(self._can_jump(index))

    def _select_step(self, index):
        if self._can_jump(index):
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
            self._voice = Microphone(self, on_voice, self._show_voice_status)
            for control in (self._voice_button, self._chat_voice):
                control.pressed.connect(self._voice.press)
                control.released.connect(self._voice.release)
        else:
            self._chat_voice.hide()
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

    def _show_voice_status(self, text):
        """Microphone messages, on the Voice page and under the chat."""
        self._voice_status.setText(text)
        self._chat_status.setText(text)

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

    def _watch_tutorial(self, title, path):
        from .tutorial_video import TutorialVideoDialog
        dialog = TutorialVideoDialog(title, path, self)
        dialog.exec_()

    def _help(self):
        layout = self._page("help", "How to use APEX-GUI")
        connect = ("Open your CAD application with its APEX adapter enabled. Configure the local model in Settings."
                   if self._host is None else "Start the APEX core with apex run. Add --guide local for a configured "
                   "local guide or --guide for a configured hosted model.")
        from .tutorial_video import TUTORIALS, VIDEO_DIR
        layout.addWidget(label(connect))
        for key, title, description in TUTORIALS:
            if self._host is not None and key in {"history", "skills", "profile"}:
                continue
            clip = VIDEO_DIR / f"{key}.gif"
            section = card(layout, title)
            section.addWidget(label(description))
            if clip.is_file():
                section.addWidget(button("Watch recording", lambda title=title, clip=clip:
                                         self._watch_tutorial(title, clip)), 0, QtCore.Qt.AlignLeft)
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
        local_data = ("The desktop app uses a local connection for CAD data and model requests and saves chat history, "
                      "practice progress and preferences on this computer." if self._on_new_conversation else
                      "This workspace displays the conversation from the connected APEX service.")
        for title, text in (
            ("Review guidance before applying it",
             "APEX suggestions can be incomplete or incorrect. Check the suggested tools, dimensions, and results in CAD before applying changes."),
            ("Only share models you are allowed to use",
             "Obtain permission before opening someone else’s work with a connected adapter or sharing a model, transcript, or session export."),
            ("Local workspace data", local_data),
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

    def show_question(self, question):
        self.show_page("chat")
        self._question.setText(question)
        self._question.setFocus()

    def _example(self, question=FIRST_QUESTION):
        self.show_question(question)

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
        self._connection_indicator.setText("●" if online else "○")
        for status in (self._host_status, self._connection_indicator):
            status.setProperty("online", "true" if online else "false")
            style = status.style()
            style.unpolish(status)
            style.polish(status)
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
        _, accent_text, accent_tint = ACCENTS.get(self._accent, ACCENTS["Blue"])
        rendered = chatview.render(state, link_color=accent_text, workspace=True, question_background=accent_tint)
        if rendered != self._last_chat_html:
            self._last_chat_html = rendered
            self._transcript.setHtml(rendered)
            scroll = self._transcript.verticalScrollBar()
            scroll.setValue(scroll.maximum())
        if self._voice is None or not self._voice.recording:     # keep "Listening…" while recording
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
        self._chat_voice.setEnabled(self._voice_button.isEnabled())
        if not available:
            detail = MISSING if self._voice is not None else "Microphone capture is unavailable in this build."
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
        lesson = bool(active and active.get("lesson"))
        self._next.setText("Finish" if lesson and active["index"] == active["total"] - 1 else "Next")
        self._refresh_step_jump(self._steps.currentRow())
        if lesson:
            self.show_tool_hint("Complete this step in FreeCAD, then choose Next or Finish in the APEX dock.")
        self._stop.setEnabled(self._online and (bool(active) or status.get("state") in ("thinking", "transcribing")))
