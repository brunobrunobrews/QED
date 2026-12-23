"""Execution runtime: errors, heartbeat, active call tracking, resumable sessions,
quota waits, and CLI process tree management.

Layer 1 (kernel): shared across Claude, Codex, and Gemini adapters.
"""
from __future__ import annotations

import asyncio
from contextvars import ContextVar
from datetime import datetime, timedelta
import glob
import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import time
import uuid

from shared.locks import replace_file
from shared import prompt_text
from shared import provider_sessions as sessions
from shared import safe_stop


def _hook(name: str, fallback):
    """Honor test patches applied to the ``model_runner`` facade when loaded."""
    mr = sys.modules.get("shared.model_runner")
    return getattr(mr, name, fallback) if mr is not None else fallback


# The account's usage or quota is spent (as opposed to a passing error). Retrying is
# pointless until it resets, so the run stops cleanly and resumes on Continue.
# Plain "rate limit" / 429 is left out on purpose: it passes and is retried.
_USAGE_LIMIT = re.compile(
    r"usage limit|limit reached|hit your [\w -]{0,20}limit|you've reached your|weekly limit|"
    r"quota|resource[_ ]exhausted|credit balance|out of credits|insufficient credits|"
    r"limit will reset|resets?( at| in)? \d", re.I)


def is_usage_limit(*texts) -> bool:
    return any(t and _USAGE_LIMIT.search(str(t)) for t in texts)


class ModelRunnerError(Exception):
    """Raised when a model runner encounters a fatal error.

    Attributes:
        provider: The model provider (claude, codex, gemini).
        error_type: Category of error (subprocess_error, non_zero_exit, json_parse_error, empty_response).
        message: Human-readable error message.
        exit_code: Process exit code (if applicable).
        stderr: Stderr output from the CLI (if any).
        stdout: Raw stdout (for debugging).
    """

    def __init__(
        self,
        provider: str,
        error_type: str,
        message: str,
        exit_code: int | None = None,
        stderr: str = "",
        stdout: str = "",
    ):
        self.provider = provider
        self.error_type = error_type
        self.exit_code = exit_code
        self.stderr = stderr
        self.stdout = stdout
        super().__init__(message)

    def __str__(self):
        parts = [f"[{self.provider}] {self.error_type}: {self.args[0]}"]
        if self.exit_code is not None:
            parts.append(f"exit_code={self.exit_code}")
        if self.stderr:
            # Truncate stderr for display
            stderr_preview = self.stderr[:500] + ("..." if len(self.stderr) > 500 else "")
            parts.append(f"stderr={stderr_preview!r}")
        return " | ".join(parts)

    @property
    def policy_refusal(self) -> bool:
        """Some CLIs wrap a refusal in a generic turn_failed error."""
        message = str(self.args[0]).lower() if self.args else ""
        return (self.error_type in {"invalid_prompt", "content_policy_violation", "policy_violation"}
                or any(tag in message for tag in ("usage policy", "content policy", "invalid_prompt",
                                                  "prompt was flagged", "content_policy_violation")))

    def full_details(self) -> str:
        """Return full error details for logging to file."""
        lines = [
            f"# Model Runner Error",
            f"",
            f"**Provider:** {self.provider}",
            f"**Error Type:** {self.error_type}",
            f"**Message:** {self.args[0]}",
        ]
        if self.exit_code is not None:
            lines.append(f"**Exit Code:** {self.exit_code}")
        if self.stderr:
            lines.extend(["", "## Stderr", "```", self.stderr, "```"])
        if self.stdout:
            lines.extend(["", "## Stdout (first 2000 chars)", "```", self.stdout[:2000], "```"])
        return "\n".join(lines)



class UsageLimitError(ModelRunnerError):
    """The provider's usage limit or quota is spent; the run should stop, not retry."""


class OutOfRoomError(ModelRunnerError):
    """A response used its whole output allowance before its final answer, even after retries."""


_OUT_OF_ROOM = re.compile(r"max_output_tokens|max_tokens|output token (?:maximum|limit)", re.I)


def ran_out_of_room(exc: ModelRunnerError) -> bool:
    return any(t and _OUT_OF_ROOM.search(str(t)) for t in (exc.args[0], (exc.stderr or "")[-2000:], (exc.stdout or "")[-2000:]))


USAGE_LIMIT_FILE = "usage_limit.json"

# ---------------------------------------------------------------------------
# Heartbeat: which agent calls are in flight, written to <run>/heartbeat.json
# every few seconds and at each call's start and end. The UI reads it to tell
# a live run from a stuck or dead one, and to show who is doing what.
# ---------------------------------------------------------------------------

