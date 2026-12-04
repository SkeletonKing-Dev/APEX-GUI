"""Local transcription of the FreeCAD panel's mono 16 kHz PCM recording."""

import base64
import threading


SAMPLE_RATE = 16000
MAX_RECORDING_SECONDS = 20
MAX_AUDIO_BYTES = SAMPLE_RATE * 2 * MAX_RECORDING_SECONDS
MAX_ENCODED_BYTES = 4 * ((MAX_AUDIO_BYTES + 2) // 3)


class VoiceError(ValueError):
    pass


def decode_audio(encoded: object) -> bytes:
    if not isinstance(encoded, str) or len(encoded) > MAX_ENCODED_BYTES:
        raise VoiceError("Invalid recording or recording exceeds 20 seconds.")
    try:
        pcm = base64.b64decode(encoded, validate=True)
    except ValueError as exc:
        raise VoiceError("Invalid recording data.") from exc
    if len(pcm) < SAMPLE_RATE // 2 or len(pcm) > MAX_AUDIO_BYTES or len(pcm) % 2:
        raise VoiceError("Hold the button while you speak, then release to ask.")
    return pcm


class WhisperTranscriber:
    def __init__(self, model: str = "base", language: str = ""):
        self.model_name = model
        self.language = language or None
        self._model = None
        self._lock = threading.Lock()

    def __call__(self, pcm: bytes) -> str:
        import numpy as np

        audio = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768
        with self._lock:
            if self._model is None:
                from faster_whisper import WhisperModel
                self._model = WhisperModel(self.model_name, device="cpu", compute_type="int8")
            segments, _ = self._model.transcribe(
                audio, language=self.language, beam_size=3, vad_filter=True,
                condition_on_previous_text=False,
                hotwords="FreeCAD, Sketcher, Part Design, constraint, pad, pocket")
            return " ".join(segment.text.strip() for segment in segments).strip()[:1200]
