"""Where SharpUp keeps its small files (the crash log)."""
import os
import sys
from pathlib import Path


def app_home() -> Path:
    """Set SHARPUP_HOME to move it."""
    env = os.environ.get("SHARPUP_HOME")
    if env:
        p = Path(env)
    elif sys.platform.startswith("win"):
        p = Path(os.environ.get("APPDATA", str(Path.home()))) / "SharpUp"
    elif sys.platform == "darwin":
        p = Path.home() / "Library" / "Application Support" / "SharpUp"
    else:
        p = Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local" / "share"))) / "SharpUp"
    p.mkdir(parents=True, exist_ok=True)
    return p