HEARTBEAT_FILE = "heartbeat.json"
_ACTIVE: dict[int, dict] = {}
_RECENT: list[dict] = []
_HB = {"dir": "", "stage": "", "seq": 0}


# What this runner supports live; the UI reads these flags from the heartbeat.
CAPABILITIES = ("method_watch", "watcher_effort", "decision_guidance", "live_effort", "live_agents", "abort_safe_stop", "safe_stop", "loose_checkpoint", "live_timing",
                "live_branches", "live_plan_budget", "live_strategy_controls")


def run_dir() -> str:
    """The run folder this process works in ("" outside a run)."""
    return _HB.get("dir") or ""


def run_id(root: str | None = None) -> str | None:
    """This launch's identity; None outside a run, or when ``root`` is another folder."""
    run = _HB.get("switch_run")
    if not run or (root is not None and str(root) != str(_HB.get("dir"))):
        return None
    return run


def active_calls() -> dict[int, dict]:
    """The calls in flight in this process."""
    return _hook("_ACTIVE", _ACTIVE)


def branch() -> str:
    """The parallel branch of the calling task ("" for a single line)."""
    return _branch()


def _branch() -> str:
    # The orchestrator keeps the branch in a context variable; read it without importing it.
    var = getattr(sys.modules.get("modes.tight.prover"), "CURRENT_BRANCH", None)
    try:
        return var.get() or "" if var is not None else ""
    except LookupError:
        return ""


def write_heartbeat(ended: str = "") -> None:
    if not _HB["dir"]:
        return
    data = {"pid": os.getpid(), **dict.fromkeys(CAPABILITIES, True), "switch_run": _HB.get("switch_run"),
            "ts": time.time(), "at": datetime.now().isoformat(timespec="seconds"),
            "stage": _HB["stage"], "active": list(_hook("_ACTIVE", _ACTIVE).values()), "recent": _RECENT[-30:],
            "waiting_until": _HB.get("waiting_until") or 0}
    if ended:
        data["ended"] = ended
        data["methodologist_auto"] = bool(_HB.get("methodologist_auto"))
    path = os.path.join(_HB["dir"], HEARTBEAT_FILE)
    try:
        with open(path + ".tmp", "w", encoding="utf-8") as f:
            json.dump(data, f)
        replace_file(path + ".tmp", path)
    except OSError:
        pass


def set_stage(stage: str) -> None:
    _HB["stage"] = stage
    _hook('write_heartbeat', write_heartbeat)()


def set_run_dir(output_dir: str, *, loose=False, methodologist_auto=False) -> None:
    """The run folder: heartbeat, resumable sessions and the usage-limit note live there."""
    _HB["dir"] = output_dir
    _HB["switch_run"] = safe_stop.launch_id(loose=loose)
    _HB["methodologist_auto"] = methodologist_auto


async def heartbeat_loop(output_dir: str, every: float = 5.0, *, maintenance=None) -> None:
    """Beat until cancelled (the pipeline runs it beside its stages)."""
    _HB["dir"] = output_dir
    while True:
        _hook('write_heartbeat', write_heartbeat)()
        if maintenance:
            maintenance(output_dir)
        await asyncio.sleep(every)


def _call_started(provider: str, role_cfg: dict, call_name: str) -> int:
    from shared import agent_runner
    _HB["seq"] += 1
    k = _HB["seq"]
    _hook("_ACTIVE", _ACTIVE)[k] = {"activity": agent_runner.current_activity(), "call": call_name or provider, "provider": provider,
                  "model": role_cfg.get("model") or "", "effort": role_cfg.get("reasoning_effort")
                  or role_cfg.get("thinking_level") or "", "branch": _branch(), "started": time.time()}
    _hook('write_heartbeat', write_heartbeat)()
    return k


def _call_ended(k: int, outcome: str) -> None:
    c = _hook("_ACTIVE", _ACTIVE).pop(k, None)
    if c:
        c.update(ended=time.time(), outcome=outcome)
        _RECENT.append(c)
        del _RECENT[:-30]
    _hook('write_heartbeat', write_heartbeat)()


# ---------------------------------------------------------------------------
# A usage limit is not fatal.
#
# 1. Every Claude call runs in a session whose id is chosen up front and noted in
#    <run>/resumable_calls.json until the call succeeds. A call cut short by a
#    limit, a crash or a Stop is resumed (claude --resume) the next time the same
#    call starts with the same prompt, so its finished turns are not paid twice.
# 2. When a limit hits, run_model_for_agent waits until the provider says it
#    resets (usage_limit.on_limit: wait, the default) and then retries the call:
#    the run pauses instead of ending. A reset further away than
#    usage_limit.max_wait_hours (a weekly limit) still stops the run cleanly.
# ---------------------------------------------------------------------------

