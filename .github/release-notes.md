## How to install

**1. The APEX GUI app**

| System | Download | Then |
|---|---|---|
| Windows x64 | `APEX-GUI-{version}-Windows-x64.zip` | Extract the whole ZIP and open `APEX-GUI.exe`. No installer. |
| Linux x64 | `APEX-GUI-{version}-Linux-x64.tar.gz` | Extract it and run `APEX-GUI` in the extracted folder. |
| macOS | Source code | No packaged macOS app yet. Extract the source code and, with [uv](https://docs.astral.sh/uv/) installed, run `uv run --extra desktop apex desktop` in it. |

**2. The plugin for your CAD program.** Each ZIP contains an `INSTALL.txt` with the steps for every system it supports.

| CAD program | Download | Systems |
|---|---|---|
| FreeCAD 1.1 | `APEX-GUI-{version}-FreeCAD-plugin.zip` | Windows, Linux, macOS |
| QCAD 3.32+ | `APEX-GUI-{version}-QCAD-plugin.zip` | Windows, Linux, macOS |
| AutoCAD 2025+ | `APEX-GUI-{version}-AutoCAD-plugin.zip` | Windows |

**3. Voice (optional).** In the app open **Settings → Voice & shortcuts → Download voice pack**. The app downloads the `apex-voice-*` file for this version from this page and checks it against its `.sha256`, so you do not need to download it yourself.

**4. Chat.** Run Ollama with the model named in **Settings → Model & connection**, or choose **Cloud** there.

## Known limitations

- **Windows may warn that it protected your PC**, because the app is not signed yet. Choose **More info → Run anyway**.
- **No packaged macOS app** yet; use the source code as described above.
- **The AutoCAD plugin download is for Windows.** A native AutoCAD for Mac plugin is in the source code (`plugins/autocad-mac`) and is built with Xcode and the ObjectARX SDK.
- **Voice** works on Windows x64 and Linux x64.
- **Sketch diagnostics** (Diagnostic brain) work with FreeCAD only, for hole placement in a rectangular plate.

## Checking your download

`SHA256SUMS` lists the SHA-256 checksum of every file on this page. On Linux run `sha256sum -c SHA256SUMS --ignore-missing` in the download folder. On macOS (`shasum -a 256 <file>`) or Windows (`certutil -hashfile <file> SHA256`), compare the result with the file's line in `SHA256SUMS`.

The `apex_gui-{version}` wheel and source archive are the Python package, for developers who install with `pip`.
