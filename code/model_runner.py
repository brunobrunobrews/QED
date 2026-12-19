#!/usr/bin/env python3
"""Unified multi-model runner for Claude, Codex, and Gemini.

Provides async wrappers around each provider's CLI, returning response text
and feeding token usage into the pipeline's TokenTracker.

All three providers are invoked via their respective CLIs (subprocess),
wrapped in ``asyncio`` executors so the main event loop stays non-blocking.
"""

import prompt_text
import provider_sessions as sessions
import asyncio
from contextvars import ContextVar
import model_handoff
from locks import replace_file
import safe_stop
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import glob
import time
import uuid
from datetime import datetime, timedelta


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


# ---------------------------------------------------------------------------
# Claude wrapper
# ---------------------------------------------------------------------------

CLAUDE_MODEL = "claude-fable-5-2"

# --tools can re-enable code execution even in restricted mode. Intersect
# with a fixed list at launch, including for saved runs and role overrides.
DEFAULT_CLAUDE_TOOLS = ["Read", "Write", "Edit", "Glob", "Grep", "WebSearch"]


def claude_cli_flags(options: dict) -> list[str]:
    requested = options.get("tools", DEFAULT_CLAUDE_TOOLS) or []
    tools = [tool for tool in DEFAULT_CLAUDE_TOOLS if tool in requested]
    mode = options.get("permission_mode")
    flags = ["--restricted", "--strict-mcp-config", "--disable-slash-commands",
             "--permission-mode", mode if mode in ("plan", "dontAsk") else "acceptEdits",
             "--tools", ",".join(tools)]
    if options.get("reasoning_effort"):
        flags += ["--effort", str(options["reasoning_effort"])]
    return flags


def claude_usage(data: object) -> dict:
    """Full usage of one Claude CLI result, including cache traffic and cost.

    Cache reads dominate long agentic calls (the whole context is re-read on
    every tool turn), so input/output alone badly undercounts real usage.
    """
    usage = {"input_tokens": 0, "output_tokens": 0, "cache_read_tokens": 0,
             "cache_creation_tokens": 0, "thinking_tokens": 0,
             "web_searches": 0, "cost_usd": 0.0, "num_turns": 0}
    if not isinstance(data, dict):
        return usage
    for stats in (data.get("modelUsage") or {}).values():
        if isinstance(stats, dict):
            usage["input_tokens"] += stats.get("inputTokens", 0)
            usage["output_tokens"] += stats.get("outputTokens", 0)
            usage["cache_read_tokens"] += stats.get("cacheReadInputTokens", 0)
            usage["cache_creation_tokens"] += stats.get("cacheCreationInputTokens", 0)
            usage["thinking_tokens"] += stats.get("thinkingTokens", 0)
            usage["web_searches"] += stats.get("webSearchRequests", 0)
    usage["cost_usd"] = float(data.get("total_cost_usd") or 0.0)
    usage["num_turns"] = int(data.get("num_turns") or 0)
    return usage


def make_claude_options(claude_cfg: dict, working_dir: str | None = None) -> dict:
    """Select a model and credentials for the configured Claude provider."""
    provider = claude_cfg.get("provider", "subscription")
    if provider not in ("subscription", "api_key", "bedrock"):
        raise ValueError(f"Unknown Claude provider {provider!r}. Use 'subscription', 'api_key', or 'bedrock'.")
    settings = claude_cfg.get(provider, {})
    default_model = CLAUDE_MODEL
    env = {}
    if provider == "api_key":
        env["ANTHROPIC_API_KEY"] = settings.get("key") or os.environ.get("ANTHROPIC_API_KEY", "")
    elif provider == "bedrock":
        default_model = f"global.anthropic.{CLAUDE_MODEL}"
        env["CLAUDE_CODE_USE_BEDROCK"] = "1"
        env["AWS_PROFILE"] = settings.get("aws_profile", "default")

    options = {
        "cli_path": claude_cfg.get("cli_path", "claude"),
        "permission_mode": claude_cfg.get("permission_mode", "acceptEdits"),
        "reasoning_effort": claude_cfg.get("reasoning_effort"),
        "model": settings.get("model", default_model),
        "tools": claude_cfg.get("tools", DEFAULT_CLAUDE_TOOLS),
        "env": env,
    }
    if working_dir is not None:
        options["cwd"] = working_dir
    return options


def claude_environment(options: dict) -> dict:
    """Isolate the selected Claude provider before invoking the CLI."""
    extra_env = options.get("env", {})
    if "ANTHROPIC_API_KEY" in extra_env and not extra_env["ANTHROPIC_API_KEY"].strip():
        raise ValueError("Claude API access requires ANTHROPIC_API_KEY or claude.api_key.key.")
    provider_vars = {
        "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY",
        "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_API_KEY", "AWS_PROFILE", "ANTHROPIC_MODEL",
    }
    env = {k: v for k, v in os.environ.items() if k not in provider_vars}
    env.update(extra_env)
    if options.get("reasoning_effort"):
        env["CLAUDE_CODE_EFFORT_LEVEL"] = options["reasoning_effort"]
    return env


