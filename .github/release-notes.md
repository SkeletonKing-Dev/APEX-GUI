## How to install

**1. The APEX GUI app**

| System | Download | Then |
|---|---|---|
| Windows x64 | `APEX-GUI-Windows-x64.zip` | Extract the whole ZIP and open `APEX-GUI.exe`. No installer. |
| Linux x64 | `APEX-GUI-Linux` | `chmod +x APEX-GUI-Linux` and run it. |
| macOS | Source code | No packaged macOS app yet. Extract the source code and, with [uv](https://docs.astral.sh/uv/) installed, run `uv run --extra desktop apex desktop` in it. |

**2. The plugin for your CAD program.** Each ZIP contains an `INSTALL.txt` with the steps for every system it supports.

| CAD program | Download | Systems |
|---|---|---|
| FreeCAD 1.1 | `apex-freecad-plugin.zip` | Windows, Linux, macOS |
| QCAD 3.32+ | `apex-qcad-plugin.zip` | Windows, Linux, macOS |
| AutoCAD 2025+ | `apex-autocad-plugin.zip` | Windows |

**3. Voice (optional).** In the app open **Settings → Voice & shortcuts → Download voice pack**. The app downloads `apex-voice-*` from this release and checks it against its `.sha256`, so you do not need to download these files yourself. Windows x64 and Linux x64 only.

**4. Chat.** Run Ollama with the model named in **Settings → Model & connection**, or choose **Cloud** there.
