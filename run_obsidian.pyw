"""Launcher used for running from source (pythonw, no console) and as the PyInstaller entry point."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from obsidian.app import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
