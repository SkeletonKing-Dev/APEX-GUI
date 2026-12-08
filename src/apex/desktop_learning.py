"""Desktop pages for saved conversations and the CAD learning path."""
import sqlite3

from cangi_freecad import chatview
from cangi_freecad.qt import QtCore, QtGui, QtWidgets
from cangi_freecad.workspace import button, label

from .learning import BY_ID, SKILLS, STAGES, SkillProgress


class HistoryPage(QtWidgets.QWidget):
    def __init__(self, history, reopen, delete):
        super().__init__()
        self.history, self.reopen, self.delete = history, reopen, delete
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.search = QtWidgets.QLineEdit()
        self.search.setPlaceholderText("Search saved questions and guides")
        self.search.setAccessibleName("Search chat history")
        layout.addWidget(self.search)
        split = QtWidgets.QSplitter(QtCore.Qt.Horizontal)
        self.list = QtWidgets.QListWidget()
        self.list.setAccessibleName("Saved conversations")
        self.list.setMinimumWidth(145)
        self.preview = QtWidgets.QTextBrowser()
        self.preview.setAccessibleName("Saved conversation preview")
        self.preview.setOpenLinks(False)
        self.preview.setMinimumWidth(190)
        split.addWidget(self.list)
        split.addWidget(self.preview)
        split.setSizes([225, 540])
        split.setMinimumHeight(300)
        layout.addWidget(split)
        actions = QtWidgets.QHBoxLayout()
        self.open_button = button("Open in Chat", self.open_current, True)
        self.delete_button = button("Delete conversation", self.delete_current)
        actions.addWidget(self.open_button)
        actions.addWidget(self.delete_button)
        actions.addStretch()
        layout.addLayout(actions)
        self.message = label(role="WorkspaceMuted")
        layout.addWidget(self.message)
        self.search.textChanged.connect(self.reload)
        self.list.currentItemChanged.connect(self.show_selected)
        self.list.itemActivated.connect(lambda _: self.open_current())
        self.reload()

    def selected(self):
        current = self.list.currentItem()
        return current.data(QtCore.Qt.UserRole) if current else None

    def reload(self):
        selected = self.selected()
        self.list.clear()
        if not self.history:
            self.message.setText("Local chat storage is unavailable.")
            self.show_selected()
            return
        try:
            rows = self.history.conversations(self.search.text())
        except sqlite3.Error:
            self.message.setText("Could not read local chat history.")
            self.show_selected()
            return
        self.message.setText("")
        for key, title, updated in rows:
            item = QtWidgets.QListWidgetItem(f"{title}\n{updated[:16]}")
            item.setData(QtCore.Qt.UserRole, key)
            item.setToolTip(title)
            self.list.addItem(item)
            if key == selected:
                self.list.setCurrentItem(item)
        if self.list.currentItem() is None and rows:
            self.list.setCurrentRow(0)
        elif not rows:
            self.show_selected()

    def show_selected(self, *_):
        selected = self.selected()
        self.open_button.setEnabled(selected is not None)
        self.delete_button.setEnabled(selected is not None)
        if selected is None:
            self.preview.setPlainText("No conversations match." if self.search.text() else "Saved chats will appear here.")
            return
        try:
            turns = self.history.turns(selected)
        except sqlite3.Error:
            self.preview.setPlainText("Could not open this conversation.")
            return
        self.preview.setHtml(chatview.render({"turns": turns}, link_color="#145dbd", workspace=True))

    def open_current(self):
        key = self.selected()
        if key is not None:
            self.reopen(key)

    def delete_current(self):
        key = self.selected()
        if key is None:
            return
        choice = QtWidgets.QMessageBox.question(self, "Delete saved conversation?", "This removes the chat from this device.")
        if choice == QtWidgets.QMessageBox.Yes:
            self.delete(key)


