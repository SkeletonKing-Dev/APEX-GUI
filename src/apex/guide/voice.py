"""Local transcription of the FreeCAD dock's push-to-talk recording (mono 16 kHz PCM).

The audio never leaves this machine: Whisper runs here and only the transcript goes to the guide,
exactly like a typed question.
"""
import base64
import logging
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


if __name__ == "__main__":
    # Portable desktop builds can use a separately installed local Faster Whisper runtime.
    import sys

    pcm = sys.stdin.buffer.read(MAX_AUDIO_BYTES + 1)
    if not MIN_AUDIO_BYTES <= len(pcm) <= MAX_AUDIO_BYTES or len(pcm) % 2:
        sys.exit("Invalid PCM recording length.")
    sys.stdout.reconfigure(encoding="utf-8")
    print(WhisperTranscriber(sys.argv[1])(pcm))
