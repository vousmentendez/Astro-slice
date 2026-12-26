#!/bin/bash
cd "$(dirname "$0")"

if [ ! -d ".venv" ]; then
    echo "[1/2] Creating Python virtual environment (.venv)..."
    python3 -m venv .venv || exit 1
fi

if ! ".venv/bin/python" -c "import PySide6, PIL" >/dev/null 2>&1; then
    echo "[2/2] Installing PySide6 and Pillow..."
    ".venv/bin/python" -m pip install --upgrade pip
    ".venv/bin/python" -m pip install -r requirements.txt || exit 1
fi

".venv/bin/python" main.py
