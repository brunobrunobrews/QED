"""Weekly remaining-quota brakes for a Harness project and its attached children."""
import datetime
import json
import os
from pathlib import Path
import threading
import time

import projects
import subproject_manager as manager


def rules(cfg):
    usage = cfg.get("usage_limit") or {}
    if not isinstance(usage, dict):
        raise ValueError("Invalid usage limit settings.")
    limits = usage.get("weekly_brakes", {})
    if not isinstance(limits, dict) or any(
        not isinstance(key, str) or not all(key.partition("/")) or
        type(value) is not int or not 1 <= value <= 100
        for key, value in limits.items()
    ):
        raise ValueError("Weekly brakes need a provider/model and a whole percentage from 1 to 100.")
    return limits


def _valid(percent, reset, now):
    return (type(percent) in (float, int) and 0 <= percent <= 100
            and type(reset) in (float, int) and now < reset <= now + 8 * 86400)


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
                        if (not self.last or sample["observed"] > self.last["observed"]
                                or (sample["observed"] == self.last["observed"]
                                    and sample["remaining"] < self.last["remaining"])):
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


def tree_root(path):
    seen = set()
    while path not in seen:
        seen.add(path)
        parent, _ = manager.parent_request(path, waiting_only=False)
        if not parent:
            break
        path = parent
    return path


def assigned(quick):
    return {str(quick[k[:-9] + "_provider"]) + "/" + v: quick[k[:-9]]
            for k, v in quick.items() if k.endswith("_model_id") and v}


def snapshot(cfg, path=None, *, monitor=False):
    """Combine attached projects. A disabled model never borrows a sibling model's rule."""
    local = rules(cfg)
    other = {}
    names = {}
    members = [path]
    if path:
        root = tree_root(path)
        members = [root, *manager.descendants(root)]
    for member in members:
        settings = cfg if member == path else projects.config(member)
        if member != path:
            for key, percent in rules(settings).items():
                other[key] = max(other.get(key, 0), percent)
        names.update(assigned(projects.quick(settings)))
        if member and projects.running(member):
            for call in projects.heartbeat(member).get("active", []):
                if call.get("provider") and call.get("model"):
                    names.setdefault(call["provider"] + "/" + call["model"], call["model"])
    watched = {key: max(local.get(key, 0), other.get(key, 0))
               for key in names if key in local or key in other}
    if monitor and not watched:
        return {}
    meters = readings(watched if monitor else names)
    rows = []
    hit = None
    for key in sorted(set(names) | set(local) | set(other)):
        label = names.get(key, key.split("/", 1)[1])
        meter = meters.get(key)
        threshold = watched.get(key)
        if threshold and meter and meter["remaining"] <= threshold and not hit:
            hit = (f'{label} has {meter["remaining"]:g}% weekly quota remaining '
                   f'(brake at {threshold}%). Safe Stop applies to the entire project tree.')
        rows.append(dict(key=key, label=label, assigned=key in names, meter=meter,
                         other=other.get(key), threshold=threshold))
    return {"models": rows, "hit": hit}


def reason(path):
    report = snapshot(projects.config(path), path, monitor=True)
    # The runner never polls providers. Share already observed readings with the Chair.
    import subprojects
    try:
        now = time.time()
        target = Path(path, ".research-quota.json")
        meters = {row["key"]: dict(threshold=row["threshold"], reading=row.get("meter"))
                  for row in report.get("models", []) if row["threshold"]}
        if meters or target.exists():
            saved = subprojects.read_object(target)
            if saved.get("meters") != meters or now - saved.get("ts", 0) >= 60:
                subprojects.write(target, dict(ts=now, meters=meters))
    except (OSError, ValueError, TypeError):
        pass  # Diagnostics must never block a brake.
    return report.get("hit")
