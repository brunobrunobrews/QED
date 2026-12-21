"""Codex CLI turn receipts are cumulative for one thread, including cached input.

Only metering metadata is retained. Never infer session membership from agent
names, rising token totals or nearby timestamps alone.
"""
import hashlib
import json
import os
import threading
from datetime import datetime
from functools import lru_cache
from pathlib import Path

FIELDS = ("input_tokens", "cached_input_tokens", "output_tokens")
_LOCK = threading.Lock()


def meter(thread, usage):
    values = [usage.get(k, 0) for k in FIELDS]
    if not isinstance(thread, str) or not thread or not all(type(x) is int and x >= 0 for x in values):
        return {}
    return dict(thread=hashlib.sha256(thread.encode()).hexdigest(), totals=values)


def incremental(calls, receipt):
    thread = receipt["thread"]
    last = next((j["codex_meter"]["totals"] for j in reversed(calls)
                 if (j.get("codex_meter") or {}).get("thread") == thread), [0, 0, 0])
    delta = [a-b for a,b in zip(receipt["totals"], last)]
    # A reset isn't negative work. A new counter starts a new baseline.
    total, cached, output = receipt["totals"] if min(delta) < 0 else delta
    cached = min(total, cached)
    return dict(input_tokens=total-cached, cache_read_tokens=cached, output_tokens=output,
                codex_meter=receipt)


@lru_cache(maxsize=2048)
def _owner(path):
    with path.open("rb") as f:
        head = json.loads(f.readline()).get("payload") or {}
    return os.path.normcase(head.get("cwd") or ""), head.get("id")


@lru_cache(maxsize=512)
def _events(path, size, modified):
    result = []
    with path.open("rb") as f:
        for raw in f:
            if b'"token_count"' not in raw:
                continue
            try:
                event = json.loads(raw)
                payload = event["payload"]
                if event["type"] != "event_msg" or payload["type"] != "token_count":
                    continue
                totals = payload["info"]["total_token_usage"]
                values = tuple(totals[k] for k in FIELDS)
                if not all(type(n) is int and n >= 0 for n in values):
                    continue
                result.append((datetime.fromisoformat(event["timestamp"]).timestamp(), values))
            except (KeyError, ValueError, TypeError, OverflowError, OSError):
                continue
    return result


def _find(out, wanted):
    # Only read token events from this project's rollouts. Do not scan an
    # unrelated conversation body or import events from another project.
    root = Path(out).resolve()
    home = Path(os.environ.get("CODEX_HOME") or Path.home()/".codex")/"sessions"
    found = {}
    earliest = min(wanted.values()) - 90
    for path in home.glob("*/*/*/*.jsonl"):
        try:
            stat = path.stat()
            if stat.st_mtime < earliest:
                continue
            folder, thread = _owner(path)
            if not thread or folder != os.path.normcase(str(root)):
                continue
            for stamp, (gross, cached, output) in _events(path, stat.st_size, stat.st_mtime_ns):
                key = (gross, output)
                if key in wanted and abs(wanted[key]-stamp) <= 90:
                    found.setdefault(key, set()).add((thread, cached))
        except (ValueError, TypeError, AttributeError, OSError):
            continue
    return {key: next(iter(values)) for key,values in found.items() if len(values)==1}


def restore(out, calls):
    """Return a corrected copy. Unmatched or ambiguous old receipts stay intact."""
    wanted = {}
    duplicates = set()
    for row in calls:
        if (not isinstance(row, dict) or row.get("provider") != "codex" or row.get("codex_meter")
                or row.get("cache_read_tokens") or not row.get("input_tokens")):
            continue
        key = (row["input_tokens"], row.get("output_tokens", 0))
        if not all(type(v) is int for v in key):
            continue
        if key in wanted:
            duplicates.add(key)
        try:
            wanted[key] = datetime.fromisoformat(row["timestamp"]).timestamp()
        except (KeyError, TypeError, ValueError, OSError, OverflowError):
            continue
    for key in duplicates:
        wanted.pop(key, None)
    if not wanted:
        return calls
    with _LOCK:
        matches = _find(out, wanted)
    if not matches:
        return calls
    result = []
    for row in calls:
        if not isinstance(row, dict):
            continue
        key = (row.get("input_tokens"), row.get("output_tokens", 0))
        if row.get("provider") == "codex" and not row.get("codex_meter") and key in matches:
            thread, cached = matches[key]
            m = meter(thread, dict(zip(FIELDS, [key[0], cached, key[1]])))
            row = dict(row, **incremental(result, m))
        result.append(row)
    return result
