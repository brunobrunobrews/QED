"""Milestones, the referee for drafts and the shared SQLite workspace database.
Agents reach these through their live mailbox (qed_mailbox.py), never through a CLI of their own."""

from __future__ import annotations

import contextlib
import json
import os
import sqlite3
import sys
import time
from pathlib import Path
from typing import Any

CODE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO_ROOT = os.path.dirname(CODE_DIR)
if CODE_DIR not in sys.path:
    sys.path.insert(0, CODE_DIR)

from shared import locks


# ---------------------------------------------------------------------------
# Milestones
# ---------------------------------------------------------------------------

def _milestones_path(run_dir: str) -> str:
    return os.path.join(run_dir, "loose", "milestones.jsonl")


def record_milestone(run_dir: str, kind: str, title: str, detail: str = "", branch: str = "main") -> dict:
    path = _milestones_path(run_dir)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    entry = {
        "ts": time.strftime("%H:%M:%S"),
        "epoch": time.time(),
        "branch": branch,
        "kind": kind,
        "title": title.strip(),
        "detail": detail.strip(),
    }
    with locks.FileLock(path + ".lock"):
        with open(path, "a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


def load_milestones(run_dir: str) -> list[dict]:
    path = _milestones_path(run_dir)
    if not os.path.isfile(path):
        return []
    out = []
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        out.append(json.loads(line))
                    except ValueError:
                        pass
    except OSError:
        return []
    return out


# ---------------------------------------------------------------------------
# Shared Concurrent SQLite Workspace Database (WAL mode)
# ---------------------------------------------------------------------------

_STARTER_SCHEMA = """
CREATE TABLE IF NOT EXISTS kv (
    key        TEXT PRIMARY KEY,
    value      TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS messages (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    ts         TEXT NOT NULL,
    sender     TEXT NOT NULL,
    recipient  TEXT NOT NULL,
    topic      TEXT NOT NULL DEFAULT '',
    body       TEXT NOT NULL,
    read_by    TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS notes (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    ts         TEXT NOT NULL,
    author     TEXT NOT NULL DEFAULT 'main',
    tag        TEXT NOT NULL DEFAULT 'note',
    title      TEXT NOT NULL DEFAULT '',
    content    TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS experiments (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    ts          TEXT NOT NULL,
    author      TEXT NOT NULL DEFAULT 'main',
    hypothesis  TEXT NOT NULL,
    script_path TEXT NOT NULL DEFAULT '',
    outcome     TEXT NOT NULL DEFAULT '',
    details     TEXT NOT NULL DEFAULT ''
);
"""


def db_path(run_dir: str, mode: str | None = None) -> str:
    """Keep one database per project and preserve existing Loose workspaces."""
    tight = os.path.join(run_dir, "workspace", "workspace.db")
    loose = os.path.join(run_dir, "loose", "workspace.db")
    if os.path.isfile(tight):
        return tight
    if os.path.isfile(loose) or mode == "loose":
        return loose
    return tight


@contextlib.contextmanager
def _connect(run_dir: str, mode=None):
    path = db_path(run_dir, mode)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    conn = sqlite3.connect(path, timeout=15.0)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA busy_timeout=10000;")
        conn.execute("PRAGMA foreign_keys=ON;")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(run_dir: str, mode: str | None = None) -> str:
    """Create the WAL-mode SQLite workspace DB and starter tables (idempotent)."""
    os.makedirs(run_dir, exist_ok=True)
    # Serialize first-time WAL setup across parallel survey/panel calls.
    with locks.FileLock(os.path.join(run_dir, ".workspace-init.lock")):
        with _connect(run_dir, mode) as conn:
            conn.executescript(_STARTER_SCHEMA)
    return db_path(run_dir)


def db_exec(run_dir: str, sql: str, params: tuple = ()) -> dict[str, Any]:
    """Execute arbitrary SQL (DDL, DML, or SELECT) safely in WAL mode."""
    init_db(run_dir)
    with _connect(run_dir) as conn:
        cur = conn.cursor()
        # Allow multi-statement scripts when no params are bound and ';' splits statements
        stripped = sql.strip()
        if not params and ";" in stripped.rstrip(";"):
            conn.executescript(stripped)
            return {"ok": True, "rows": [], "rowcount": cur.rowcount}
        cur.execute(stripped, params)
        if cur.description:
            cols = [d[0] for d in cur.description]
            rows = [dict(zip(cols, r)) for r in cur.fetchall()]
            return {"ok": True, "columns": cols, "rows": rows, "rowcount": len(rows)}
        conn.commit()
        return {"ok": True, "rows": [], "rowcount": cur.rowcount, "lastrowid": cur.lastrowid}


def _db_stats(path: str) -> tuple[float, int]:
    """Return (latest_mtime, total_bytes) across workspace.db and its WAL sidecar."""
    mtime = 0.0
    size = 0
    for p in (path, path + "-wal"):
        try:
            st = os.stat(p)
            mtime = max(mtime, st.st_mtime)
            size += st.st_size
        except OSError:
            pass
    return mtime, size


@contextlib.contextmanager
def _connect_ro(path: str):
    """Read-only SQLite connection safe alongside active WAL writers."""
    uri = Path(path).absolute().as_uri() + "?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=5.0)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA busy_timeout=5000;")
        yield conn
    finally:
        conn.close()


