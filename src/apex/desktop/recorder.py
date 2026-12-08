"""Which command records the desktop app's push-to-talk audio (no Qt here, so it is testable).

Each recorder writes raw mono signed 16-bit little-endian PCM at 16 kHz to stdout until it is stopped.
parec talks to PulseAudio or PipeWire's PulseAudio service; arecord to ALSA (on PipeWire systems
through its ALSA plugin), so one of them is present on almost every Linux desktop.
"""
import shutil
import sys
from pathlib import Path

RATE = 16000

RECORDERS = (
    ("parec", ["--raw", "--format=s16le", "--rate=%d" % RATE, "--channels=1",
               "--latency-msec=50", "--process-time-msec=20"]),
    ("arecord", ["-q", "-t", "raw", "-f", "S16_LE", "-r", str(RATE), "-c", "1"]),
)

MISSING = ("Windows microphone recorder is missing from this installation." if sys.platform == "win32" else
           "Voice needs a recorder: install pulseaudio-utils (parec) or alsa-utils (arecord).")


def find_recorder(which=shutil.which):
    """(program path, arguments) of the first recorder installed, or None."""
    if sys.platform == "win32":
        bundled = Path(sys.executable).with_name("apex-record.exe")
        recorder = str(bundled) if bundled.is_file() else which(bundled.name)
        return (recorder, []) if recorder else None
    for name, args in RECORDERS:
        path = which(name)
        if path:
            return path, list(args)
    return None
