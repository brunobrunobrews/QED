"""Weekly remaining-quota brake rules and provider meter readings (core runtime)."""
from __future__ import annotations

import datetime
import json
import os
from pathlib import Path
import threading
import time


def rules(cfg):
    usage = (cfg or {}).get("usage_limit") or {}
    if not isinstance(usage, dict):
        raise ValueError("Invalid usage limit settings.")
    limits = usage.get("weekly_brakes", {})
    if not isinstance(limits, dict) or any(
        not isinstance(key, str) or not all(key.partition("/"))
        or type(value) is not int or not 1 <= value <= 100
        for key, value in limits.items()
    ):
        raise ValueError("Weekly brakes need a provider/model and a whole percentage from 1 to 100.")
    return limits


def _valid(percent, reset, now):
    return (
        type(percent) in (float, int)
        and 0 <= percent <= 100
        and type(reset) in (float, int)
        and now < reset <= now + 8 * 86400
    )


def _weekly(line, now):
    """Accept only Codex's own token events. Weekly can be either window."""
    try:
        event = json.loads(line)
        payload = event["payload"]
        if event["type"] != "event_msg" or payload["type"] != "token_count":
            return None
        rates = payload["rate_limits"]
        if rates.get("limit_id") not in ("codex", None):
            return None
        stamp = datetime.datetime.fromisoformat(event["timestamp"]).timestamp()
        if not now - 7 * 86400 < stamp <= now + 60:
            return None
        for name in ("primary", "secondary"):
            window = rates.get(name) or {}
            if window.get("window_minutes") != 10080:
                continue
            used, reset = window.get("used_percent"), window.get("resets_at")
            if _valid(used, reset, now) and reset <= stamp + 8 * 86400:
                return dict(remaining=round(100 - used, 6), reset=reset, observed=stamp, source="Codex account")
    except (KeyError, ValueError, TypeError, AttributeError, OSError, OverflowError):
        pass
    return None


class CodexMeter:
    """Read only the newest usage events. Keep no conversation text in the cache."""

    def __init__(self):
        self.lock = threading.Lock()
        self.checked = 0
        self.last = None
        self.seen = {}

    def read(self):
        with self.lock:
            now = time.time()
            if self.last and self.last["reset"] <= now:
                self.last = None
            if now < self.checked + 4:
                return self.last
            self.checked = now
            home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
            files = []
            for path in (home / "sessions").glob("*/*/*/*.jsonl"):
                try:
                    stat = path.stat()
                    if stat.st_mtime > (self.last or {}).get("observed", now - 7 * 86400) - 60:
                        files.append((stat.st_mtime_ns, stat.st_size, path))
                except OSError:
                    continue
            for modified, size, path in sorted(files, reverse=True):
                if self.last and modified / 1e9 < self.last["observed"] - 60:
                    break
                if self.seen.get(path) == (modified, size):
                    continue
                try:
                    with path.open("rb") as stream:
                        stream.seek(max(0, size - 2_000_000))
                        lines = stream.read(2_000_000).splitlines()
                except OSError:
                    continue
                self.seen[path] = (modified, size)
                for line in reversed(lines):
                    if b'"rate_limits"' not in line or b'"token_count"' not in line:
                        continue
                    sample = _weekly(line, now)
                    if sample:
                        if (
                            not self.last
                            or sample["observed"] > self.last["observed"]
                            or (
                                sample["observed"] == self.last["observed"]
                                and sample["remaining"] < self.last["remaining"]
                            )
                        ):
                            self.last = sample
                        break
            return self.last


_codex = CodexMeter()


def readings(models):
    """Providers without native telemetry can publish weekly percentages locally."""
    result = {}
    now = time.time()
    try:
        feed = json.loads((Path.home() / ".qed" / "weekly_quota.json").read_text("utf8"))
    except (OSError, ValueError):
        feed = {}
    account = _codex.read() if any(k.startswith("codex/") for k in models) else None
    for key in models:
        if key.startswith("codex/"):
            result[key] = account
            continue
        value = feed.get(key) if isinstance(feed, dict) else None
        if isinstance(value, dict) and _valid(value.get("remaining"), value.get("reset"), now):
            result[key] = dict(remaining=value["remaining"], reset=value["reset"], source="Local meter")
    return result
