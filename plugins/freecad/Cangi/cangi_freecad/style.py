"""Dock stylesheet. Colours come from the Qt palette, so it follows FreeCAD's light or dark theme."""
ACCENT = "#2f7fe0"
BAD = "#d64545"
WARN = "#e0a100"
GOOD = "#2e9e44"

DOCK = """
QWidget#ApexRoot { font-size: 10pt; }
QWidget#ApexRoot QPushButton { min-width: 36px; padding: 3px 8px; }
QLabel#ApexTitle { font-size: 12pt; font-weight: 600; }
QLabel#ApexConn { color: palette(mid); }
QLabel#ApexConn[online="true"] { color: %(good)s; }
QFrame#ApexCard { border: 1px solid palette(mid); border-radius: 6px; }
QLabel#ApexSection { font-weight: 600; font-size: 10.5pt; border: none; }
QFrame#ApexHint { border: 1px solid palette(mid); border-left: 4px solid %(bad)s; border-radius: 6px; padding: 6px; }
QFrame#ApexHint[status="possible_violation"] { border-left-color: %(warn)s; }
QFrame#ApexHint[status="message"] { border-left-color: %(accent)s; }
QLabel#ApexHintTitle { font-weight: 600; }
QLabel#ApexMuted { color: palette(mid); }
QLabel#ApexHeadline { font-weight: 600; }
QFrame#ApexStep { border: 1px solid %(accent)s; border-radius: 6px; padding: 6px; }
QLabel#ApexStepHead { color: palette(mid); }
QLabel#ApexStepText { font-size: 10.5pt; }
QLabel#ApexToolHint { border-left: 3px solid %(warn)s; padding-left: 6px; }
QWidget#ApexRoot QPushButton#ApexPrimary { background: %(accent)s; color: white; border: 1px solid %(accent)s; border-radius: 4px; padding: 3px 12px; }
QWidget#ApexRoot QPushButton#ApexPrimary:disabled { background: palette(mid); border-color: palette(mid); }
QTextBrowser { border: 1px solid palette(mid); border-radius: 6px; }
""" % {"accent": ACCENT, "bad": BAD, "warn": WARN, "good": GOOD}


def repolish(widget):
    """Re-apply the stylesheet after a dynamic property changed."""
    widget.style().unpolish(widget)
    widget.style().polish(widget)
