"""Desktop pages for saved conversations and the CAD learning path."""
import sqlite3

from cangi_freecad.qt import QtCore, QtGui, QtWidgets
from cangi_freecad.workspace import button, label

from .learning import BY_ID, SKILLS, STAGES, SkillProgress


class ChatHistoryPanel(QtWidgets.QWidget):
    def __init__(self, history, reopen, delete):
        super().__init__()
        self.history, self.reopen, self.delete = history, reopen, delete
        self.active = None
        self.setMinimumWidth(156)
        self.setMaximumWidth(300)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 3, 0)
        layout.addWidget(label("Chat history", "WorkspaceSection"))
        self.search = QtWidgets.QLineEdit()
        self.search.setPlaceholderText("Search chats")
        self.search.setAccessibleName("Search chat history")
        self.search.setMinimumWidth(110)
        layout.addWidget(self.search)
        self.list = QtWidgets.QListWidget()
        self.list.setWordWrap(True)
        self.list.setAccessibleName("Saved conversations")
        self.list.setMinimumHeight(100)
        layout.addWidget(self.list, 1)
        self.delete_button = button("Delete selected chat", self.delete_current)
        layout.addWidget(self.delete_button)
        self.message = label(role="WorkspaceMuted")
        layout.addWidget(self.message)
        self.search.textChanged.connect(self.reload)
        self.list.currentItemChanged.connect(lambda *_: self.delete_button.setEnabled(self.selected() is not None))
        self.list.itemClicked.connect(self.open_item)
        self.list.itemActivated.connect(self.open_item)
        self.reload()

    def selected(self):
        current = self.list.currentItem()
        return current.data(QtCore.Qt.UserRole) if current else None

    def reload(self):
        self.list.clear()
        self.delete_button.setEnabled(False)
        if not self.history:
            self.message.setText("Local chat storage is unavailable.")
            return
        try:
            rows = self.history.conversations(self.search.text())
        except sqlite3.Error:
            self.message.setText("Could not read local chat history.")
            return
        empty = "No conversations match." if self.search.text() else "Saved chats will appear here."
        self.message.setText("" if rows else empty)
        self.message.setVisible(True)
        for key, title, updated in rows:
            item = QtWidgets.QListWidgetItem(f"{title}\n{updated[:16]}")
            item.setData(QtCore.Qt.UserRole, key)
            item.setToolTip(title)
            self.list.addItem(item)
            if key == self.active:
                self.list.setCurrentItem(item)

    def open_item(self, item):
        self.reopen(item.data(QtCore.Qt.UserRole))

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
    def __init__(self, preferences, ask, start_lesson):
        super().__init__()
        self.preferences = preferences
        self.ask = ask
        self.start_lesson = start_lesson
        self.progress = SkillProgress(preferences.value("learning/completed", [], type=list))
        self.selected = "workspace"
        self.active_lesson = None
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
        row = QtWidgets.QHBoxLayout()
        self.start_button = button("Start learning", lambda: self.start_lesson(self.selected), True)
        row.addWidget(self.start_button)
        row.addWidget(label("Follow each step in the APEX dock in FreeCAD.", "WorkspaceMuted"), 1)
        layout.addLayout(row)
        self.lesson_message = label(role="WorkspaceMuted")
        layout.addWidget(self.lesson_message)
        self.task_labels = []
        self.instructions = []
        self.hints = []
        for index in range(max(len(skill.tasks) for skill in SKILLS)):
            task = label(role="WorkspaceSection")
            instructions = label(role="WorkspaceMuted")
            hint = button("Ask APEX for a hint", lambda i=index: self.ask_for_task(i))
            layout.addWidget(task)
            layout.addWidget(instructions)
            layout.addWidget(hint, 0, QtCore.Qt.AlignLeft)
            self.task_labels.append(task)
            self.instructions.append(instructions)
            self.hints.append(hint)
        layout.addWidget(label("Finish the lesson in the CAD guide to record these tasks as complete.", "WorkspaceMuted"))
        self.select(next((skill.id for skill in SKILLS if self.progress.status(skill.id) in ("In progress", "Available")),
                         "capstone"))

    def select(self, skill_id):
        self.selected = skill_id
        self.lesson_message.clear()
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
        self.start_button.setEnabled(state != "Locked")
        self.update_start_button()
        for index, task in enumerate(skill.tasks):
            marker = "✓" if f"{skill_id}/{index}" in self.progress.completed else f"{index + 1}."
            self.task_labels[index].setText(f"{marker}  {task.title}")
            self.instructions[index].setText(f"{task.action}\nCheck your work: {task.check}")
            self.hints[index].setEnabled(state != "Locked")

    def set_active_lesson(self, skill_id):
        if self.active_lesson != skill_id:
            self.active_lesson = skill_id
            self.update_start_button()

    def update_start_button(self):
        if self.active_lesson == self.selected:
            title = "Resume lesson"
        elif self.progress.status(self.selected) == "Complete":
            title = "Repeat lesson"
        else:
            title = "Start learning"
        self.start_button.setText(title)

    def lesson_finished(self, skill_id):
        if self.progress.finish_lesson(skill_id):
            self.preferences.setValue("learning/completed", sorted(self.progress.completed))
            self.preferences.sync()
        self.select(self.selected)

    def ask_for_task(self, index):
        skill = BY_ID[self.selected]
        task = skill.tasks[index]
        self.ask(f"I am practising {skill.title}. My task is: {task.action} Give me a short hint for the next step in CAD.")
