"""Compatibility entry point for the EVA theme of the shared QED harness."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import server

app = server.app

if __name__ == "__main__":
    server.main(default_theme="eva")
