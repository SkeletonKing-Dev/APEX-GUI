import json
from pathlib import Path

import pytest

from apex.cli import main

FC = Path(__file__).resolve().parent / "fixtures" / "freecad" / "exercises.json"


def test_fixtures_command_passes(capsys):
    main(["fixtures"])
    assert "8/8 fixtures pass" in capsys.readouterr().out


def test_check_recorded_freecad_snapshot_with_exercise(tmp_path, capsys):
    snap = json.loads(FC.read_text())["fixed_left"]
    path = tmp_path / "snap.json"
    path.write_text(json.dumps({"op": "snapshot", "snapshot": snap}))
    main(["check", str(path), "--exercise", "plate_centred_hole", "--json"])
    report = json.loads(capsys.readouterr().out)
    assert report["decision"]["action"] == "warn"
    assert report["finding"]["probe"]["after"]["x_center"] == pytest.approx(40.0)


def test_check_intent_argument_and_text_report(capsys):
    main(["check", "--fixture", "valid_alternative", "--intent", "fixed-left:40", "--on-request"])
    out = capsys.readouterr().out
    assert "proposed change: Width 80 -> 100 mm" in out and "Decision: show_on_request" in out


def test_check_rejects_malformed_snapshot(tmp_path, capsys):
    path = tmp_path / "bad.json"
    path.write_text(json.dumps({"schema": "apex.sketch/1", "platform": "freecad"}))
    with pytest.raises(SystemExit) as exc:
        main(["check", str(path)])
    assert exc.value.code == 2 and "invalid snapshot" in capsys.readouterr().err


def test_rag_eval_check_passes_with_bm25_on_the_curated_corpus(tmp_path, capsys):
    code = main(["rag", "eval", "--mode", "bm25", "--curated-only", "--check",
                 "--report", str(tmp_path / "rag.txt")])
    out = capsys.readouterr().out
    assert code in (0, None) and "bm25    MRR" in out and "meets target" in out
    assert (tmp_path / "rag.txt").read_text().startswith("Retrieval evaluation")


def test_run_guide_retrieval_defaults_to_bm25():
    from apex.cli import build_parser
    assert build_parser().parse_args(["run", "--guide", "local"]).rag_mode == "bm25"


def test_run_help_documents_the_env_file(capsys):
    from apex.cli import build_parser
    help_text = build_parser()._subparsers._group_actions[0].choices["run"].format_help()
    assert "--env-file PATH" in help_text and "current folder" in help_text


def test_missing_env_file_is_reported(tmp_path):
    with pytest.raises(SystemExit) as exc:
        main(["run", "--guide", "--env-file", str(tmp_path / "nope.env")])
    assert "no such file" in str(exc.value)


def test_guide_settings_come_from_the_given_env_file(tmp_path, monkeypatch):
    from apex.cli import _chat_client
    for key in ("CANGI_LLM_API_KEY", "GROQ_API_KEY", "CANGI_LLM_MODEL", "CANGI_LLM_BASE_URL"):
        monkeypatch.delenv(key, raising=False)
    env = tmp_path / "team.env"
    env.write_text("CANGI_LLM_API_KEY=k\nCANGI_LLM_MODEL=test-model\nCANGI_LLM_BASE_URL=http://example.invalid/v1\n")
    client, backend = _chat_client("cloud", str(env))
    assert client.config.model == "test-model" and backend.startswith("test-model")


@pytest.mark.parametrize("argv, message", [
    (["run", "--voice"], "--guide"),
    (["run", "--guide", "local", "--voice", "--host", "0.0.0.0"], "this machine"),
])
def test_voice_needs_the_guide_and_a_local_hub(argv, message):
    from apex.cli import _transcriber, build_parser
    with pytest.raises(SystemExit) as exc:
        _transcriber(build_parser().parse_args(argv))
    assert message in str(exc.value)


def test_version_flag(capsys):
    from apex import __version__
    from apex.cli import build_parser
    with pytest.raises(SystemExit) as exc:
        build_parser().parse_args(["--version"])
    assert exc.value.code == 0 and capsys.readouterr().out.strip() == "APEX GUI %s" % __version__


def test_no_voice_means_no_transcriber():
    from apex.cli import _transcriber, build_parser
    assert _transcriber(build_parser().parse_args(["run"])) is None


def test_desktop_command_passes_its_options_on(monkeypatch):
    import importlib.util
    import sys
    import types
    from apex import cli
    seen = []
    fake = types.ModuleType("apex.desktop")
    fake.main = lambda argv: seen.append(argv) or 0
    monkeypatch.setitem(sys.modules, "apex.desktop", fake)
    monkeypatch.setattr(importlib.util, "find_spec", lambda name: object())
    cli.main(["desktop", "--port", "8766", "--smoke-test"])
    assert seen == [["--port", "8766", "--smoke-test"]]


def test_desktop_command_explains_missing_qt(monkeypatch):
    import importlib.util
    from apex import cli
    monkeypatch.setattr(importlib.util, "find_spec", lambda name: None)
    with pytest.raises(SystemExit) as exc:
        cli.main(["desktop"])
    assert "--extra desktop" in str(exc.value)