class SkillMap(QtWidgets.QWidget):
    """Three stages with prerequisite lines behind accessible skill buttons."""

    def __init__(self, choose):
        super().__init__()
        grid = QtWidgets.QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(22)
        grid.setVerticalSpacing(18)
        self.nodes = {}
        for index, title in enumerate(STAGES):
            grid.addWidget(label(title, "WorkspaceSection"), 0, index)
            grid.setColumnStretch(index, 1)
        for skill in SKILLS:
            node = button(skill.title, lambda key=skill.id: choose(key))
            node.setObjectName("SkillNode")
            node.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Fixed)
            node.setMinimumHeight(60)
            grid.addWidget(node, skill.row + 1, skill.stage)
            self.nodes[skill.id] = node

    def update_status(self, progress, selection):
        for skill in SKILLS:
            node = self.nodes[skill.id]
            state = progress.status(skill.id)
            node.setText(f"{skill.title}\n{state}")
            node.setProperty("skillState", state)
            node.setProperty("skillSelected", "true" if skill.id == selection else "false")
            node.setToolTip(skill.outcome)
            node.style().unpolish(node)
            node.style().polish(node)
        self.update()

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.Antialiasing)
        for skill in SKILLS:
            destination = self.nodes[skill.id].geometry()
            for prerequisite in skill.requires:
                source = self.nodes[prerequisite].geometry()
                color = "#397e73" if self.nodes[prerequisite].property("skillState") == "Complete" else "#a6bfc5"
                painter.setPen(QtGui.QPen(QtGui.QColor(color), 1.3))
                if BY_ID[prerequisite].stage == skill.stage:
                    painter.drawLine(source.center().x(), source.bottom(), destination.center().x(), destination.top())
                else:
                    x = destination.left() - 11
                    start, end = source.center().y(), destination.center().y()
                    painter.drawLine(source.right(), start, x, start)
                    painter.drawLine(x, start, x, end)
                    painter.drawLine(x, end, destination.left(), end)


class SkillsPage(QtWidgets.QWidget):
    def __init__(self, preferences, ask):
        super().__init__()
        self.preferences = preferences
        self.ask = ask
        self.progress = SkillProgress(preferences.value("learning/completed", [], type=list))
        self.selected = "workspace"
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(13)
        self.summary = label(role="WorkspaceSection")
        layout.addWidget(self.summary)
        self.map = SkillMap(self.select)
        layout.addWidget(self.map)
        self.title = label(role="WorkspaceTitle")
        self.outcome = label(role="WorkspaceMuted")
        self.prerequisites = label(role="WorkspaceMuted")
        for widget in (self.title, self.outcome, self.prerequisites):
            layout.addWidget(widget)
        self.checkboxes = []
        self.instructions = []
        self.hints = []
        for index in range(max(len(skill.tasks) for skill in SKILLS)):
            task = QtWidgets.QCheckBox()
            task.toggled.connect(lambda checked, i=index: self.toggle(i, checked))
            instructions = label(role="WorkspaceMuted")
            hint = button("Ask APEX for a hint", lambda i=index: self.ask_for_task(i))
            layout.addWidget(task)
            layout.addWidget(instructions)
            layout.addWidget(hint, 0, QtCore.Qt.AlignLeft)
            self.checkboxes.append(task)
            self.instructions.append(instructions)
            self.hints.append(hint)
        layout.addWidget(label("Mark a task complete after you can reproduce its result in CAD.", "WorkspaceMuted"))
        self.select(next((skill.id for skill in SKILLS if self.progress.status(skill.id) in ("In progress", "Available")),
                         "capstone"))

    def select(self, skill_id):
        self.selected = skill_id
        skill = BY_ID[skill_id]
        state = self.progress.status(skill_id)
        self.title.setText(skill.title)
        self.outcome.setText(skill.outcome)
        needs = [BY_ID[key].title for key in skill.requires if self.progress.status(key) != "Complete"]
        requirements = (f"Unlock by completing {', '.join(needs)}." if needs else
                        f"{self.progress.count(skill_id)}/{len(skill.tasks)} tasks complete")
        self.prerequisites.setText(requirements)
        complete = sum(self.progress.status(node.id) == "Complete" for node in SKILLS)
        self.summary.setText(f"{complete} of {len(SKILLS)} skills complete")
        self.map.update_status(self.progress, skill_id)
        for index, task in enumerate(skill.tasks):
            box = self.checkboxes[index]
            box.setText(task.title)
            box.setEnabled(state != "Locked")
            with QtCore.QSignalBlocker(box):
                box.setChecked(f"{skill_id}/{index}" in self.progress.completed)
            self.instructions[index].setText(f"{task.action}\nCheck your work: {task.check}")
            self.hints[index].setEnabled(state != "Locked")

    def toggle(self, index, checked):
        if self.progress.set_task(self.selected, index, checked):
            self.preferences.setValue("learning/completed", sorted(self.progress.completed))
            self.preferences.sync()
        self.select(self.selected)

    def ask_for_task(self, index):
        skill = BY_ID[self.selected]
        task = skill.tasks[index]
        self.ask(f"I am practising {skill.title}. My task is: {task.action} Give me a short hint for the next step in CAD.")