RESUME_FILE = "resumable_calls.json"


_RESUME_LOCK = threading.Lock()
_GEMINI_HOME_LOCK = threading.Lock()
DEFAULT_CALL_TIMEOUT = 28800  # 8 hr default wall-clock guard per CLI call (0 = unlimited)


def _resume_path() -> str:
    return os.path.join(_HB["dir"], RESUME_FILE) if _HB["dir"] else ""


def _resume_load() -> dict:
    try:
        with open(_resume_path(), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _resume_save(data: dict) -> None:
    path = _resume_path()
    if not path:
        return
    try:
        tmp = f"{path}.tmp.{os.getpid()}.{threading.get_ident()}"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1)
        replace_file(tmp, path)
    except OSError:
        pass


def _resume_key(call_name: str, prompt: str, instructions: str | None) -> str:
    # Per-turn mailbox names must not change the resumable session identity.
    prompt = re.sub(r"\.qed-message-[0-9a-f]{32}\.md", ".qed-message.md", prompt)
    prompt = re.sub(r"board/live/[0-9a-f]{32}\.json", "board/live/turn.json", prompt)
    prompt = re.sub(r"qed-turn-[a-z0-9_]+", "qed-turn-current", prompt)
    turn = sessions.CURRENT.get()
    generation = turn.generation if turn else ""
    h = hashlib.sha1((generation + prompt + "\0" + (instructions or "")).encode("utf-8", "replace")).hexdigest()[:16]
    return f"{call_name or 'claude'}|{h}"


def resumable_session(key: str) -> str:
    with _RESUME_LOCK:
        return (_resume_load().get(key) or {}).get("session", "")


def note_session(key: str, session: str, call_name: str = "") -> None:
    with _RESUME_LOCK:
        data = _resume_load()
        data[key] = {"session": session, "call": call_name, "at": datetime.now().isoformat(timespec="seconds")}
        _resume_save(data)


# Codex and Gemini cannot take a session id up front. Their calls are noted at the
# start (no session yet); Codex's id is noted as soon as its stream prints it, and
# Gemini's is looked up in its chat files when the call is resumed. When no session
# can be found, a fresh call receives the saved-work reminder with the original task.
def _checkpoint_prompt(prompt):
    return prompt_text.load("shared/resume#checkpoint") + "\n\n" + prompt


def note_ran_out(call_name: str) -> None:
    """The call's next attempt, now or after a restart, is told why nothing was received."""
    with _RESUME_LOCK:
        data = _resume_load()
        keys = [k for k in data if k.rpartition("|")[0] == call_name]
        if keys:
            data[max(keys, key=lambda k: data[k].get("at", ""))]["ran_out"] = True
            _resume_save(data)


def resumable_entry(key: str) -> dict:
    with _RESUME_LOCK:
        return dict(_resume_load().get(key) or {})


def _resume_text(prompt, saving, resume, prev):
    text = _resumed(prompt, saving, resume, prev)
    return text + "\n\n" + prompt_text.load("shared/resume#room") if prev and prev.get("ran_out") else text


def _resumed(prompt, saving, resume, prev):
    if saving:
        return prompt
    if resume:
        message = prompt_text.load("shared/resume#session")
        inbox_marker = "\nThe live inbox is "
        if inbox_marker in prompt:
            message += inbox_marker + prompt.rsplit(inbox_marker, 1)[1]
        mailboxes = re.findall(r"\.qed-message-[0-9a-f]{32}\.md", prompt)
        from shared import live_mail
        inbox = live_mail.CURRENT.get()
        if inbox and inbox.name in prompt:
            message += live_mail.guidance(inbox)
        if mailboxes:
            message += "\n" + prompt_text.load("shared/investigations#mailbox", file=mailboxes[-1])
        return message
    if prev:
        return _checkpoint_prompt(prompt)
    return prompt


def note_call(key: str, provider: str, call_name: str, prompt: str) -> dict:
    """Note a Codex/Gemini call at its start; returns the entry left by an interrupted run, if any."""
    with _RESUME_LOCK:
        data = _resume_load()
        prev = data.get(key)
        data[key] = {**(prev or {}), "provider": provider, "call": call_name, "marker": prompt_marker(prompt),
                     "started": (prev or {}).get("started") or time.time(),
                     "at": datetime.now().isoformat(timespec="seconds")}
        _resume_save(data)
        return prev or {}


