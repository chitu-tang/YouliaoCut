"""Use app-local media programs if present, without touching shell profiles."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BIN = ROOT / ".runtime" / "bin"


def activate():
    if BIN.is_dir():
        path = os.environ.get("PATH", "")
        if path.split(os.pathsep)[0] != str(BIN):
            os.environ["PATH"] = str(BIN) + os.pathsep + path
