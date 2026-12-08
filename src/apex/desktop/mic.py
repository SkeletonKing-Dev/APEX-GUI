"""Push-to-talk recording for the desktop app, with a platform-specific PCM recorder.

Records only while the button or shortcut is held, for at most MAX_SECONDS. The recording is sent to
the APEX core on this machine for local transcription and is not stored.
"""

import base64

from PySide6 import QtCore

from .recorder import RATE, find_recorder

MAX_SECONDS = 20
MAX_BYTES = RATE * 2 * MAX_SECONDS
MIN_BYTES = RATE // 2          # a quarter of a second


class Microphone(QtCore.QObject):
    def __init__(self, parent, send_audio, show_status):
        super().__init__(parent)
        self._send_audio = send_audio
        self._show_status = show_status
        self._recorder = find_recorder()
        self._process = QtCore.QProcess(self)
        environment = QtCore.QProcessEnvironment.systemEnvironment()
        environment.remove("LD_LIBRARY_PATH")
        self._process.setProcessEnvironment(environment)
        self._process.readyReadStandardOutput.connect(self._read)
        self._process.finished.connect(self._finished)
        self._process.errorOccurred.connect(self._failed)
        self._timeout = QtCore.QTimer(self)
        self._timeout.setSingleShot(True)
        self._timeout.timeout.connect(self.release)
        self._pcm = bytearray()
        self._submit = False
        self._cancelled = False

    @property
    def available(self):
        return self._recorder is not None

    @property
    def recording(self):
        return self._process.state() != QtCore.QProcess.NotRunning

    def press(self):
        if not self.available or self._process.state() != QtCore.QProcess.NotRunning:
            return False
        self._pcm.clear()
        self._submit = False
        self._cancelled = False
        self._show_status("Listening… release to ask.")
        self._timeout.start(MAX_SECONDS * 1000)
        program, args = self._recorder
        self._process.start(program, args)
        return True

    def release(self):
        if self._process.state() == QtCore.QProcess.NotRunning or self._submit:
            return
        self._timeout.stop()
        self._submit = True
        self._process.kill()

    def cancel(self):
        self._timeout.stop()
        self._submit = False
        self._cancelled = True
        self._pcm.clear()
        if self._process.state() != QtCore.QProcess.NotRunning:
            self._process.kill()
            self._show_status("Recording cancelled.")

    def _read(self):
        chunk = bytes(self._process.readAllStandardOutput())
        self._pcm.extend(chunk[:MAX_BYTES - len(self._pcm)])

    def _failed(self, error):
        if error == QtCore.QProcess.FailedToStart:
            self.cancel()
            self._show_status("Could not start the microphone recorder.")

    def _finished(self, *_):
        self._timeout.stop()
        self._read()
        pcm = bytes(self._pcm[:len(self._pcm) - len(self._pcm) % 2])
        self._pcm.clear()
        diagnostic = bytes(self._process.readAllStandardError()).decode("utf-8", "replace").strip()
        if self._cancelled:
            return
        if not self._submit:
            if self.parent().isVisible():
                message = diagnostic.splitlines()[-1] if diagnostic else "Check the input device and permissions."
                self._show_status(f"Microphone recording ended. {message}")
            return
        self._submit = False
        if len(pcm) < MIN_BYTES:
            self._show_status("Hold the button while you speak, then release to ask.")
        elif self._send_audio(base64.b64encode(pcm).decode("ascii")):
            self._show_status("Sending recording for local transcription…")
        else:
            self._show_status("The local APEX service is not running. See Home for details.")
