"""Local desktop profile with the user's guide level and learning progress."""
from cangi_freecad.panel import GUIDE_LEVELS
from cangi_freecad.qt import QtWidgets
from cangi_freecad.workspace import button, card, label

from .learning import SKILLS


class ProfilePage(QtWidgets.QWidget):
    def __init__(self, display_name, level, on_save):
        super().__init__()
        self.on_save = on_save
        self._level = None
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        details = card(layout, "Your details")
        form = QtWidgets.QFormLayout()
        self.name = QtWidgets.QLineEdit(display_name)
        self.name.setMaxLength(40)
        self.name.setAccessibleName("Display name")
        self.name.setPlaceholderText("Optional")
        self.level = QtWidgets.QComboBox()
        self.level.setAccessibleName("Profile guide experience")
        for title, key in GUIDE_LEVELS:
            self.level.addItem(title, key)
        self.set_level(level)
        form.addRow("Display name", self.name)
        form.addRow("Guide experience", self.level)
        details.addLayout(form)
        details.addWidget(label("Your experience level controls how much detail the guide gives.", "WorkspaceMuted"))
        details.addWidget(button("Save profile", self.save, True))
        self.message = label(role="WorkspaceMuted")
        details.addWidget(self.message)

        learning = card(layout, "Learning progress")
        self.progress = label()
        learning.addWidget(self.progress)

    def set_level(self, level):
        if level != self._level:
            index = self.level.findData(level)
            if index >= 0:
                self._level = level
                self.level.setCurrentIndex(index)

    def update_progress(self, progress):
        skills = sum(progress.status(skill.id) == "Complete" for skill in SKILLS)
        tasks = sum(progress.count(skill.id) for skill in SKILLS if progress.status(skill.id) != "Locked")
        total = sum(len(skill.tasks) for skill in SKILLS)
        self.progress.setText(f"{skills} of {len(SKILLS)} skills complete · {tasks} of {total} tasks complete")

    def save(self):
        name = " ".join(self.name.text().split())
        self.name.setText(name)
        self.on_save(name, self.level.currentData())
        self.message.setText("Profile saved on this device.")