def set_session(key: str, session: str) -> None:
    with _RESUME_LOCK:
        data = _resume_load()
        if key in data:
            data[key]["session"] = session
            _resume_save(data)


def prompt_marker(prompt: str) -> str:
    """A plain run of the prompt's text, to recognise its session file (JSON escapes nothing in it)."""
    runs = re.findall(r"[A-Za-z0-9 ,.:;()_-]{40,}", prompt or "")
    return max(runs, key=len)[:80].strip() if runs else ""


def find_gemini_session(marker: str, since: float, homes: list[str]) -> str:
    """The id of the Gemini session whose chat file holds ``marker`` (started after ``since``)."""
    if not marker:
        return ""
    best = ("", 0.0)
    for home in homes:
        for path in glob.glob(os.path.join(home, ".gemini", "tmp", "*", "chats", "*.json")):
            try:
                mtime = os.path.getmtime(path)
                if mtime < since - 5:
                    continue
                text = open(path, encoding="utf-8", errors="replace").read()
            except OSError:
                continue
            if marker not in text:
                continue
            m = re.search(r'"sessionId"\s*:\s*"([0-9a-fA-F-]{8,})"', text)
            if m and mtime > best[1]:
                best = (m.group(1), mtime)
    return best[0]


def drop_session(key: str) -> None:
    with _RESUME_LOCK:
        data = _resume_load()
        if data.pop(key, None) is not None:
            _resume_save(data)


_TZ_ABBR = {"PT": "America/Los_Angeles", "PST": "America/Los_Angeles", "PDT": "America/Los_Angeles",
            "ET": "America/New_York", "EST": "America/New_York", "EDT": "America/New_York",
            "UTC": "UTC", "GMT": "UTC"}
_WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def limit_reset_time(message: str, now: datetime | None = None) -> datetime | None:
    """When the provider says the limit resets, as a local naive datetime (None if it does not say)."""
    text = message or ""
    now = now or datetime.now()
    m = re.search(r"\b(?:in|after)\s+(?:(\d+)\s*h(?:ours?|rs?)?)?\s*(?:(\d+)\s*m(?:in(?:utes?)?)?)?", text, re.I)
    if m and (m.group(1) or m.group(2)):
        return now + timedelta(hours=int(m.group(1) or 0), minutes=int(m.group(2) or 0))
    m = re.search(r"(?:resets?|reset at|try again|available)\D{0,12}?"
                  r"(?:(mon|tue|wed|thu|fri|sat|sun)[a-z]*,?\s+)?"
                  r"(\d{1,2})(?::(\d{2}))?\s*([ap]\.?m\.?)?(?:\s*\(([^)]+)\)|\s+([A-Z]{2,4})\b)?", text, re.I)
    if not m:
        return None
    day, hour, minute, ampm, tzname = m.group(1), int(m.group(2)), int(m.group(3) or 0), m.group(4), m.group(5) or m.group(6)
    if ampm:
        hour = hour % 12 + (12 if ampm.lower().startswith("p") else 0)
    elif not m.group(3):
        return None          # a bare number is not a time
    if hour > 23 or minute > 59:
        return None
    try:
        from zoneinfo import ZoneInfo
        tz = ZoneInfo(_TZ_ABBR.get((tzname or "").upper(), tzname)) if tzname else None
    except Exception:
        tz = None
    local_now = now.astimezone(tz) if tz else now
    t = local_now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if day:
        t += timedelta(days=(_WEEKDAYS.index(day.lower()[:3]) - t.weekday()) % 7)
    if t <= local_now:
        t += timedelta(days=7 if day else 1)
    return t.astimezone().replace(tzinfo=None) if tz else t


QUOTA_RETRY_FILE = ".qed-retry-quota"


def request_quota_retry(root, tokens):
    """Wake exactly the waits visible at click time, never a subsequent limit."""
    path = os.path.join(root, QUOTA_RETRY_FILE)
    temp = path + "." + uuid.uuid4().hex
    with open(temp, "w", encoding="utf8") as f:
        json.dump(tokens, f)
    replace_file(temp, path)


def _quota_retry_requested(root, token):
    if not root:
        return False
    try:
        with open(os.path.join(root, QUOTA_RETRY_FILE), encoding="utf8") as f:
            return token in json.load(f)
    except (OSError, ValueError, TypeError):
        return False


