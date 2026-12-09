"""Entry point of the voice pack executable (apex-voice-*): the Whisper worker in src/apex/guide/voice.py.

voice.py is bundled as the top-level module voice (build_voice_pack.py puts src/apex/guide on the path), not
as apex.guide.voice: that would import the whole guide package, which transcription does not need.

    apex-voice <model>     serve transcriptions on stdin/stdout (the desktop starts this)
    apex-voice --check     load the speech libraries and the worker, exit 0 (build smoke test; no model download)
"""
import sys


def check() -> int:
    import ctranslate2   # noqa: F401  (compiled engine)
    import faster_whisper
    from faster_whisper.vad import get_vad_model   # bundled Silero VAD file must be present

    get_vad_model()
    from voice import worker_main  # noqa: F401  (the worker module itself must be bundled and importable)
    print("voice pack ok: faster-whisper", faster_whisper.__version__)
    return 0


def main(argv) -> int:
    if argv[1:2] == ["--check"]:
        return check()
    from voice import worker_main
    return worker_main(argv)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