def _safe_cell(val: Any) -> Any:
    if val is None or isinstance(val, (str, int, float, bool)):
        return val
    if isinstance(val, (bytes, bytearray)):
        return f"<blob {len(val)} bytes>"
    return str(val)


def db_summary(run_dir: str) -> dict[str, Any]:
    """Read-only summary of tables, row counts, and mtime for live UI updates."""
    path = db_path(run_dir)
    if not os.path.isfile(path):
        return {"exists": False, "path": path, "tables": [], "total_rows": 0, "updated_at": 0.0, "size_bytes": 0}
    updated_at, size_bytes = _db_stats(path)
    try:
        with _connect_ro(path) as conn:
            tbls = [
                r["name"]
                for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
                ).fetchall()
            ]
            tables = []
            total = 0
            for t in tbls:
                safe_t = t.replace('"', '""')
                cnt = conn.execute(f'SELECT COUNT(*) AS c FROM "{safe_t}"').fetchone()["c"]
                tables.append({"name": t, "rows": int(cnt)})
                total += int(cnt)
            return {
                "exists": True,
                "path": path,
                "tables": tables,
                "total_rows": total,
                "updated_at": updated_at,
                "size_bytes": size_bytes,
            }
    except sqlite3.Error:
        return {"exists": True, "path": path, "tables": [], "total_rows": 0, "updated_at": updated_at, "size_bytes": size_bytes}


