# APEX-GUI desktop guide

## First launch

1. On Linux x64, extract `APEX-GUI-<version>-App-Linux-x64.tar.gz` and run `APEX-GUI` in the extracted folder. On Windows x64, extract the entire `APEX-GUI-<version>-App-Windows-x64.zip` and open `APEX-GUI.exe`. If Windows says it protected your PC, choose **More info → Run anyway** (the app is not signed yet).
2. Open **Settings** to check the CAD connection port. The default is `8765`. If a separate `apex run` process is already listening there, quit it or use the same alternative port in both the desktop app and the adapter.
3. To see live highlights or sketch diagnostics, install the plugin for your CAD program: download `APEX-GUI-<version>-Plugin-FreeCAD.zip` (FreeCAD 1.1), `APEX-GUI-<version>-Plugin-QCAD.zip` (QCAD 3.32+) or `APEX-GUI-<version>-Plugin-AutoCAD.zip` (AutoCAD 2025+, Windows) from the release page and follow the `INSTALL.txt` inside. The **CAD connection** indicator on Home shows whether a plugin has connected.
4. For Chat, start Ollama or a compatible local server, install the selected model and check the model name in **Settings → Model & connection**. The default endpoint is `http://127.0.0.1:11434/v1`.
5. To use the cloud model instead, choose **Cloud** as the model provider. Put `CANGI_LLM_API_KEY`, `CANGI_LLM_BASE_URL` (your Cloudflare Workers AI `/ai/v1` address) and `CANGI_LLM_MODEL` in a `.env` file, either `~/.config/apex-gui/.env` or one chosen in Settings. Settings shows which model and file are used, never the token.

The [repository README](../README.md#standalone-desktop-app) includes source and executable build instructions.

## Start with a lesson

Open **Skill tree** and select an available skill. Click **Start learning** with FreeCAD connected. The APEX dock opens at the first step. Perform the action in FreeCAD, then click **Next** in the dock. On the final step, click **Finish** to record completion and unlock dependent skills. Lessons use authored instructions and work with the model server stopped.

## Ask about a model

- With CAD closed, use Chat for a general question.
- For a question about the current model, open the model in FreeCAD first. APEX uses the current document, selection and recent changes when the adapter supplies them.
- Use **Show history** to switch or search conversations beside Chat. **New chat** saves the current conversation and starts another. Restoring chat messages leaves old tool highlights inactive.
- To ask by voice, open **Settings → Voice & shortcuts** and click **Download voice pack** (one download, Linux x64 and Windows x64; no Python needed). The Whisper model downloads the first time you speak. Advanced: set an external Python with `faster-whisper` instead. Hold the configured shortcut while the APEX or updated FreeCAD window has focus, then release to ask.

## Check a sketch

Open a supported rectangular sketch with a hole in edit mode and go to **Diagnostic brain**. Select the intended relationship, then click **Check now**. APEX tests the relationship on a snapshot and shows the finding when appropriate. This check currently covers hole placement under a change in plate width.

## Find the source of a problem

| What you see | What to check |
|---|---|
| CAD disconnected | Check that the adapter is loaded and that APEX and FreeCAD are using the same port. For the desktop, the default is `127.0.0.1:8765`. |
| A model request says “connection refused” | Check that the local model server is listening on its configured port. Reopening the app does not launch Ollama. |
| Guide responds but no tool is highlighted | Put FreeCAD in the workbench or task panel described by the current step. The toolbar or field must be visible for most highlights. |
| Voice stays unavailable | Download the voice pack (or set an external Python), check microphone permissions, and verify that a supported recorder exists. On Linux the adapter uses `parec` or `arecord`. The Windows package bundles a recorder. |
| No sketch finding | Check that a supported sketch is being edited and that a relationship is selected. The guide and the sketch diagnostic are separate features. |

**Contact us** can copy support details and open GitHub Issues. Include the APEX version, your OS, your CAD version and the steps that led to the problem. Remove private sketch details before posting.

## Current coverage

| Host | Current coverage |
|---|---|
| FreeCAD | Telemetry, CAD context, guide, dock, skill lessons, HUD and supported sketch diagnostics. |
| AutoCAD | Telemetry, CAD context, guide, the APEX palette (ask, push-to-talk, steps, chat), ribbon highlights and drawing markers in AutoCAD 2025 or later. The FreeCAD learning path and diagnostics are FreeCAD features. |
| QCAD | File-based telemetry and walkthrough frames through the adapter. |

The standalone packages target Linux x64 and Windows x64. Python CI also runs on macOS. That test run does not establish native macOS desktop or adapter support.
