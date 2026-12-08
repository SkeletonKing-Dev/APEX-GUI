"""Executable entry point with a visible startup error in Windows GUI builds."""
import sys
import traceback


def launch():
    try:
        from apex.desktop import main
        return main()
    except Exception:
        if sys.platform != "win32":
            raise
        from ctypes import windll
        windll.user32.MessageBoxW(None, traceback.format_exc(), "APEX-GUI startup error", 0x10)
        return 1


if __name__ == "__main__":
    raise SystemExit(launch())
