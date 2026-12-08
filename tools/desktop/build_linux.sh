#!/usr/bin/env bash
# Run with PyInstaller and PySide6 Essentials installed in the selected Python environment.
set -euo pipefail
cd "$(dirname "$0")/../.."

"${PYTHON:-python3}" -m PyInstaller --noconfirm --onefile --name APEX-GUI-Linux \
  --paths "$PWD/src" --paths "$PWD/plugins/freecad/Cangi" --exclude-module PySide2 \
  --add-data "$PWD/src/apex/guide/data:apex/guide/data" \
  --add-data "$PWD/src/apex/rag/corpus:apex/rag/corpus" \
  --add-data "$PWD/src/apex/guide/voice.py:apex/guide" \
  --add-data "$PWD/plugins/freecad/Cangi/cangi_freecad/tutorial_clips:cangi_freecad/tutorial_clips" \
  --specpath dist --workpath dist/build tools/desktop/launch.py
