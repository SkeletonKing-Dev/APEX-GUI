"""Local transcription of the FreeCAD dock's push-to-talk recording (mono 16 kHz PCM).

The audio never leaves this machine: Whisper runs here and only the transcript goes to the guide,
exactly like a typed question.

This file also runs on its own as a long-lived transcription worker (see serve and WorkerTranscriber),
for desktop builds that use a separately installed Python with faster-whisper. It therefore imports
only the standard library at module level.
"""
import base64
import collections
import json
import logging
import queue
import subprocess
import threading
import time

log = logging.getLogger("apex.voice")

SAMPLE_RATE = 16000
MAX_RECORDING_SECONDS = 20
MAX_AUDIO_BYTES = SAMPLE_RATE * 2 * MAX_RECORDING_SECONDS
MAX_ENCODED_BYTES = 4 * ((MAX_AUDIO_BYTES + 2) // 3)
MIN_AUDIO_BYTES = SAMPLE_RATE // 2          # a quarter of a second
MAX_TRANSCRIPT = 1200

WHISPER_MODEL = "base"                      # faster-whisper model name or a local model directory
WHISPER_LANGUAGE = "en"                     # the guide and FreeCAD are English; None: detect per clip
                                            # (short accented clips are often detected as another language)
HOTWORDS = "FreeCAD, Sketcher, Part Design, constraint, pad, pocket"

WORKER_LOAD_TIMEOUT_S = 600                 # first start may download the model
WORKER_TIMEOUT_S = 120                      # one recording (at most 20 s of audio)


class VoiceError(ValueError):
    pass


def decode_audio(encoded: object) -> bytes:
    if not isinstance(encoded, str) or len(encoded) > MAX_ENCODED_BYTES:
        raise VoiceError("Invalid recording or recording exceeds %d seconds." % MAX_RECORDING_SECONDS)
    try:
        pcm = base64.b64decode(encoded, validate=True)
    except ValueError as exc:
        raise VoiceError("Invalid recording data.") from exc
    if len(pcm) < MIN_AUDIO_BYTES or len(pcm) > MAX_AUDIO_BYTES or len(pcm) % 2:
        raise VoiceError("Hold the button while you speak, then release to ask.")
    return pcm


def available() -> bool:
    import importlib.util
    return importlib.util.find_spec("faster_whisper") is not None


class WhisperTranscriber:
    """Callable pcm -> text. Loads the model on first use (downloads it once if not cached)."""

    def __init__(self, model: str = WHISPER_MODEL, language=WHISPER_LANGUAGE):
        self.model_name = model
        self.language = language or None
        self._model = None
        self._lock = threading.Lock()

    def warm_up(self) -> None:
        """Load the model now (in the background at start-up), so the first question is not slowed by
        the download and a missing model is reported in the log before anyone speaks."""
        try:
            with self._lock:
                self._load_locked()
        except Exception:
            log.exception("could not load Whisper model %r; voice questions will fail", self.model_name)

    def _load_locked(self):
        if self._model is None:
            from faster_whisper import WhisperModel
            started = time.monotonic()
            self._model = WhisperModel(self.model_name, device="cpu", compute_type="int8")
            log.info("Whisper model %r ready in %.1f s", self.model_name, time.monotonic() - started)
        return self._model

    def __call__(self, pcm: bytes) -> str:
        import numpy as np

        audio = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768
        with self._lock:
            model = self._load_locked()
            started = time.monotonic()
            segments, _ = model.transcribe(
                audio, language=self.language, beam_size=3, vad_filter=True,
                condition_on_previous_text=False, hotwords=HOTWORDS)
            text = " ".join(segment.text.strip() for segment in segments).strip()[:MAX_TRANSCRIPT]
        log.debug("transcribed %.1f s of audio in %.1f s", len(pcm) / (2 * SAMPLE_RATE),
                  time.monotonic() - started)
        return text



# ----- worker: one process, model loaded once ------------------------------------------------------
# Protocol over the worker's stdin/stdout. Request: 4-byte little-endian length, then that many bytes
# of PCM. Reply: one JSON line, {"text": str} or {"error": str}. The worker first writes {"ready": true}
# (or {"error": ...} if the model cannot load) and exits when stdin closes.

def _reply(out, message: dict) -> None:
    out.write((json.dumps(message) + "\n").encode("utf-8"))
    out.flush()


def serve(inp, out, transcribe) -> None:
    _reply(out, {"ready": True})
    while True:
        header = inp.read(4)
        if len(header) < 4:
            return
        size = int.from_bytes(header, "little")
        if size > MAX_AUDIO_BYTES:
            _reply(out, {"error": "recording too long"})
            return
        pcm = inp.read(size)
        if len(pcm) < size:
            return
        try:
            _reply(out, {"text": transcribe(pcm)})
        except Exception as exc:   # reported to the app; the worker keeps serving
            _reply(out, {"error": "%s: %s" % (type(exc).__name__, exc)})


def worker_main(argv) -> int:
    import sys
    transcriber = WhisperTranscriber(argv[1] if len(argv) > 1 else WHISPER_MODEL)
    try:
        with transcriber._lock:
            transcriber._load_locked()
    except Exception as exc:
        _reply(sys.stdout.buffer, {"error": "could not load Whisper model: %s" % exc})
        return 1
    serve(sys.stdin.buffer, sys.stdout.buffer, transcriber)
    return 0


class WorkerTranscriber:
    """Callable pcm -> text backed by one worker process (command runs serve). Started on warm_up or
    the first call; restarted once if it has died. close() stops it."""

    def __init__(self, command, env=None, creationflags=0,
                 load_timeout_s=WORKER_LOAD_TIMEOUT_S, timeout_s=WORKER_TIMEOUT_S):
        self.command = list(command)
        self._env = env
        self._flags = creationflags
        self._load_timeout_s = load_timeout_s
        self._timeout_s = timeout_s
        self._lock = threading.Lock()
        self._process = None
        self._replies = None
        self._stderr = collections.deque(maxlen=20)

    def warm_up(self) -> None:
        try:
            with self._lock:
                self._ensure_locked()
        except Exception:
            log.exception("voice worker did not start; voice questions will fail")

    def __call__(self, pcm: bytes) -> str:
        with self._lock:
            for attempt in (1, 2):
                self._ensure_locked()
                try:
                    self._process.stdin.write(len(pcm).to_bytes(4, "little") + pcm)
                    self._process.stdin.flush()
                except OSError as exc:
                    self._stop_locked()
                    if attempt == 2:
                        raise RuntimeError("voice worker stopped: " + self._last_error()) from exc
                    continue
                reply = self._next_locked(self._timeout_s)
                if "error" in reply:
                    raise RuntimeError(reply["error"])
                return str(reply.get("text", "")).strip()[:MAX_TRANSCRIPT]
        return ""   # not reached

    def close(self) -> None:
        with self._lock:
            self._stop_locked()

    def _ensure_locked(self) -> None:
        if self._process is not None and self._process.poll() is None:
            return
        self._stop_locked()
        started = time.monotonic()
        self._process = subprocess.Popen(self.command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                         stderr=subprocess.PIPE, env=self._env, creationflags=self._flags)
        self._replies = queue.Queue()
        threading.Thread(target=self._read, args=(self._process, self._replies), daemon=True,
                         name="apex-voice-reply").start()
        threading.Thread(target=self._drain, args=(self._process,), daemon=True,
                         name="apex-voice-stderr").start()
        reply = self._next_locked(self._load_timeout_s)
        if not reply.get("ready"):
            self._stop_locked()
            raise RuntimeError(reply.get("error") or "voice worker did not start")
        log.info("voice worker ready in %.1f s", time.monotonic() - started)

    def _next_locked(self, timeout_s) -> dict:
        try:
            reply = self._replies.get(timeout=timeout_s)
        except queue.Empty:
            self._stop_locked()
            raise RuntimeError("voice worker did not answer within %d s" % timeout_s) from None
        if reply is None:
            error = self._last_error()
            self._stop_locked()
            raise RuntimeError("voice worker stopped: " + error)
        return reply

    @staticmethod
    def _read(process, replies) -> None:
        for line in process.stdout:
            try:
                message = json.loads(line)
            except ValueError:
                continue   # not a reply (e.g. a library printing to stdout)
            if isinstance(message, dict):
                replies.put(message)
        replies.put(None)

    def _drain(self, process) -> None:
        for line in process.stderr:
            self._stderr.append(line.decode("utf-8", "replace").rstrip())

    def _last_error(self) -> str:
        time.sleep(0.05)   # let the stderr reader catch the last lines
        lines = [line for line in self._stderr if line]
        return lines[-1] if lines else "no error output"

    def _stop_locked(self) -> None:
        process, self._process = self._process, None
        if process is None:
            return
        for stream in (process.stdin,):
            try:
                stream.close()
            except OSError:
                pass
        try:
            process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=2)


if __name__ == "__main__":
    import sys

    raise SystemExit(worker_main(sys.argv))
