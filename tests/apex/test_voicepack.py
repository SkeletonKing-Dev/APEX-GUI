import hashlib
import os
import sys

import pytest

from apex import voicepack

PACK = b"#!/bin/sh\necho voice pack\n"


@pytest.fixture
def linux(monkeypatch):
    monkeypatch.setattr(voicepack.sys, "platform", "linux")
    monkeypatch.setattr(voicepack.platform, "machine", lambda: "x86_64")


def publish(folder, data=PACK, checksum=None):
    """A fake release folder reachable as a file:// URL."""
    folder.mkdir(exist_ok=True)
    (folder / "apex-voice-linux-x64").write_bytes(data)
    digest = checksum or hashlib.sha256(data).hexdigest()
    (folder / "apex-voice-linux-x64.sha256").write_text(digest + "  apex-voice-linux-x64\n")
    return folder.as_uri() + "/"


def test_asset_per_system(monkeypatch):
    monkeypatch.setattr(voicepack.platform, "machine", lambda: "AMD64")
    monkeypatch.setattr(voicepack.sys, "platform", "win32")
    assert voicepack.asset_name() == "apex-voice-windows-x64.exe"
    monkeypatch.setattr(voicepack.sys, "platform", "darwin")
    assert voicepack.asset_name() is None
    monkeypatch.setattr(voicepack.sys, "platform", "linux")
    monkeypatch.setattr(voicepack.platform, "machine", lambda: "aarch64")
    assert voicepack.asset_name() is None


def test_download_checks_the_checksum_and_installs(tmp_path, linux):
    seen = []
    dest = voicepack.download(publish(tmp_path / "release"), tmp_path / "voice" / "apex-voice-linux-x64",
                              progress=lambda done, total: seen.append((done, total)))
    assert dest.read_bytes() == PACK
    assert seen[-1][0] == len(PACK)
    if sys.platform != "win32":
        assert os.access(dest, os.X_OK)
    assert [p.name for p in dest.parent.iterdir()] == [dest.name]   # no leftover .part file


def test_mismatched_download_is_not_installed(tmp_path, linux):
    url = publish(tmp_path / "release", checksum="0" * 64)
    dest = tmp_path / "voice" / "apex-voice-linux-x64"
    with pytest.raises(voicepack.VoicePackError, match="checksum"):
        voicepack.download(url, dest)
    assert not dest.exists() and list(dest.parent.iterdir()) == []


def test_missing_release_is_explained(tmp_path, linux):
    with pytest.raises(voicepack.VoicePackError, match="could not download"):
        voicepack.download((tmp_path / "nothing").as_uri() + "/", tmp_path / "dest")


def test_downloads_come_from_this_versions_release():
    from apex import __version__
    assert voicepack.RELEASES.endswith("/releases/download/v%s/" % __version__)


def test_find_prefers_the_data_folder(tmp_path, linux, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    assert voicepack.find() is None
    pack = tmp_path / "apex-gui" / "voice" / "apex-voice-linux-x64"
    pack.parent.mkdir(parents=True)
    pack.write_bytes(PACK)
    assert voicepack.find() == pack
    assert voicepack.command(pack, "base") == [str(pack), "base"]
