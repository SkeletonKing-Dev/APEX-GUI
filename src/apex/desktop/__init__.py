"""The standalone APEX-GUI desktop app (apex desktop).

It talks to the CAD plugins only over the local connection, like the dashboard, and imports none of
their code. main() loads Qt on first use, so the pure modules here (chatview, frames, intent, recorder)
are importable and tested without PySide6.
"""


def main(argv=None):
    from .app import main as run
    return run(argv)
