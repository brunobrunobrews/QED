"""QED Evangelion / MAGI-01 Standalone UI Server.

Launches the standalone Evangelion-themed React bundle in ``ui/eva/web/dist``
on top of the existing ``ui/server.py`` Starlette backend without modifying
any original QED files.

Launch with:  .\\start_eva_ui.ps1   (or python ui/eva/server.py)
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import threading
import webbrowser

EVA_DIR = os.path.dirname(os.path.abspath(__file__))
UI_DIR = os.path.dirname(EVA_DIR)
CODE_DIR = os.path.join(os.path.dirname(UI_DIR), "code")

for _p in (UI_DIR, CODE_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import board
import server

# Serve the standalone Evangelion UI bundle from ui/eva/web/dist
server.WEB_DIST = os.path.join(EVA_DIR, "web", "dist")

# Enable per-strategist direct board handles in-process (internal names preserved;
# MAGI naming exists strictly in the React GUI).
_STRAT_SEATS = ("strategist_1", "strategist_2", "strategist_3", "strategist_4", "strategist_5")
if not all(s in board.ROLES for s in _STRAT_SEATS):
    board.ROLES = tuple(board.ROLES) + tuple(s for s in _STRAT_SEATS if s not in board.ROLES)
board._MENTION = re.compile(r"(?<![\w@])@([A-Za-z0-9_]+)")

_EXTRA_MENTIONS = [
    {"name": "strategist_1", "desc": "panelist 1 (Structural & Algebraic)"},
    {"name": "strategist_2", "desc": "panelist 2 (Analytic, Extremal & Combinatorial)"},
    {"name": "strategist_3", "desc": "panelist 3 (Obstruction, Reduction & Duality)"},
    {"name": "strategist_4", "desc": "panelist 4 (Geometric & Topological)"},
    {"name": "strategist_5", "desc": "panelist 5 (Computational & Constructive)"},
]
_existing_mentions = {m["name"] for m in server.MENTION_HANDLES}
_insert_at = next(
    (i + 1 for i, m in enumerate(server.MENTION_HANDLES) if m["name"] == "strategist"),
    len(server.MENTION_HANDLES),
)
for _offset, _item in enumerate(m for m in _EXTRA_MENTIONS if m["name"] not in _existing_mentions):
    server.MENTION_HANDLES.insert(_insert_at + _offset, _item)

app = server.app


def main() -> None:
    parser = argparse.ArgumentParser(description="QED Evangelion / MAGI-01 Harness UI Server")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8501)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--no-auto-resume", action="store_true", help="Leave quota resumption to another running server")
    args = parser.parse_args()
    app.state.disable_auto_resume = args.no_auto_resume
    url = f"http://127.0.0.1:{args.port}"
    if not args.no_browser:
        threading.Timer(0.9, lambda: webbrowser.open(url)).start()
    import uvicorn
    print(f"  QED // MAGI-01 UI running at {url}")
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
