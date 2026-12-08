"""The voice pack: the Whisper worker (apex.guide.voice) built as its own executable.

The desktop packages do not include faster-whisper (it would add a few hundred MB for everyone). Voice
users download the voice pack once instead: a standalone program, no Python needed, published with each
release next to a .sha256 file. The app downloads the pack of its own release, so it always gets the
Whisper worker it was built with. The app finds it in the user's data folder or next to the app, or
downloads it from Settings; the download is checked against the published SHA-256 before it is used.
"""
import hashlib
import os
import platform
import sys
import tempfile
import urllib.request
from pathlib import Path
from typing import Callable, Optional

from . import __version__

RELEASES = "https://github.com/SkeletonKing-Dev/APEX-GUI/releases/download/v%s/" % __version__
CHUNK = 1 << 16
DOWNLOAD_TIMEOUT_S = 60


class VoicePackError(RuntimeError):
    pass


def asset_name() -> Optional[str]:
    """The release file for this computer, or None where no voice pack is built (macOS, ARM)."""
    if platform.machine().lower() not in ("x86_64", "amd64"):
        return None
    if sys.platform.startswith("linux"):
        return "apex-voice-linux-x64"
    if sys.platform == "win32":
        return "apex-voice-windows-x64.exe"
    return None


def data_dir() -> Path:
    """Where downloaded parts go: $XDG_DATA_HOME/apex-gui (default ~/.local/share/apex-gui) on Linux,
    %LOCALAPPDATA%\\APEX-GUI on Windows."""
    home = Path.home()
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA") or home / "AppData" / "Local") / "APEX-GUI"
    if sys.platform == "darwin":
        return home / "Library" / "Application Support" / "APEX-GUI"
    return Path(os.environ.get("XDG_DATA_HOME") or home / ".local" / "share") / "apex-gui"


def install_path() -> Optional[Path]:
    name = asset_name()
    return data_dir() / "voice" / name if name else None


def find() -> Optional[Path]:
    """The installed voice pack: in the data folder, else next to the app (a release unpacked with it)."""
    name = asset_name()
    if name is None:
        return None
    for path in (install_path(), Path(sys.executable).resolve().with_name(name)):
        if path is not None and path.is_file():
            return path
    return None


def command(path: Path, model: str) -> list:
    return [str(path), model]


def download(base_url: str = RELEASES, dest: Optional[Path] = None,
             progress: Optional[Callable[[int, int], None]] = None) -> Path:
    """Download the voice pack, check it against its published .sha256, and install it. Returns its path."""
    name = asset_name()
    if name is None:
        raise VoicePackError("no voice pack is built for this system; use an external Python with faster-whisper")
    dest = dest or install_path()
    expected = _read(base_url + name + ".sha256").decode("ascii", "replace").split()
    if not expected or len(expected[0]) != 64:
        raise VoicePackError("the published checksum is missing or malformed")
    dest.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    handle, temp = tempfile.mkstemp(prefix=name + ".", suffix=".part", dir=str(dest.parent))
    try:
        with os.fdopen(handle, "wb") as out, _open(base_url + name) as response:
            total = int(response.headers.get("Content-Length") or 0)
            done = 0
            while True:
                chunk = response.read(CHUNK)
                if not chunk:
                    break
                out.write(chunk)
                digest.update(chunk)
                done += len(chunk)
                if progress:
                    progress(done, total)
        if digest.hexdigest() != expected[0].lower():
            raise VoicePackError("the download does not match its published checksum; not installed")
        os.chmod(temp, 0o755)
        os.replace(temp, dest)
    except BaseException:
        try:
            os.unlink(temp)
        except OSError:
            pass
        raise
    return dest


def _open(url: str):
    try:
        return urllib.request.urlopen(url, timeout=DOWNLOAD_TIMEOUT_S)
    except OSError as exc:
        raise VoicePackError("could not download %s for APEX-GUI %s: %s"
                             % (url.rsplit("/", 1)[-1], __version__, exc)) from exc


def _read(url: str) -> bytes:
    with _open(url) as response:
        return response.read(1024)