def db_inspect(run_dir: str, table: str = "", limit: int = 80, search: str = "") -> dict[str, Any]:
    """Read-only table & row snapshot of workspace.db for the live UI inspector."""
    path = db_path(run_dir)
    if not os.path.isfile(path):
        return {
            "exists": False,
            "path": path,
            "updated_at": 0.0,
            "size_bytes": 0,
            "tables": [],
            "total_rows": 0,
            "active_table": "",
            "columns": [],
            "rows": [],
            "matched_rows": 0,
            "schema_sql": "",
        }
    updated_at, size_bytes = _db_stats(path)
    limit = max(1, min(500, int(limit or 80)))
    q = (search or "").strip().lower()
    starter = {"kv", "messages", "notes", "experiments"}
    try:
        with _connect_ro(path) as conn:
            meta_rows = conn.execute(
                "SELECT name, sql FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
            ).fetchall()
            tables: list[dict[str, Any]] = []
            total = 0
            sql_by_name: dict[str, str] = {}
            for r in meta_rows:
                tname = r["name"]
                safe_t = tname.replace('"', '""')
                cnt = int(conn.execute(f'SELECT COUNT(*) AS c FROM "{safe_t}"').fetchone()["c"])
                cols = [c["name"] for c in conn.execute(f'PRAGMA table_info("{safe_t}")').fetchall()]
                tables.append({
                    "name": tname,
                    "rows": cnt,
                    "columns": cols,
                    "custom": tname not in starter,
                })
                sql_by_name[tname] = r["sql"] or ""
                total += cnt

            names = [t["name"] for t in tables]
            active = table if table in names else ""
            if not active and tables:
                # Prefer first non-empty table, else first table
                non_empty = [t["name"] for t in tables if t["rows"] > 0]
                active = non_empty[0] if non_empty else tables[0]["name"]

            columns: list[str] = []
            rows_out: list[dict[str, Any]] = []
            matched = 0
            if active:
                safe_a = active.replace('"', '""')
                columns = next((t["columns"] for t in tables if t["name"] == active), [])
                fetch_cap = limit * 5 if q else limit
                try:
                    cur = conn.execute(f'SELECT * FROM "{safe_a}" ORDER BY rowid DESC LIMIT ?', (fetch_cap,))
                except sqlite3.Error:
                    cur = conn.execute(f'SELECT * FROM "{safe_a}" LIMIT ?', (fetch_cap,))
                cols = [d[0] for d in cur.description] if cur.description else columns
                columns = cols
                for raw in cur.fetchall():
                    obj = {c: _safe_cell(raw[i]) for i, c in enumerate(cols)}
                    if q:
                        if not any(q in str(v).lower() for v in obj.values() if v is not None):
                            continue
                    matched += 1
                    if len(rows_out) < limit:
                        rows_out.append(obj)

            return {
                "exists": True,
                "path": path,
                "updated_at": updated_at,
                "size_bytes": size_bytes,
                "tables": tables,
                "total_rows": total,
                "active_table": active,
                "columns": columns,
                "rows": rows_out,
                "matched_rows": matched if q else next((t["rows"] for t in tables if t["name"] == active), len(rows_out)),
                "schema_sql": sql_by_name.get(active, ""),
            }
    except sqlite3.Error as exc:
        return {
            "exists": True,
            "path": path,
            "updated_at": updated_at,
            "size_bytes": size_bytes,
            "tables": [],
            "total_rows": 0,
            "active_table": "",
            "columns": [],
            "rows": [],
            "matched_rows": 0,
            "schema_sql": "",
            "error": str(exc),
        }


# ---------------------------------------------------------------------------
# Subcommands
# ---------------------------------------------------------------------------

async def referee(run_dir: str, proof_file: str, config: dict, branch: str = "main") -> dict:
    """A fresh-context independent referee on a draft; the Loose prover asks for it with verify --draft."""
    from shared.model_runner import make_claude_options
    from pipeline import TokenTracker
    from shared import proof_writeup
    from shared import roles

    run_dir = os.path.abspath(run_dir)
    vdir = os.path.join(run_dir, "loose", "self_checks")
    os.makedirs(vdir, exist_ok=True)
    # Reserve the report file atomically: concurrent drafts must never share one and read each other's verdict.
    idx = len([f for f in os.listdir(vdir) if f.startswith("verify_") and f.endswith(".md")]) + 1
    while True:
        report_file = os.path.join(vdir, f"verify_{idx}.md")
        try:
            os.close(os.open(report_file, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
            break
        except FileExistsError:
            idx += 1
    ver_role = roles.apply_tier(config, (config.get("loose") or {}).get("verifier") or {}, default_tier="architect")
    claude_opts = make_claude_options(config.get("claude") or {}, run_dir)
    tracker = TokenTracker(run_dir, str(ver_role.get("model") or claude_opts.get("model") or ""))
    passed, report = await proof_writeup.run_independent_verifier(
        output_dir=run_dir, problem_file=os.path.join(run_dir, "problem.tex"), proof_file=proof_file,
        report_file=report_file, prompts_dir=os.path.join(REPO_ROOT, "prompts"), config=config,
        claude_opts=claude_opts, role_cfg=ver_role, tracker=tracker, call_name=f"loose_self_verify_{idx}")
    verdict = "PASS" if passed else "FAIL"
    record_milestone(run_dir, "verify_pass" if passed else "verify_fail", f"Self-verify #{idx}: {verdict}",
                     report_file, branch=branch)
    return dict(verdict=verdict, report_file=report_file, report=report[:4000])
