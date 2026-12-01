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