async def wait_for_quota(provider: str, message: str, config: dict | None, waited: float, hb: int | None = None) -> bool:
    """Sleep until the limit resets (plus a margin). False: do not wait (stop the run instead)."""
    from shared import settings
    s = settings.usage_limit(config)
    if s["on_limit"] != "wait":
        return False
    reset = limit_reset_time(message)
    seconds = (reset - datetime.now()).total_seconds() + 90 if reset else s["probe_minutes"] * 60
    seconds = max(60.0, seconds)
    if waited + seconds > s["max_wait_hours"] * 3600:
        return False
    until = datetime.now() + timedelta(seconds=seconds)
    note = {"provider": provider, "message": str(message), "at": datetime.now().isoformat(timespec="seconds"),
            "waiting": True, "until": until.isoformat(timespec="seconds"), "known_reset": bool(reset)}
    if _HB["dir"]:
        try:
            with open(os.path.join(_HB["dir"], USAGE_LIMIT_FILE), "w", encoding="utf-8") as f:
                json.dump(note, f)
        except OSError:
            pass
    token = uuid.uuid4().hex
    if hb in _ACTIVE:
        _ACTIVE[hb]["quota_token"] = token
        _ACTIVE[hb]["waiting_until"] = until.timestamp()
    _HB["waiting_until"] = max(_HB.get("waiting_until") or 0, until.timestamp())
    _hook('write_heartbeat', write_heartbeat)()
    print(f"[usage limit] {provider}: {str(message)[:200]} — waiting until {until:%H:%M} and then resuming",
          flush=True)
    try:
        # Poll wall-clock time in short slices so OS sleep/hibernation doesn't
        # stall resumption past the provider's quota reset timestamp.
        while True:
            rem = (until - datetime.now()).total_seconds()
            if rem <= 0:
                break
            await safe_stop.delay(min(1.0, rem))
            if _quota_retry_requested(_HB["dir"], token):
                break
    finally:
        if hb in _ACTIVE:
            _ACTIVE[hb].pop("waiting_until", None)
            _ACTIVE[hb].pop("quota_token", None)
        _HB["waiting_until"] = max((c.get("waiting_until", 0) for c in _ACTIVE.values()), default=0)
        if not _HB["waiting_until"] and _HB["dir"]:
            clear_usage_limit(_HB["dir"])
            try:
                os.remove(os.path.join(_HB["dir"], QUOTA_RETRY_FILE))
            except OSError:
                pass
        _hook('write_heartbeat', write_heartbeat)()
    return True


def record_usage_limit(output_dir: str, provider: str, message: str) -> None:
    """Leave a note in the run folder: the UI shows it, and the next start clears it."""
    if not output_dir:
        return
    try:
        os.makedirs(output_dir, exist_ok=True)
        with open(os.path.join(output_dir, USAGE_LIMIT_FILE), "w", encoding="utf-8") as f:
            json.dump({"provider": provider, "message": str(message),
                       "at": datetime.now().isoformat(timespec="seconds")}, f)
    except OSError:
        pass


def clear_usage_limit(output_dir: str) -> None:
    try:
        os.remove(os.path.join(output_dir, USAGE_LIMIT_FILE))
    except OSError:
        pass


def _limit_message(error: str, stdout: str = "") -> str:
    """The provider's own words about the limit (they usually say when it resets)."""
    try:
        data = json.loads(stdout)
        if isinstance(data, dict) and isinstance(data.get("result"), str) and data["result"].strip():
            return data["result"].strip()
    except (ValueError, TypeError):
        pass
    return str(error)



def kill_process_tree(proc) -> None:
    """Kill a CLI process and its entire child tree (Claude spawns node, agents spawn python)."""
    if proc.poll() is not None:
        return
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)],
                           capture_output=True, check=False)
        else:
            import signal
            try:
                pgid = os.getpgid(proc.pid)
                os.killpg(pgid, signal.SIGTERM)
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    os.killpg(pgid, signal.SIGKILL)
            except OSError:
                proc.kill()
    except OSError:
        pass


class _CallProcess:
    """One dispatch owns one CLI at a time, including retries in worker threads."""
    def __init__(self):
        self.lock = threading.Lock()
        self.stopped = False
        self.proc = None

    def stop(self):
        with self.lock:
            self.stopped = True
            if self.proc is not None and self.proc.poll() is None:
                kill_process_tree(self.proc)
                self.proc.wait(timeout=10)


_call_process = ContextVar("call_process", default=None)


def _spawn_cli(cmd, **options):
    owner = _call_process.get()
    if owner is None:
        return subprocess.Popen(cmd, **options)
    with owner.lock:
        if owner.stopped:
            raise asyncio.CancelledError()
        owner.proc = subprocess.Popen(cmd, **options)
        return owner.proc

