#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
python_bin="${PYTHON:-python3}"
"$python_bin" -m PyInstaller --noconfirm --onedir --name relay-pbx --distpath dist --workpath build --add-binary "native/librelay.so:native" --add-data "web:web" --collect-all av --collect-all aiortc --hidden-import _cffi_backend main.py
