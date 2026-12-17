#!/usr/bin/env python3
"""Cross-platform launcher: creates .venv, installs deps, starts the server."""
import subprocess
import sys
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BACKEND = ROOT / "voice_agents_backend"
VENV = ROOT / ".venv"
PY = VENV / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")


def venv_ready() -> bool:
    if not PY.exists():
        return False
    check = "import fastapi, uvicorn, dotenv, websockets"
    return subprocess.run([str(PY), "-c", check], capture_output=True).returncode == 0


def main() -> int:
    if not venv_ready():
        if not PY.exists():
            print("Creating virtual environment...")
            venv.create(VENV, with_pip=True)
        print("Installing dependencies...")
        subprocess.check_call(
            [str(PY), "-m", "pip", "install", "-r", str(BACKEND / "requirements.txt")]
        )
    print("Open http://127.0.0.1:8080 in Chrome. Press Ctrl-C to stop.")
    try:
        return subprocess.call([
            str(PY), "-m", "uvicorn", "main:app",
            "--app-dir", str(BACKEND), "--host", "127.0.0.1", "--port", "8080",
            "--reload", "--reload-dir", str(BACKEND),
        ])
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    sys.exit(main())
