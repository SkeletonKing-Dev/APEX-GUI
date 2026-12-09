"""Build the voice pack executable with PyInstaller (run in an environment with the voice extra).

    uv run --extra voice --group build python tools/desktop/build_voice_pack.py
writes dist/apex-voice-linux-x64 (or dist/apex-voice-windows-x64.exe) and its .sha256 file.
"""
import hashlib
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from apex.voicepack import asset_name  # noqa: E402


def main() -> int:
    name = asset_name()
    if name is None:
        sys.exit("no voice pack is built for this system")
    stem = name[:-4] if name.endswith(".exe") else name
    subprocess.run([
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--onefile", "--console", "--name", stem,
        # voice.py alone, as a top-level module: importing apex.guide.voice would run apex/guide/__init__
        # and drag in the LLM client, planner and command catalog, none of which transcription needs
        "--paths", str(ROOT / "src" / "apex" / "guide"),
        "--collect-all", "faster_whisper", "--collect-all", "ctranslate2", "--collect-all", "tokenizers",
        "--copy-metadata", "faster_whisper",
        "--exclude-module", "PySide6", "--exclude-module", "PySide2", "--exclude-module", "tkinter",
        "--specpath", str(ROOT / "dist" / "voice-build"), "--workpath", str(ROOT / "dist" / "voice-build"),
        "--distpath", str(ROOT / "dist"), str(ROOT / "tools" / "desktop" / "voice_pack.py"),
    ], check=True)
    pack = ROOT / "dist" / name
    digest = hashlib.sha256(pack.read_bytes()).hexdigest()
    # bytes, so Windows writes LF too: sha256sum -c reads a CR as part of the file name
    pack.with_name(name + ".sha256").write_bytes(("%s  %s\n" % (digest, name)).encode("ascii"))
    print("%s %.0f MB, sha256 %s" % (pack, pack.stat().st_size / 1e6, digest))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
