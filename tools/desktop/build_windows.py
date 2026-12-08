"""Build a portable Windows x64 bundle from CPython's embeddable ZIP and Windows Qt wheels."""
import argparse
import shutil
import subprocess
import tempfile
from pathlib import Path
from zipfile import ZipFile


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def workspace_files(directory, target):
    shutil.copytree(ROOT / directory, target, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))


def build(args):
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as temp:
        bundle = Path(temp) / "APEX-GUI"
        runtime = bundle / "runtime"
        app = bundle / "app"
        with ZipFile(args.python_zip) as archive:
            archive.extractall(runtime)
        embedded = sorted(runtime.glob("python3??._pth"))
        if len(embedded) != 1:
            raise ValueError("Expected the x64 embeddable Python ZIP")
        embedded[0].write_text(f"{embedded[0].stem}.zip\n.\n../app\n../app/vendor\nimport site\n", encoding="ascii")
        workspace_files("src/apex", app / "apex")
        workspace_files("src/cangi", app / "cangi")
        shutil.copy2(HERE / "launch.py", app / "launch.py")
        for package in ("PySide6_Essentials", "shiboken6"):
            wheels = [wheel for wheel in args.wheels.glob("*.whl")
                      if wheel.name.lower().startswith(package.lower() + "-") and wheel.name.endswith("win_amd64.whl")]
            if len(wheels) != 1:
                raise ValueError(f"Expected one Windows x64 wheel for {package}")
            with ZipFile(wheels[0]) as archive:
                archive.extractall(app / "vendor")
        subprocess.run([args.compiler, "-municode", "-mwindows", "-Os", "-s",
                        str(HERE / "windows_launcher.c"), "-o", str(bundle / "APEX-GUI.exe")], check=True)
        subprocess.run([args.compiler, "-mconsole", "-Os", "-s", str(HERE / "windows_recorder.c"),
                        "-o", str(runtime / "apex-record.exe"), "-lwinmm"], check=True)
        (bundle / "START HERE.txt").write_text(
            "Extract the whole ZIP and open APEX-GUI.exe.\n"
            "\n"
            "Home, Settings and Tutorial work without a CAD program open.\n"
            "Chat: run Ollama and install the model named in Settings > Model & connection,\n"
            "  or choose Cloud there.\n"
            "CAD guidance (dock, highlights, live diagnostics): download the plugin for your CAD\n"
            "  program (apex-freecad-plugin.zip, apex-qcad-plugin.zip or apex-autocad-plugin.zip)\n"
            "  from the same release page; each ZIP has an INSTALL.txt.\n"
            "Voice: Settings > Voice & shortcuts > Download voice pack (one download, no Python\n"
            "  needed). Hold Alt+Space to ask.\n",
            encoding="utf-8")
        shutil.make_archive(str(args.output.with_suffix("")), "zip", temp, bundle.name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("python_zip", type=Path)
    parser.add_argument("wheels", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--compiler", default="x86_64-w64-mingw32-gcc")
    build(parser.parse_args())