class UsageLimitError(ModelRunnerError):
    """The provider's usage limit or quota is spent; the run should stop, not retry."""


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
CAPABILITIES = ("decision_guidance", "live_effort", "live_agents", "abort_safe_stop", "safe_stop", "loose_checkpoint", "live_timing",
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
    return _ACTIVE


def branch() -> str:
    """The parallel branch of the calling task ("" for a single line)."""
    return _branch()


def _branch() -> str:
    # The orchestrator keeps the branch in a context variable; read it without importing it.
    var = getattr(sys.modules.get("decomposition_prover"), "CURRENT_BRANCH", None)
    try:
        return var.get() or "" if var is not None else ""
    except LookupError:
        return ""


def write_heartbeat(ended: str = "") -> None:
    if not _HB["dir"]:
        return
    data = {"pid": os.getpid(), **dict.fromkeys(CAPABILITIES, True), "switch_run": _HB.get("switch_run"),
            "ts": time.time(), "at": datetime.now().isoformat(timespec="seconds"),
            "stage": _HB["stage"], "active": list(_ACTIVE.values()), "recent": _RECENT[-30:],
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
    write_heartbeat()


def set_run_dir(output_dir: str, *, loose=False, methodologist_auto=False) -> None:
    """The run folder: heartbeat, resumable sessions and the usage-limit note live there."""
    _HB["dir"] = output_dir
    _HB["switch_run"] = safe_stop.launch_id(loose=loose)
    _HB["methodologist_auto"] = methodologist_auto


async def heartbeat_loop(output_dir: str, every: float = 5.0, *, maintenance=None) -> None:
    """Beat until cancelled (the pipeline runs it beside its stages)."""
    _HB["dir"] = output_dir
    while True:
        write_heartbeat()
        if maintenance:
            maintenance(output_dir)
        await asyncio.sleep(every)


def _call_started(provider: str, role_cfg: dict, call_name: str) -> int:
    import agent_runner
    _HB["seq"] += 1
    k = _HB["seq"]
    _ACTIVE[k] = {"activity": agent_runner.current_activity(), "call": call_name or provider, "provider": provider,
                  "model": role_cfg.get("model") or "", "effort": role_cfg.get("reasoning_effort")
                  or role_cfg.get("thinking_level") or "", "branch": _branch(), "started": time.time()}
    write_heartbeat()
    return k


def _call_ended(k: int, outcome: str) -> None:
    c = _ACTIVE.pop(k, None)
    if c:
        c.update(ended=time.time(), outcome=outcome)
        _RECENT.append(c)
        del _RECENT[:-30]
    write_heartbeat()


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


def _resume_text(prompt, saving, resume, prev):
    if saving:
        return prompt
    if resume:
        message = prompt_text.load("shared/resume#session")
        from qed_mailbox import INBOX
        if INBOX in prompt:
            message += INBOX + prompt.rsplit(INBOX,1)[1]
        mailboxes = re.findall(r"\.qed-message-[0-9a-f]{32}\.md", prompt)
        import live_mail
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
    import settings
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
    write_heartbeat()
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
        write_heartbeat()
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


def claude_result_text(data: object) -> str:
    """Return the assistant text from a successful Claude CLI result."""
    if not isinstance(data, dict) or data.get("type", "result") != "result":
        raise ValueError("Claude returned an invalid result object")
    if data.get("is_error") or data.get("subtype", "success") != "success":
        detail = data.get("result") or data.get("errors") or data.get("subtype", "")
        raise ValueError(f"Claude reported an error: {str(detail)[:500]}")
    response = data.get("result")
    if not isinstance(response, str) or not response.strip():
        raise ValueError("Claude returned no assistant text")
    return response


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


def _run_gemini_process(cmd, **options):
    if _call_process.get() is None:
        return subprocess.run(cmd, **options)
    timeout = options.pop("timeout")
    text = options.pop("input", None)
    options.pop("capture_output")
    proc = _spawn_cli(cmd, **options, stdin=subprocess.PIPE if text else subprocess.DEVNULL,
                      stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=os.name != "nt")
    try:
        out, err = proc.communicate(text, timeout=timeout)
    except subprocess.TimeoutExpired:
        kill_process_tree(proc)
        raise
    return subprocess.CompletedProcess(cmd, proc.returncode, out, err)


async def run_claude_agent(
    prompt: str,
    working_dir: str,
    claude_opts: dict,
    logger=None,
    tracker=None,
    call_name: str = "",
    instructions: str | None = None,
) -> str:
    """Run the Claude CLI as a proof-search agent. Returns response text.

    Args:
        prompt: The full prompt string to send.
        working_dir: Directory the agent operates in (cwd for subprocess).
        claude_opts: Dict with keys: cli_path, model, env.
        logger: Optional PipelineLogger for streaming output.
        tracker: Optional TokenTracker for recording token usage.
        call_name: Human-readable label for this call.
        instructions: Optional system prompt to append.
    """
    cli_path = claude_opts.get("cli_path", "claude")
    model = claude_opts.get("model", CLAUDE_MODEL)
    env = claude_environment(claude_opts)

    base_cmd = [
        cli_path,
        "-p",
        "--output-format", "json",
        "--model", model,
        *claude_cli_flags(claude_opts),
    ]
    inline_inst_prefix = ""
    if instructions:
        if os.name == "nt" and len(instructions) > 8000:
            inline_inst_prefix = f"<system_instructions>\n{instructions}\n</system_instructions>\n\n"
        else:
            base_cmd += ["--append-system-prompt", instructions]

    # Resume a session this same call left unfinished (limit, crash, Stop); else a new one.
    # Loose mode may also pass fixed_session_id (round 1) or continue_session_id (warm follow-up).
    fixed_sid = claude_opts.get("fixed_session_id")
    cont_sid = claude_opts.get("continue_session_id")
    raw_timeout = claude_opts.get("call_timeout_seconds", DEFAULT_CALL_TIMEOUT)
    call_timeout = float(raw_timeout) if raw_timeout and float(raw_timeout) > 0 else None
    resume_key = _resume_key(call_name, prompt, instructions)
    turn = sessions.CURRENT.get()
    interrupted = resumable_session(resume_key)
    if turn:
        cont_sid = turn.previous
    session = interrupted or cont_sid
    resuming = bool(session)
    next_question = bool(cont_sid and not interrupted)

    def _build() -> tuple[list[str], str]:
        nonlocal session
        if next_question and session == cont_sid:
            head = ["--resume", cont_sid]
            note_session(resume_key, session, call_name)
            text = inline_inst_prefix + (turn.prompt(prompt) if turn else prompt)
        elif resuming:
            head = ["--resume", session]
            text = _resume_text(prompt, False, session, None)
        else:
            session = fixed_sid or str(uuid.uuid4())
            note_session(resume_key, session, call_name)
            head = ["--session-id", session]
            text = inline_inst_prefix + (turn.prompt(prompt) if turn else prompt)
        # Pipe prompt via stdin to avoid Windows 32KB CreateProcessW argv limit.
        return base_cmd + head, text

    cmd, stdin_text = _build()
    if resuming and logger:
        logger.log(f"[Claude] Resuming the unfinished session {session} of {call_name}")

    running: list = []

    def _call():
        # Popen (not run) so a cancelled call or timeout can kill its process tree.
        popen_kw: dict = dict(
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            encoding="utf-8", errors="replace", cwd=working_dir, env=env,
        )
        if os.name != "nt":
            popen_kw["start_new_session"] = True
        proc = _spawn_cli(cmd, **popen_kw)
        running.append(proc)
        try:
            out, err = proc.communicate(input=stdin_text, timeout=call_timeout)
        except subprocess.TimeoutExpired:
            kill_process_tree(proc)
            raise
        return subprocess.CompletedProcess(cmd, proc.returncode, out, err)

    # Usage summed over every attempt: failed attempts still consume tokens.
    total_usage = claude_usage(None)

    def _add_usage(u: dict) -> None:
        for k, v in u.items():
            total_usage[k] += v

    MAX_RETRIES = 1 if claude_opts.get("checkpoint_only") else 3
    RETRY_BACKOFF = [30, 60, 120]  # seconds between retries

    start = datetime.now()
    if logger:
        logger.log(f"[Claude] Starting {call_name} (model={model})")

    last_error = None
    for attempt in range(1, MAX_RETRIES + 1):
        attempt_start = datetime.now()

        try:
            result = await asyncio.to_thread(_call)
        except asyncio.CancelledError:
            for proc in running:
                kill_process_tree(proc)
            raise
        except Exception as exc:
            elapsed = (datetime.now() - attempt_start).total_seconds()
            if logger:
                logger.log(f"[Claude] EXCEPTION (attempt {attempt}/{MAX_RETRIES}): "
                           f"{type(exc).__name__}: {exc}")
            last_error = ModelRunnerError(
                provider="claude",
                error_type="subprocess_error",
                message=f"Failed to execute Claude CLI: {type(exc).__name__}: {exc}",
            )
            if attempt < MAX_RETRIES:
                wait = RETRY_BACKOFF[attempt - 1]
                if logger:
                    logger.log(f"[Claude] Retrying in {wait}s...")
                await safe_stop.delay(wait)
                next_question = False
                resuming = True      # pick the failed session up where it stopped
                cmd, stdin_text = _build()
                continue
            if tracker:
                tracker.record(call_name or "claude", total_usage["input_tokens"],
                               total_usage["output_tokens"],
                               (datetime.now() - start).total_seconds(),
                               provider="claude", model=model, extra=total_usage)
            raise last_error

        elapsed = (datetime.now() - attempt_start).total_seconds()

        # Log stderr if present (contains error messages from CLI)
        if result.stderr and result.stderr.strip() and logger:
            logger.log(f"[Claude] stderr:\n{result.stderr.strip()}")

        # --- Parse JSON output ---
        response = ""
        response_error = None

        try:
            data = json.loads(result.stdout)
            _add_usage(claude_usage(data))
            response = claude_result_text(data)
        except ValueError as exc:
            response_error = str(exc)
            error_type = "json_parse_error" if isinstance(exc, json.JSONDecodeError) else "invalid_response"

        if result.returncode != 0:
            error_type = "non_zero_exit"
            response_error = f"Claude CLI exited with code {result.returncode}"

        if (not claude_opts.get("checkpoint_only") and response_error and resuming
                and not is_usage_limit(result.stdout, result.stderr)
                and sessions.lost(result.stdout + result.stderr)):
            if turn:
                turn.forget()
            next_question = False
            # The saved session is gone: clear cont_sid & fixed_sid so we start cleanly afresh.
            resuming = False
            cont_sid = None
            fixed_sid = None
            drop_session(resume_key)
            cmd, stdin_text = _build()
            continue

        if response_error and is_usage_limit(response_error, (result.stdout or "")[-2000:], (result.stderr or "")[-2000:]):
            if logger:
                logger.log(f"[Claude] usage limit reached; not retrying: {response_error}")
            if tracker:
                tracker.record(call_name or "claude", total_usage["input_tokens"],
                               total_usage["output_tokens"],
                               (datetime.now() - start).total_seconds(),
                               provider="claude", model=model, extra=total_usage)
            raise UsageLimitError("claude", "usage_limit", _limit_message(response_error, result.stdout),
                                  exit_code=result.returncode, stderr=result.stderr, stdout=result.stdout)

        if response_error:
            if logger:
                logger.log(f"[Claude] {response_error} "
                           f"(attempt {attempt}/{MAX_RETRIES})")
            last_error = ModelRunnerError(
                provider="claude",
                error_type=error_type,
                message=response_error,
                exit_code=result.returncode,
                stderr=result.stderr,
                stdout=result.stdout,
            )
            if attempt < MAX_RETRIES:
                wait = RETRY_BACKOFF[attempt - 1]
                if logger:
                    logger.log(f"[Claude] Retrying in {wait}s...")
                await safe_stop.delay(wait)
                next_question = False
                resuming = True      # pick the failed session up where it stopped
                cmd, stdin_text = _build()
                continue
            if tracker:
                tracker.record(call_name or "claude", total_usage["input_tokens"],
                               total_usage["output_tokens"],
                               (datetime.now() - start).total_seconds(),
                               provider="claude", model=model, extra=total_usage)
            raise last_error

        # Success — break out of retry loop
        if attempt > 1 and logger:
            logger.log(f"[Claude] Succeeded on attempt {attempt}")
        if turn:
            turn.session = session
        drop_session(resume_key)
        break

    total_elapsed = (datetime.now() - start).total_seconds()
    if logger:
        logger.log(f"[Claude] Completed {call_name} in {total_elapsed:.0f}s "
                    f"({total_usage['input_tokens']} in / {total_usage['output_tokens']} out / "
                    f"{total_usage['cache_read_tokens']} cache-read / "
                    f"{total_usage['num_turns']} turns / ${total_usage['cost_usd']:.2f} est.)")

    if tracker:
        tracker.record(call_name or "claude", total_usage["input_tokens"],
                       total_usage["output_tokens"], total_elapsed,
                       provider="claude", model=model, extra=total_usage)

    return response


# ---------------------------------------------------------------------------
# Codex wrapper
# ---------------------------------------------------------------------------

DEFAULT_CODEX_MODEL = "gpt-6.2-astra"
# Highest efforts for general-purpose models in the Codex CLI catalog.
CODEX_MODEL_MAX_EFFORT = {
    "gpt-6.3-astra": "ultra",
    DEFAULT_CODEX_MODEL: "ultra", "gpt-6.2-sol": "ultra",
    "gpt-6.1-terra": "ultra", "gpt-6.1-sol": "ultra",
    "gpt-6-astra": "ultra", "gpt-6-sol": "ultra", "gpt-6-luna": "max",
    "gpt-5.6-sol": "ultra", "gpt-5.6-terra": "ultra", "gpt-5.6-luna": "max",
    "gpt-5.5": "xhigh",
}


CODEX_EFFORTS = ("low", "medium", "high", "xhigh", "max", "ultra", "persistent")


def codex_efforts(model: str) -> tuple[str, ...]:
    # Persistent is opt-in, never the default for an unattended run.
    if model == "gpt-6.3-astra":
        return CODEX_EFFORTS
    cap = CODEX_MODEL_MAX_EFFORT.get(model, "ultra")
    return CODEX_EFFORTS[:CODEX_EFFORTS.index(cap) + 1]


def codex_reasoning_effort(config: dict) -> str:
    model = config.get("model") or DEFAULT_CODEX_MODEL
    requested = config.get("reasoning_effort")
    if requested in (None, "", "default"):
        return CODEX_MODEL_MAX_EFFORT.get(model, "max")
    allowed = codex_efforts(model)
    return allowed[-1] if requested in CODEX_EFFORTS and requested not in allowed else requested


def _codex_environment():
    env = os.environ.copy()
    if os.name == "nt":
        # A standalone CLI started by QED has no desktop Core service connection.
        # Inheriting this marker makes it refuse to provision its own sandbox.
        env.pop("CODEX_WINDOWS_REGISTERED_CORE", None)
    return env


def _codex_sandbox_config(config):
    head = ["-c", 'approval_policy="never"',
            "-c", "sandbox_workspace_write.network_access=false",
            "-c", "sandbox_workspace_write.writable_roots=[]",
            "-c", "sandbox_workspace_write.exclude_tmpdir_env_var=true",
            "-c", "sandbox_workspace_write.exclude_slash_tmp=true"]
    if os.name == "nt":
        # --ignore-user-config drops [windows] sandbox from ~/.codex/config.toml;
        # without an explicit Windows sandbox mode, workspace-write + approval_policy="never"
        # rejects CreateProcess calls with "blocked by policy".
        win_sb = str(config.get("windows_sandbox") or "elevated").strip()
        if win_sb:
            head += ["-c", f'windows.sandbox="{win_sb}"']
    return head


def codex_command(prompt: str, config: dict, working_dir: str, resume: str = "") -> list[str]:
    review = config.get("_methodologist") is True
    head = [config.get("cli_path", "codex"), *([] if review else ["--search"]), "-m", config.get("model", DEFAULT_CODEX_MODEL),
            "-c", f'model_reasoning_effort="{codex_reasoning_effort(config)}"',
            "--sandbox", "read-only" if review else "workspace-write", "--ask-for-approval", "never",
            *_codex_sandbox_config(config)]
    if review:
        head += ["-c", 'web_search="disabled"', "-c", "features.shell_tool=false"]
    head += ["exec", "--ignore-user-config", "--ignore-rules", "--json", "--skip-git-repo-check"]
    if resume:
        return head + ["resume", "--", resume, prompt]
    return head + ["-C", os.path.abspath(working_dir), "--", prompt]


_probe_lock = threading.Lock()
_probe_success = {}
_PROVISIONING_ERROR = "app runtime provisioning service is unavailable"


def check_codex_workspace(config, working_dir):
    """Exercise the actual Windows sandbox without a model call. Share checks across parallel seats."""
    if os.name != "nt":
        return
    root = os.path.abspath(working_dir)
    cmd = [config.get("cli_path", "codex"), "sandbox", "-c", 'sandbox_mode="workspace-write"',
           *_codex_sandbox_config(config)]
    key = (root, *cmd)
    with _probe_lock:
        if time.monotonic() < _probe_success.get(key, 0):
            return
        # Windows can transiently deny a newly provisioned directory during
        # concurrent launches. Retry only the local probe, never a model call.
        delays = (0, 0.5, 1.5)
        for delay in delays:
            if delay:
                time.sleep(delay)
            try:
                _probe_codex_workspace(cmd, root)
                _probe_success[key] = time.monotonic() + 120
                return
            except (OSError, subprocess.TimeoutExpired) as exc:
                denied = isinstance(exc, PermissionError) or "access is denied" in str(exc).lower()
                if not denied or delay == delays[-1]:
                    raise ModelRunnerError("codex", "workspace_unavailable",
                                           f"Sandbox read/write check failed in {root}. No model called. {exc}") from exc


def _probe_codex_workspace(cmd, root):
    with tempfile.TemporaryDirectory(prefix="qed-probe-", dir=root) as folder:
        token = uuid.uuid4().bytes
        with open(os.path.join(folder, "input"), "wb") as f:
            f.write(token)
        # Only generated relative names enter the command, even for project paths with spaces.
        name = os.path.basename(folder)
        shell = os.path.join(os.environ["SystemRoot"], "System32", "cmd.exe")
        result = subprocess.run(
            [*cmd, "--", shell, "/d", "/c", "copy", "/b", name + r"\input", name + r"\output"],
            cwd=root, env=_codex_environment(), stdin=subprocess.DEVNULL,
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
        if result.returncode:
            raise OSError((result.stderr or result.stdout or "Sandbox command failed").strip()[-500:])
        with open(os.path.join(folder, "output"), "rb") as f:
            if f.read() != token:
                raise OSError("Sandbox returned incorrect test data")


def run_codex_cli(prompt: str, config: dict, working_dir: str, timeout=None, resume: str = "", on_thread=None):
    """Run Codex, streaming its JSONL so the thread id is known (on_thread) before it ends."""
    use_stdin = len(prompt or "") > 6000
    cmd = codex_command("-" if use_stdin else prompt, config, working_dir, resume)
    eff_timeout = timeout if timeout is not None else (
        float(config.get("call_timeout_seconds", DEFAULT_CALL_TIMEOUT)) or None
    )
    popen_kw: dict = dict(
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        stdin=subprocess.PIPE if use_stdin else subprocess.DEVNULL,
        text=True, encoding="utf-8", errors="replace", cwd=working_dir,
    )
    if os.name != "nt":
        popen_kw["start_new_session"] = True
    check_codex_workspace(config, working_dir)
    proc = _spawn_cli(cmd, env=_codex_environment(), **popen_kw)
    if use_stdin and proc.stdin:
        try:
            proc.stdin.write(prompt)
            proc.stdin.close()
        except OSError:
            pass
    timed_out = [False]
    def _on_timeout():
        timed_out[0] = True
        kill_process_tree(proc)
    timer = threading.Timer(eff_timeout, _on_timeout) if eff_timeout else None
    if timer:
        timer.start()
    err: list[str] = []
    reader = threading.Thread(target=lambda: err.append(proc.stderr.read()), daemon=True)
    reader.start()
    lines = []
    try:
        for line in proc.stdout:
            lines.append(line)
            if on_thread and '"thread.started"' in line:
                try:
                    tid = json.loads(line).get("thread_id")
                except ValueError:
                    tid = None
                if tid:
                    on_thread(tid)
        proc.wait()
    finally:
        if timer:
            timer.cancel()
    reader.join(5)
    out_str = "".join(lines)
    err_str = "".join(err)
    if timed_out[0]:
        raise subprocess.TimeoutExpired(cmd, eff_timeout, output=out_str, stderr=err_str)
    return subprocess.CompletedProcess(cmd, proc.returncode, out_str, err_str)


def parse_codex_result(result, tracker=None, call_name="", model="", elapsed=0.0) -> str:
    """Read the assistant response and reject a failed turn, even after a progress message."""
    details = dict(exit_code=result.returncode, stderr=result.stderr, stdout=result.stdout)
    response = ""
    input_tokens = output_tokens = 0
    try:
        for line in result.stdout.splitlines():
            if not line.strip():
                continue
            event = json.loads(line)
            if not isinstance(event, dict):
                raise ValueError("Expected a Codex event object.")
            kind = event.get("type")
            if kind == "turn.failed":
                error = event.get("error")
                message = error.get("message") if isinstance(error, dict) else error
                raise ModelRunnerError("codex", "turn_failed", message or "Codex turn failed.", **details)
            if kind in ("error", "turn.started"):
                response = ""
            elif kind == "item.completed":
                item = event.get("item") or {}
                if item.get("type") == "agent_message" and item.get("phase") != "commentary":
                    response = item.get("text", "")
            elif kind == "turn.completed":
                usage = event.get("usage") or {}
                input_tokens += usage.get("input_tokens", 0)
                output_tokens += usage.get("output_tokens", 0)
    except (ValueError, AttributeError, TypeError) as exc:
        raise ModelRunnerError("codex", "json_parse_error", f"Invalid Codex output: {exc}", **details) from exc
    finally:
        if tracker:
            tracker.record(call_name or "codex", input_tokens, output_tokens, elapsed,
                           provider="codex", model=model)

    # Tool failures can still produce a successful turn and a normal exit code.
    if (_PROVISIONING_ERROR in (result.stderr or "").lower()
            or (isinstance(response, str) and _PROVISIONING_ERROR in response.lower())):
        with _probe_lock:
            _probe_success.clear()
        raise ModelRunnerError("codex", "workspace_unavailable",
                               "Codex could not provision its workspace. The affected step must be retried.",
                               **details)
    # Some CLI versions exit nonzero after returning an assistant message.
    if not isinstance(response, str) or not response.strip():
        if result.returncode:
            raise ModelRunnerError("codex", "non_zero_exit", f"Codex exited with code {result.returncode}.", **details)
        raise ModelRunnerError("codex", "empty_response", "Codex returned no response text.", **details)
    return response


async def run_codex_agent(
    prompt: str,
    working_dir: str,
    codex_config: dict,
    logger=None,
    tracker=None,
    call_name: str = "",
    progress_session: dict | None = None,
) -> str:
    model = codex_config.get("model", DEFAULT_CODEX_MODEL)
    start = datetime.now()
    key = _resume_key(call_name, prompt, None)
    prev = note_call(key, "codex", call_name, prompt)
    turn = sessions.CURRENT.get()
    resume = prev.get("session", "") or (turn.previous if turn else "")
    saving = bool(progress_session and progress_session.get("saving"))
    if saving:
        resume = progress_session.get("session_id") or ""
    text = turn.prompt(prompt) if turn and not prev else _resume_text(prompt, saving, resume, prev)
    actual = resume
    def capture(tid):
        nonlocal actual
        actual = tid
        set_session(key, tid)
    if resume and turn:
        set_session(key, resume)
    if logger:
        logger.log(f"[Codex] Starting {call_name} (model={model})"
                   + (f" — resuming session {resume}" if resume else " — continuing an interrupted run" if prev else ""))
    try:
        result = await asyncio.to_thread(run_codex_cli, text, codex_config, working_dir, None, resume,
                                         capture)
        if (not saving and resume and result.returncode and not is_usage_limit(result.stdout, result.stderr)
                and sessions.lost(result.stderr + result.stdout)):
            if turn:
                turn.forget()
            capture("")
            result = await asyncio.to_thread(run_codex_cli, _checkpoint_prompt(prompt), codex_config, working_dir,
                                             None, "", capture)
    except subprocess.TimeoutExpired as exc:
        elapsed = (datetime.now() - start).total_seconds()
        if tracker:
            tracker.record(call_name or "codex", 0, 0, elapsed, provider="codex", model=model)
        raise ModelRunnerError("codex", "timeout", str(exc)) from exc
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        elapsed = (datetime.now() - start).total_seconds()
        if tracker:
            tracker.record(call_name or "codex", 0, 0, elapsed, provider="codex", model=model)
        raise ModelRunnerError("codex", "subprocess_error", str(exc)) from exc

    elapsed = (datetime.now() - start).total_seconds()
    if logger and result.stderr.strip():
        logger.log(f"[Codex] stderr:\n{result.stderr.strip()}")
    try:
        response = parse_codex_result(result, tracker, call_name, model, elapsed)
    except ModelRunnerError as exc:
        if exc.error_type == "workspace_unavailable":
            # A completed BLOCKED turn cannot be resumed with the generic continue prompt.
            drop_session(key)
        raise
    if turn:
        turn.session = actual
    if progress_session is not None and not saving:
        progress_session["session_id"] = actual
    drop_session(key)
    if logger:
        logger.log(f"[Codex] Completed {call_name} in {elapsed:.0f}s (exit code {result.returncode})")
    return response


# ---------------------------------------------------------------------------
# Gemini wrapper
# ---------------------------------------------------------------------------

def is_antigravity_cli(cli_path: str) -> bool:
    return os.path.basename(cli_path).lower() in ("agy", "agy.exe")


def gemini_model(config: dict) -> str:
    # Older configurations can omit cli_path and use the original Gemini CLI.
    if is_antigravity_cli(config.get("cli_path", "gemini")):
        return config.get("model", "gemini-4-carbon")
    return config.get("model", "gemini-3.1-pro-preview")


def gemini_homes(config: dict, working_dir=None) -> list[str]:
    """Where the Gemini CLI keeps its chats: the user's home, or the run's own settings home."""
    homes = [os.environ.get("GEMINI_CLI_HOME") or os.path.expanduser("~")]
    if working_dir and (config.get("thinking_level") or config.get("thinking_budget") is not None):
        homes.append(os.path.join(working_dir, ".qed-gemini-home"))
    return homes


def run_gemini_cli(prompt: str, config: dict, working_dir=None, timeout=None, resume: str = "", on_session=None):
    """Run the selected Gemini client. Both clients return a JSON (or stream-json) envelope."""
    cli_path = config.get("cli_path", "gemini")
    model = gemini_model(config)
    approval = config.get("approval_mode", "auto_edit")
    level = config.get("thinking_level")
    budget = config.get("thinking_budget")
    env = os.environ.copy()
    if config.get("api_key"):
        env["GEMINI_API_KEY"] = config["api_key"]
    eff_timeout = timeout if timeout is not None else (
        float(config.get("call_timeout_seconds", DEFAULT_CALL_TIMEOUT)) or None
    )
    use_stdin = len(prompt or "") > 6000
    options: dict = dict(capture_output=True, text=True, encoding="utf-8", errors="replace",
                         cwd=working_dir, timeout=eff_timeout, env=env)
    if use_stdin:
        options["input"] = prompt

    if is_antigravity_cli(cli_path):
        if budget is not None:
            raise ValueError("Antigravity CLI cannot use thinking_budget. Set thinking_level or omit both settings.")
        cmd = [cli_path, "--model", model, "--output-format", "stream-json"]
        if resume:
            cmd.extend(["--resume", resume])
        if not use_stdin:
            cmd.extend(["-p", prompt])
        if level:
            cmd.extend(["--effort", level.lower()])
        # "accept-edits" auto-denies shell "command" tools in headless print mode;
        # "auto" allows sandboxed commands and edits under --sandbox without prompting.
        mode = "plan" if approval == "plan" else "auto"
        cmd.extend(["--sandbox", "--disable-slash-commands", "--mode", mode])
        popen_kw: dict = dict(
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            stdin=subprocess.PIPE if use_stdin else subprocess.DEVNULL,
            text=True, encoding="utf-8", errors="replace", cwd=working_dir, env=env,
        )
        if os.name != "nt":
            popen_kw["start_new_session"] = True
        proc = _spawn_cli(cmd, **popen_kw)
        if use_stdin and proc.stdin:
            try:
                proc.stdin.write(prompt)
                proc.stdin.close()
            except OSError:
                pass
        timed_out = [False]
        def _on_timeout():
            timed_out[0] = True
            kill_process_tree(proc)
        timer = threading.Timer(eff_timeout, _on_timeout) if eff_timeout else None
        if timer:
            timer.start()
        err: list[str] = []
        reader = threading.Thread(target=lambda: err.append(proc.stderr.read()), daemon=True)
        reader.start()
        lines: list[str] = []
        reported_sid = False
        try:
            for line in proc.stdout:
                lines.append(line)
                if on_session and not reported_sid and '"conversation_id"' in line:
                    try:
                        ev = json.loads(line)
                        cid = ev.get("conversation_id") or (ev.get("result") or {}).get("conversation_id")
                    except ValueError:
                        cid = None
                    if cid:
                        reported_sid = True
                        on_session(cid)
            proc.wait()
        finally:
            if timer:
                timer.cancel()
        reader.join(5)
        out_str = "".join(lines)
        err_str = "".join(err)
        if timed_out[0]:
            raise subprocess.TimeoutExpired(cmd, eff_timeout, output=out_str, stderr=err_str)
        return subprocess.CompletedProcess(cmd, proc.returncode, out_str, err_str)

    mode = approval if approval in ("plan", "default") else "auto_edit"
    cmd = [cli_path, "-m", model, "--sandbox", "--approval-mode", mode, "-o", "json"]
    cmd += (["--resume", resume] if resume else []) + ([] if use_stdin else ["-p", prompt])
    if not level and budget is None:
        return _run_gemini_process(cmd, **options)
    if level and budget is not None:
        raise ValueError("Select one Gemini thinking setting. Use thinking_level or thinking_budget.")

    thinking_config = {"thinkingLevel": level} if level else {"thinkingBudget": budget}
    settings = {"modelConfigs": {"overrides": [{
        "match": {"model": model},
        "modelConfig": {"generateContentConfig": {"thinkingConfig": thinking_config}},
    }]}}
    # A home kept in the run folder (not a temporary one) so its chats survive for --resume.
    if working_dir:
        gemini_home = os.path.join(working_dir, ".qed-gemini-home")
        with _GEMINI_HOME_LOCK:
            os.makedirs(os.path.join(gemini_home, ".gemini"), exist_ok=True)
            sp = os.path.join(gemini_home, ".gemini", "settings.json")
            tmp = f"{sp}.tmp.{os.getpid()}.{threading.get_ident()}"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(settings, f)
            replace_file(tmp, sp)
        env["GEMINI_CLI_HOME"] = gemini_home
        return _run_gemini_process(cmd, **options)
    with tempfile.TemporaryDirectory(prefix="qed-gemini-home-") as gemini_home:
        settings_dir = os.path.join(gemini_home, ".gemini")
        os.makedirs(settings_dir)
        with open(os.path.join(settings_dir, "settings.json"), "w", encoding="utf-8") as f:
            json.dump(settings, f)
        env["GEMINI_CLI_HOME"] = gemini_home
        return _run_gemini_process(cmd, **options)


def parse_gemini_result(result, tracker=None, call_name="", model="", elapsed=0.0) -> str:
    """Return assistant text. Reject failed calls and invalid JSON/stream-json envelopes."""
    details = dict(exit_code=result.returncode, stderr=result.stderr, stdout=result.stdout)
    data = None
    try:
        parsed = json.loads(result.stdout)
        if isinstance(parsed, dict):
            data = parsed.get("result") if parsed.get("event") == "result" and isinstance(parsed.get("result"), dict) else parsed
    except ValueError:
        # Handle Antigravity NDJSON (--output-format stream-json): unwrap the final result event.
        deltas: list[str] = []
        last_usage: dict | None = None
        for line in (result.stdout or "").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            if not isinstance(ev, dict):
                continue
            if ev.get("event") == "result" and isinstance(ev.get("result"), dict):
                data = ev["result"]
            elif ev.get("event") == "error":
                data = {"status": "ERROR", "error": ev.get("error") or ev.get("message") or str(ev)}
            elif ev.get("event") == "step_update" and isinstance(ev.get("step_update"), dict):
                su = ev["step_update"]
                if su.get("step_type") == "agent_response" and isinstance(su.get("text_delta"), str):
                    deltas.append(su["text_delta"])
                if isinstance(su.get("usage"), dict):
                    last_usage = su["usage"]
        if data is None and deltas:
            data = {"status": "SUCCESS", "response": "".join(deltas), "usage": last_usage or {}}

    input_tokens = output_tokens = 0
    if tracker and isinstance(data, dict):
        if "usage" in data:  # Antigravity includes thinking tokens in output_tokens.
            usage = data.get("usage") or {}
            input_tokens = usage.get("input_tokens", 0)
            output_tokens = usage.get("output_tokens", 0)
        else:
            for stats in data.get("stats", {}).get("models", {}).values():
                tokens = stats.get("tokens", {})
                input_tokens += tokens.get("input", 0)
                output_tokens += tokens.get("candidates", 0) + tokens.get("thoughts", 0)
    if tracker:
        tracker.record(call_name or "gemini", input_tokens, output_tokens, elapsed,
                       provider="gemini", model=model)
    if result.returncode:
        message = data.get("error") if isinstance(data, dict) else None
        raise ModelRunnerError("gemini", "non_zero_exit", str(message) if message else
                               f"Gemini CLI exited with code {result.returncode}.", **details)
    if not isinstance(data, dict):
        raise ModelRunnerError("gemini", "json_parse_error", "Expected a JSON object from Gemini.", **details)
    if data.get("error") or data.get("status", "SUCCESS") != "SUCCESS":
        message = data.get("error") or data.get("status")
        raise ModelRunnerError("gemini", "cli_error", str(message), **details)
    response = data.get("response")
    if not isinstance(response, str) or not response.strip():
        raise ModelRunnerError("gemini", "empty_response", "Gemini returned no response text.", **details)
    return response


async def run_gemini_agent(
    prompt: str,
    working_dir: str,
    gemini_config: dict,
    logger=None,
    tracker=None,
    call_name: str = "",
    progress_session: dict | None = None,
) -> str:
    """Run Gemini and record token usage on the pipeline thread."""
    model = gemini_model(gemini_config)
    start = datetime.now()
    key = _resume_key(call_name, prompt, None)
    prev = note_call(key, "gemini", call_name, prompt)
    is_agy = is_antigravity_cli(gemini_config.get("cli_path", "gemini"))
    turn = sessions.CURRENT.get()
    resume = turn.previous if turn else ""
    if prev:
        if is_agy or prev.get("session"):
            resume = prev.get("session", "")
        else:
            resume = find_gemini_session(prev.get("marker", ""), prev.get("started", 0),
                                         gemini_homes(gemini_config, working_dir))
    saving = bool(progress_session and progress_session.get("saving"))
    if saving:
        resume = progress_session.get("session_id") or ""
    text = turn.prompt(prompt) if turn and not prev else _resume_text(prompt, saving, resume, prev)
    actual = resume
    def capture(sid):
        nonlocal actual
        actual = sid
        set_session(key, sid)
    if resume and turn:
        set_session(key, resume)
    if logger:
        logger.log(f"[Gemini] Starting {call_name} (model={model})"
                   + (f" — resuming session {resume}" if resume else " — continuing an interrupted run" if prev else ""))
    try:
        result = await asyncio.to_thread(
            run_gemini_cli, text, gemini_config, working_dir, None, resume,
            capture if is_agy else None,
        )
        if (not saving and resume and result.returncode and not is_usage_limit(result.stdout, result.stderr)
                and sessions.lost(result.stderr + result.stdout)):
            if turn:
                turn.forget()
            capture("")
            result = await asyncio.to_thread(
                run_gemini_cli, _checkpoint_prompt(prompt), gemini_config, working_dir, None, "",
                capture if is_agy else None,
            )
    except subprocess.TimeoutExpired as exc:
        elapsed = (datetime.now() - start).total_seconds()
        if tracker:
            tracker.record(call_name or "gemini", 0, 0, elapsed, provider="gemini", model=model)
        raise ModelRunnerError("gemini", "timeout", str(exc)) from exc
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        elapsed = (datetime.now() - start).total_seconds()
        if tracker:
            tracker.record(call_name or "gemini", 0, 0, elapsed, provider="gemini", model=model)
        raise ModelRunnerError("gemini", "subprocess_error", str(exc)) from exc

    elapsed = (datetime.now() - start).total_seconds()
    if result.stderr and logger:
        logger.log(f"[Gemini] stderr:\n{result.stderr.strip()}")
    response = parse_gemini_result(result, tracker, call_name, model, elapsed)
    if not is_agy:
        try:
            envelope = json.loads(result.stdout)
            actual = envelope.get("session_id") or envelope.get("sessionId") or actual
        except (ValueError, AttributeError):
            pass
    if turn:
        turn.session = actual
    if progress_session is not None and not saving:
        progress_session["session_id"] = actual
    drop_session(key)
    if logger:
        logger.log(f"[Gemini] Completed {call_name} in {elapsed:.0f}s")
    return response


# ---------------------------------------------------------------------------
# Provider configuration
# ---------------------------------------------------------------------------

def redact_config(config: dict) -> dict:
    """Return a copy with API keys redacted, including keys in per-agent overrides."""
    snapshot = {}
    for name, value in config.items():
        if isinstance(value, dict):
            snapshot[name] = redact_config(value)
        elif name in ("key", "api_key") and value:
            snapshot[name] = "[redacted]"
        else:
            snapshot[name] = value
    return snapshot


def resolve_agent_provider_config(
    full_config: dict,
    agent_role_cfg: dict,
) -> tuple[str, dict]:
    """Resolve a per-agent role config against the global provider section.

    Each agent role in config.yaml is a dict of the form::

        { provider: "codex", reasoning_effort: "high" }

    The provider name picks the global section (``codex:`` / ``gemini:`` /
    ``claude:``). Any other keys override the corresponding fields from the
    global section. Knobs not set on the agent fall back to global.

    For ``claude``, the global section contains nested
    ``subscription:`` / ``api_key:`` / ``bedrock:`` blocks; the per-agent
    ``model`` override (if any) overrides whichever block ``claude.provider``
    selects (the global ``claude.provider`` value still controls auth).

    Returns ``(provider, merged_provider_cfg)`` — ``merged_provider_cfg`` is
    a shallow copy of the global section with per-agent fields overlaid.
    """
    if not isinstance(agent_role_cfg, dict):
        raise ValueError("Use a mapping for each agent role, such as {provider: 'codex'}.")
    provider = agent_role_cfg.get("provider")
    if not provider:
        raise ValueError("Set the provider field for the agent role.")
    provider = provider.lower().strip()
    if provider not in ("claude", "codex", "gemini"):
        raise ValueError(
            f"Unknown provider {provider!r}; expected 'claude', 'codex', or 'gemini'."
        )

    overrides = {k: v for k, v in agent_role_cfg.items() if k != "provider"}
    global_section = full_config.get(provider, {})

    if provider == "claude":
        merged = {k: v for k, v in global_section.items()}
        auth_mode = merged.get("provider", "subscription")
        # Apply the per-agent model override into the active auth block
        if "model" in overrides:
            sub = dict(merged.get(auth_mode, {}))
            sub["model"] = overrides["model"]
            merged[auth_mode] = sub
        # Other claude-level overrides (cli_path, permission_mode) overlay directly
        for k, v in overrides.items():
            if k == "model":
                continue
            merged[k] = v
        if "call_timeout_seconds" not in merged and "call_timeout_seconds" in full_config:
            merged["call_timeout_seconds"] = full_config["call_timeout_seconds"]
        return provider, merged

    # codex / gemini: flat dict merge
    merged = {**global_section, **overrides}
    if "call_timeout_seconds" not in merged and "call_timeout_seconds" in full_config:
        merged["call_timeout_seconds"] = full_config["call_timeout_seconds"]
    if provider == "gemini":
        if overrides.get("thinking_budget") is not None and "thinking_level" not in overrides:
            merged.pop("thinking_level", None)
        if overrides.get("thinking_level") and "thinking_budget" not in overrides:
            merged.pop("thinking_budget", None)
    return provider, merged


# ---------------------------------------------------------------------------
# Unified dispatcher
# ---------------------------------------------------------------------------

async def run_model(
    provider: str,
    prompt: str,
    working_dir: str,
    config: dict,
    *,
    claude_opts: dict | None = None,
    logger=None,
    tracker=None,
    call_name: str = "",
    instructions: str | None = None,
    progress_session: dict | None = None,
) -> str:
    """Serialize one agent's provider turns, including direct Board calls outside the pipeline."""
    options = config.get(provider,{})
    if provider == "claude":
        options = claude_opts or make_claude_options(options)
        model = options.get("model",CLAUDE_MODEL)
    elif provider == "gemini":
        model = gemini_model(options)
    else:
        model = options.get("model",DEFAULT_CODEX_MODEL)
    prior = progress_session
    if provider=="claude" and options.get("fixed_session_id") and prior:
        prior = dict(prior,_new_session=True)
    async with sessions.conversation(call_name,working_dir,provider,model,options,prior) as turn:
        result = await _provider_call(provider,prompt,working_dir,config,claude_opts=claude_opts,
                                      logger=logger,tracker=tracker,call_name=call_name,
                                      instructions=instructions,progress_session=progress_session)
        if turn and progress_session is not None:
            progress_session.update(session_id=turn.session,session_started=bool(turn.session),
                                    session_provider=provider,session_model=model)
        return result


async def _provider_call(
    provider: str,
    prompt: str,
    working_dir: str,
    config: dict,
    *,
    claude_opts: dict | None = None,
    logger=None,
    tracker=None,
    call_name: str = "",
    instructions: str | None = None,
    progress_session: dict | None = None,
) -> str:
    """Dispatch a prompt to the specified model provider.

    Args:
        provider: One of "claude", "codex", "gemini".
        prompt: The full prompt string.
        working_dir: Agent's working directory.
        config: Full pipeline config dict (with claude/codex/gemini sections).
        claude_opts: Claude CLI options dict (required when provider="claude").
        logger: Optional PipelineLogger.
        tracker: Optional TokenTracker.
        call_name: Human-readable label.
        instructions: Shared guidance, appended to Claude's system prompt or
            prepended to the task prompt for Codex and Gemini.

    Returns:
        The agent's response text.
    """
    if instructions and provider in ("codex", "gemini"):
        prompt = (
            prompt_text.load("shared/provider", instructions=instructions, prompt=prompt)
        )

    if provider == "claude":
        return await run_claude_agent(
            prompt, working_dir, claude_opts or make_claude_options(config.get("claude", {})),
            logger=logger, tracker=tracker, call_name=call_name,
            instructions=instructions,
        )
    elif provider == "codex":
        return await run_codex_agent(
            prompt, working_dir, config.get("codex", {}),
            logger=logger, tracker=tracker, call_name=call_name, progress_session=progress_session,
        )
    elif provider == "gemini":
        return await run_gemini_agent(
            prompt, working_dir, config.get("gemini", {}),
            logger=logger, tracker=tracker, call_name=call_name, progress_session=progress_session,
        )
    else:
        raise ValueError(f"Unknown model provider: {provider!r}. "
                         f"Expected 'claude', 'codex', or 'gemini'.")


# Colleague turns and funded investigations; hybrid_ is the prefix older runs used for both.
INSTITUTION_CALLS = ("turn_", "investigation_", "hybrid_")


def _board_handle_for_call(call_name: str) -> str:
    """Map a pipeline call_name to its Agent Board handle (empty if non-board call)."""
    cn = (call_name or "").strip().lower()
    if not cn or cn.startswith(("board_chat", "verdict", "probe", "smoke")):
        return ""
    m = re.match(r"^(strategist_[1-5])(?=_|\b)", cn)
    if m:
        return m.group(1)
    if cn.startswith("strategy_judge"):
        return "strategy_judge"
    if cn.startswith("strategist"):
        return "strategist"
    if cn.startswith("decomposer"):
        return "decomposer"
    if "key_prover" in cn:
        return "key_prover"
    if "detail_prover" in cn:
        return "detail_prover"
    if "single_prover" in cn:
        return "single_prover"
    if cn.startswith("regulator"):
        return "regulator"
    if "structural" in cn:
        return "structural_verifier"
    if "detailed" in cn or "independent_verify" in cn:
        return "detailed_verifier"
    if "literature" in cn:
        return "literature_survey"
    if cn.startswith("verify_writeup_"):
        return "loose_verifier"
    if cn == "easy_path_verify":
        return "detailed_verifier"
    if "writeup" in cn:
        return "proof_writeup"
    if "summary" in cn:
        return "proof_summary"
    if "loose_prover" in cn:
        return "key_prover"
    if "loose_verif" in cn:
        return "loose_verifier"
    return ""


def _ingest_board_from_call(working_dir: str, call_name: str, response: str) -> None:
    """Record any board-post blocks (or a concise response digest) after an agent call."""
    # The assignment wrapper attributes live replies to the exact recipient
    # and strips them before any tool or proof parser sees the response.
    import live_mail
    if live_mail.CURRENT.get() is not None:
        import board
        response, replies = board.split_human_replies(response)
        if replies and not board.parse_response_posts(response):
            return
    if "```qed-finding" in (response or ""):
        import knowledge
        response = knowledge.NOTE.sub("", response).strip()
    if "qed-" in (response or ""):
        import agent_workspace
        import dialogue
        if agent_workspace.REQUEST.fullmatch(response.strip()) or dialogue.REQUEST.fullmatch(response.strip()):
            return
    if "qed-" in (response or "").lower():
        import private_review
        if (private_review.REQUEST.fullmatch(response) or private_review.ADVERSARIAL_REQUEST.fullmatch(response)
                or private_review.PLANNING.fullmatch(response)):
            return
    # Orchestrator actions publish once under their exact address in hybrid_chair.
    # Never echo a private exchange under a prover role inferred from its name.
    if call_name.startswith((*INSTITUTION_CALLS, "exchange_", "private_")):
        return
    handle = _board_handle_for_call(call_name)
    if re.fullmatch(r"strategist_1_(map|expand|reframe)", call_name):
        handle = "strategist"  # Solo synthesis is the Orchestrator, not panel seat one.
    if not handle or not working_dir or not (response or "").strip():
        return
    if not (os.path.isfile(os.path.join(working_dir, "problem.tex"))
            or os.path.isdir(os.path.join(working_dir, "board"))):
        return
    try:
        import board as _board
        import subprojects
        _board.ingest_response_posts(working_dir, handle, subprojects.BLOCK.sub("", response), call_name=call_name)
    except Exception:
        pass


def _model_handle(call_name):
    if call_name.startswith((*INSTITUTION_CALLS, "exchange_")):
        import agent_runner
        import roles
        return roles.model_role(agent_runner.current_activity().get("handle", ""))
    # Private reviews inherit live role selections but never publish a Board digest.
    if call_name.startswith("private_"):
        import agent_runner
        import roles
        job = agent_runner.current_activity()
        if job.get("guest"):
            return ""  # Do not apply host model switches to a visiting speaker.
        return roles.model_role(job.get("handle") or roles.PRIVATE.get(call_name.split("_")[1], ""))
    if call_name == "easy_path_verify":
        return "detailed_verifier"
    if call_name.startswith("verify_writeup_"):
        return "loose_verifier"
    if call_name.startswith("proof_verify_") and call_name.endswith("_escalated"):
        return "escalated_verifier"
    if re.fullmatch(r"strategist_1_(map|expand|reframe)", call_name):
        return "strategist"
    return _board_handle_for_call(call_name)


async def run_model_for_agent(agent_role_cfg, prompt, working_dir, config, *,
                              claude_opts=None, logger=None, tracker=None, call_name="", instructions=None,
                              loose_session=None):
    """Retry only this dispatch when its role changes, preserving the branch coroutine."""
    await safe_stop.checkpoint()
    root, run_id = _HB["dir"], _HB.get("switch_run")
    handle = _model_handle(call_name)
    if handle == "strategist":
        import family_chair
        prompt = family_chair.without_meters(prompt)
        if instructions:
            instructions = family_chair.without_meters(instructions)
    kwargs = dict(logger=logger, tracker=tracker, call_name=call_name, instructions=instructions,
                  loose_session=loose_session)
    if not root or not run_id or not handle:
        return await _dispatch_agent(agent_role_cfg, prompt, working_dir, config,
                                     claude_opts=claude_opts, **kwargs)

    def current():
        return model_handoff.override(root, run_id, config, handle)

    interrupted = False
    while True:
        selected = current()
        role_cfg, opts, role = agent_role_cfg, claude_opts, None
        task_prompt = prompt
        if selected:
            role, choice = selected
            role_cfg = {k: v for k, v in agent_role_cfg.items()
                        if k not in ("provider", "model", "reasoning_effort", "thinking_level",
                                     "thinking_budget", "cli_path")}
            provider = choice["provider"]
            role_cfg.update(provider=provider, model=choice["model"])
            if provider == "gemini":
                role_cfg["thinking_level"] = choice["effort"].upper()
            else:
                role_cfg["reasoning_effort"] = choice["effort"]
            opts = None
            if provider == "claude":
                _, merged = resolve_agent_provider_config(config, role_cfg)
                opts = make_claude_options(merged, working_dir)
            if (claude_opts or {}).get("continue_session_id"):
                task_prompt = "Read problem.tex and the saved proof before continuing.\n" + prompt
            task_prompt += "\nModel switch reference: " + choice["generation"]

        owner = _CallProcess()
        token = _call_process.set(owner)
        try:
            task = asyncio.create_task(_dispatch_agent(
                role_cfg, task_prompt, working_dir, config, claude_opts=opts, live_role=role, interrupted=interrupted,
                scheduled=bool(selected and choice.get("timing") == "next"), **kwargs))
        finally:
            _call_process.reset(token)
        try:
            while True:
                done, _ = await asyncio.wait([task], timeout=1)
                if done:
                    return task.result()
                if safe_stop.requested(root, run_id):
                    continue
                latest = current()
                if latest and latest != selected and latest[1].get("timing") != "next":
                    interrupted = True
                    if logger:
                        logger.log(f"Model changed. Retrying {call_name} on its replacement.")
                    break
        finally:
            if not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
                await asyncio.to_thread(owner.stop)


async def _dispatch_agent(
    agent_role_cfg: dict,
    prompt: str,
    working_dir: str,
    config: dict,
    *,
    live_role=None,
    loose_session=None,
    interrupted=False,
    scheduled=False,
    claude_opts: dict | None = None,
    logger=None,
    tracker=None,
    call_name: str = "",
    instructions: str | None = None,
) -> str:
    """Dispatch using a per-agent role config (the dict-with-provider format).

    Resolves ``agent_role_cfg`` against the global provider section, then
    invokes :func:`run_model` with an effective config in which the chosen
    provider's section has been overlaid with the per-agent overrides.

    Role settings take precedence over prebuilt Claude options.
    """
    provider, merged_provider_cfg = resolve_agent_provider_config(
        config, agent_role_cfg
    )
    if not call_name.endswith("_screen"):
        name = agent_role_cfg.get("model") or merged_provider_cfg.get("model")
        if not name and provider == "claude":
            name = (claude_opts or {}).get("model") or make_claude_options(merged_provider_cfg)["model"]
        handle = _model_handle(call_name)
        effort = model_handoff.live_effort(_HB["dir"], _HB.get("switch_run"),
                                           "chair" if handle == "strategist" else handle, provider, name)
        if effort:
            change = {"thinking_level": effort.upper()} if provider == "gemini" else {"reasoning_effort": effort}
            agent_role_cfg = {**agent_role_cfg, **change}
            merged_provider_cfg = {**merged_provider_cfg, **change}
    effective_config = dict(config)
    effective_config[provider] = merged_provider_cfg

    if provider == "claude" and claude_opts:
        effective_claude_opts = dict(claude_opts)
        auth_mode = merged_provider_cfg.get("provider", "subscription")
        if auth_mode in agent_role_cfg:
            effective_claude_opts.update(make_claude_options(merged_provider_cfg))
        for key in ("cli_path", "model", "permission_mode", "reasoning_effort", "tools", "call_timeout_seconds"):
            if key in agent_role_cfg:
                effective_claude_opts[key] = agent_role_cfg[key]
        if "call_timeout_seconds" not in effective_claude_opts and "call_timeout_seconds" in merged_provider_cfg:
            effective_claude_opts["call_timeout_seconds"] = merged_provider_cfg["call_timeout_seconds"]
    else:
        effective_claude_opts = claude_opts

    opts = effective_claude_opts if provider == "claude" and effective_claude_opts else {}
    model = agent_role_cfg.get("model") or opts.get("model") or merged_provider_cfg.get("model")
    if not model and provider == "claude":
        model = make_claude_options(merged_provider_cfg)["model"]
    if loose_session is not None:
        # The Loose checkpoint is also used by Safe Stop. A model switch cannot inherit it.
        old_provider = loose_session.get("session_provider") or ("claude" if loose_session.get("session_started") else None)
        warm = (old_provider == provider and loose_session.get("session_model") == model
                and loose_session.get("session_id"))
        sid = warm or (str(uuid.uuid4()) if provider=="claude" else None)
        if provider=="claude":
            effective_claude_opts = dict(opts or make_claude_options(merged_provider_cfg, working_dir))
            effective_claude_opts["continue_session_id" if warm else "fixed_session_id"] = sid
        loose_session.update(session_id=sid, session_started=bool(sid), session_model=model, session_provider=provider)
    handoff = None if scheduled or call_name.startswith("private_") else model_handoff.pending(_HB["dir"], config, _model_handle(call_name), provider, model, live_role, interrupted)
    if handoff:
        prompt += handoff[2]
    hb = _call_started(provider, {**merged_provider_cfg,
                                  **{k: opts[k] for k in ("model", "reasoning_effort") if opts.get(k)},
                                  **agent_role_cfg}, call_name)
    stop_token = safe_stop.current_call.set(hb)
    outcome = "error"
    waited = 0.0
    timeout_retries = 0
    try:
        while True:
            try:
                await safe_stop.checkpoint()
                import family_capacity
                async with family_capacity.turn(run_dir(), run_id(), config, working_dir, call_name or "") as notice:
                    result = await run_model(
                        provider,
                        prompt + notice,
                        working_dir,
                        effective_config,
                        claude_opts=effective_claude_opts,
                        logger=logger,
                        tracker=tracker,
                        call_name=call_name,
                        instructions=instructions,
                        **({"progress_session": loose_session} if loose_session is not None else {}),
                    )
                outcome = "ok"
                if handoff:
                    model_handoff.consumed(handoff)
                if not call_name.startswith("private_"):
                    _ingest_board_from_call(working_dir, call_name, result)
                return result
            except asyncio.CancelledError:
                outcome = "cancelled"
                raise
            except safe_stop.SafeStop:
                outcome = "stopped"
                raise
            except ModelRunnerError as exc:
                await safe_stop.checkpoint()
                if exc.error_type == "workspace_unavailable":
                    outcome = "workspace unavailable"
                    raise
                if exc.error_type == "timeout" and timeout_retries < 3:
                    timeout_retries += 1
                    if logger:
                        logger.log(f"[{provider}] {call_name} timed out; resuming/retrying (attempt {timeout_retries + 1})")
                    continue
                limit = exc if isinstance(exc, UsageLimitError) else None
                # Codex and Gemini report limits as ordinary CLI errors.
                if limit is None and is_usage_limit(str(exc), (exc.stderr or "")[-2000:], (exc.stdout or "")[-2000:]):
                    limit = UsageLimitError(exc.provider, "usage_limit", str(exc.args[0] if exc.args else exc),
                                            exit_code=exc.exit_code, stderr=exc.stderr, stdout=exc.stdout)
                if limit is None:
                    raise
                message = str(limit.args[0] if limit.args else limit)
                started = time.time()
                if await wait_for_quota(provider, message, config, waited, hb):
                    waited += time.time() - started
                    if logger:
                        logger.log(f"[{provider}] retrying {call_name} after quota wait")
                    continue          # the Claude call resumes its own session
                outcome = "usage limit"
                if limit is exc:
                    raise
                raise limit from exc
    finally:
        safe_stop.current_call.reset(stop_token)
        _call_ended(hb, outcome)
