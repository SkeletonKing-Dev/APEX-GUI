import base64

import pytest

from apex.guide.voice import MAX_AUDIO_BYTES, VoiceError, decode_audio
from tests.apex.guide.test_service import PLAN, FakeChat, build, chat

PCM = bytes(16000)   # half a second of silence
AUDIO = base64.b64encode(PCM).decode()


def speak(service, audio=AUDIO):
    service.handle_message({"op": "guide", "action": "ask_audio", "platform": "freecad", "audio": audio})


def build_voice(chat_client, transcribe, executor=lambda fn: fn()):
    service, rec = build(chat_client, executor)
    service._transcribe = transcribe
    return service, rec


def test_decode_audio_accepts_pcm():
    assert decode_audio(AUDIO) == PCM


@pytest.mark.parametrize("audio", [None, 5, "not base64!", base64.b64encode(b"\0" * 10).decode(),
                                   base64.b64encode(b"\0" * 8001).decode(),
                                   "A" * (4 * MAX_AUDIO_BYTES // 3 + 8)],
                         # short ids: pytest puts the test id in an env var, limited to 32767 chars on Windows
                         ids=["none", "not-text", "not-base64", "too-short", "odd-length", "too-long"])
def test_decode_audio_rejects_bad_recordings(audio):
    with pytest.raises(VoiceError):
        decode_audio(audio)


def test_spoken_question_is_asked_like_a_typed_one():
    heard = []

    def transcribe(pcm):
        heard.append(pcm)
        return " model a cube "

    llm = FakeChat(PLAN)
    service, rec = build_voice(llm, transcribe)
    speak(service)
    assert heard == [PCM]
    assert rec.frames[0]["status"]["state"] == "transcribing"
    assert rec.frames[1]["status"]["state"] == "thinking"
    assert rec.last["status"]["state"] == "idle"
    # the transcript is in the shared chat (dashboard mirror) and the prompt; the audio is not
    turns = chat(rec.last)["turns"]
    assert turns[0]["role"] == "user" and turns[0]["text"] == "model a cube"
    prompt = str(llm.calls[0])
    assert "model a cube" in prompt and AUDIO not in prompt


def test_voice_off_reports_how_to_enable():
    service, rec = build(FakeChat())
    speak(service)
    assert rec.last["status"]["state"] == "error" and "--voice" in rec.last["status"]["text"]


def test_bad_recording_is_an_error_without_transcribing():
    service, rec = build_voice(FakeChat(), lambda pcm: pytest.fail("transcribed"))
    speak(service, "short")
    assert rec.last["status"]["state"] == "error"


def test_silence_does_not_reach_the_model():
    llm = FakeChat()
    service, rec = build_voice(llm, lambda pcm: "  ")
    speak(service)
    assert rec.last["status"]["state"] == "error" and "No speech" in rec.last["status"]["text"]
    assert llm.calls == []


def test_transcriber_crash_is_reported():
    def broken(pcm):
        raise RuntimeError("model files missing")

    service, rec = build_voice(FakeChat(), broken)
    speak(service)
    assert rec.last["status"]["state"] == "error" and "transcribe" in rec.last["status"]["text"]


def test_stop_while_transcribing_drops_the_transcript():
    queued = []
    llm = FakeChat(PLAN)
    service, rec = build_voice(llm, lambda pcm: "model a cube", executor=queued.append)
    speak(service)
    service.handle_message({"op": "guide", "action": "stop", "platform": "freecad"})
    queued.pop()()
    assert llm.calls == [] and rec.last["status"]["state"] == "idle"


def test_recorder_prefers_parec_and_falls_back_to_arecord(monkeypatch):
    from types import SimpleNamespace
    from cangi_freecad import recorder
    monkeypatch.setattr(recorder, "sys", SimpleNamespace(platform="linux"))
    find_recorder = recorder.find_recorder
    both = {"parec": "/usr/bin/parec", "arecord": "/usr/bin/arecord"}
    assert find_recorder(both.get)[0] == "/usr/bin/parec"
    program, args = find_recorder({"arecord": "/usr/bin/arecord"}.get)
    assert program == "/usr/bin/arecord" and args[args.index("-r") + 1] == "16000"
    assert find_recorder({}.get) is None


def test_windows_recorder_prefers_bundled_helper(monkeypatch, tmp_path):
    from types import SimpleNamespace
    from cangi_freecad import recorder
    monkeypatch.setattr(recorder, "sys", SimpleNamespace(platform="win32", executable=str(tmp_path / "pythonw.exe")))
    other = {"apex-record.exe": "other/apex-record.exe"}.get
    assert recorder.find_recorder({}.get) is None
    assert recorder.find_recorder(other) == ("other/apex-record.exe", [])
    bundled = tmp_path / "apex-record.exe"
    bundled.touch()
    assert recorder.find_recorder(other) == (str(bundled), [])


def test_warm_up_failure_is_logged_not_raised(monkeypatch, caplog):
    import sys
    from apex.guide.voice import WhisperTranscriber
    monkeypatch.setitem(sys.modules, "faster_whisper", None)   # import fails
    WhisperTranscriber("missing").warm_up()
    assert "could not load Whisper model" in caplog.text
