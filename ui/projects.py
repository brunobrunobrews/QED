"""Projects: one folder per theorem, listed in the sidebar.

A project is a run folder with a ``problem.tex``. Its display name lives in
``project.yaml``; its run settings in ``project_config.yaml`` (copied from the
defaults when the project is created, then edited on its settings page). The
folder path itself stays out of sight: it is shown only in project settings.

Projects live under ``ui/proof_runs``; folders elsewhere can be added with
``add_external`` (kept in ``proof_runs/.external.json``).
"""

from __future__ import annotations

import datetime
import json
import os
import re
import subprocess
import time

import yaml

from utils import DEFAULT_OUTPUT_ROOT, ORIGINAL_CONFIG_PATH, load_config

ROOT = DEFAULT_OUTPUT_ROOT
DEFAULTS_PATH = os.path.join(ROOT, "defaults.yaml")
EXTERNAL = os.path.join(ROOT, ".external.json")
PID_FILE = ".ui_pid"

MODELS = {"Opus 5.5": "claude-opus-5-5", "Sonnet 5.5": "claude-sonnet-5-5", "Haiku 5.5": "claude-haiku-5-5"}
EFFORTS = ("low", "medium", "high", "xhigh", "max")
# Agents whose model / effort the quick chips leave alone: cheap helpers by design.
_KEEP = ("librarian", "verdict")


# ---------------------------------------------------------------------------
# Listing
# ---------------------------------------------------------------------------

def _external() -> list[str]:
    try:
        return [p for p in json.load(open(EXTERNAL, encoding="utf-8")) if os.path.isdir(p)]
    except (OSError, ValueError):
        return []


def add_external(path: str) -> bool:
    path = os.path.abspath(path)
    if not os.path.exists(os.path.join(path, "problem.tex")):
        return False
    paths = _external()
    if path not in paths:
        os.makedirs(ROOT, exist_ok=True)
        json.dump(paths + [path], open(EXTERNAL, "w", encoding="utf-8"), indent=1)
    return True


def remove_external(path: str) -> None:
    paths = [p for p in _external() if os.path.abspath(p) != os.path.abspath(path)]
    json.dump(paths, open(EXTERNAL, "w", encoding="utf-8"), indent=1)


def all_dirs() -> list[str]:
    found = []
    if os.path.isdir(ROOT):
        for name in os.listdir(ROOT):
            d = os.path.join(ROOT, name)
            if os.path.isfile(os.path.join(d, "problem.tex")):
                found.append(d)
    return found + [p for p in _external() if p not in found]


def statement(out: str) -> str:
    """The problem as plain text: LaTeX environments and commands dropped."""
    try:
        tex = open(os.path.join(out, "problem.tex"), encoding="utf-8").read()
    except OSError:
        return ""
    tex = re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "", tex)   # e.g. a "\b" read as a backspace
    tex = re.sub(r"\\?(b?egin|end)\{[^}]*\}", " ", tex)
    tex = re.sub(r"\\(label|ref|cite)\{[^}]*\}", " ", tex)
    return " ".join(tex.split())


def _short(text: str, n: int = 64) -> str:
    if len(text) <= n:
        return text
    cut = text[:n].rsplit(" ", 1)[0]
    return cut.rstrip(",;:.") + "…"


def meta(out: str) -> dict:
    try:
        return yaml.safe_load(open(os.path.join(out, "project.yaml"), encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        return {}


def name(out: str) -> str:
    return meta(out).get("name") or _short(statement(out)) or os.path.basename(out)


def rename(out: str, new: str) -> None:
    m = meta(out)
    m["name"] = new.strip()
    yaml.safe_dump(m, open(os.path.join(out, "project.yaml"), "w", encoding="utf-8"), sort_keys=False,
                   allow_unicode=True)


def last_change(out: str) -> float:
    best = 0.0
    for rel in ("decomposition/log.txt", "TOKEN_USAGE.md", "board", "problem.tex"):
        try:
            best = max(best, os.path.getmtime(os.path.join(out, rel)))
        except OSError:
            pass
    return best


def ago(ts: float) -> str:
    if not ts:
        return ""
    s = time.time() - ts
    if s < 60:
        return "just now"
    if s < 3600:
        return f"{int(s // 60)}m ago"
    if s < 86400:
        return f"{int(s // 3600)}h ago"
    if s < 7 * 86400:
        return f"{int(s // 86400)}d ago"
    return datetime.date.fromtimestamp(ts).isoformat()


# ---------------------------------------------------------------------------
# Running processes (survive a page reload: the pid is kept in the folder)
# ---------------------------------------------------------------------------

def save_pid(out: str, pid: int) -> None:
    open(os.path.join(out, PID_FILE), "w").write(str(pid))


def pid(out: str) -> int | None:
    try:
        return int(open(os.path.join(out, PID_FILE)).read().strip())
    except (OSError, ValueError):
        return None


def _alive(p: int) -> bool:
    if os.name == "nt":
        r = subprocess.run(["tasklist", "/FI", f"PID eq {p}", "/NH"], capture_output=True, text=True)
        return str(p) in r.stdout
    try:
        os.kill(p, 0)
        return True
    except OSError:
        return False


def running(out: str) -> bool:
    p = pid(out)
    if p is None:
        return False
    if _alive(p):
        return True
    try:
        os.remove(os.path.join(out, PID_FILE))
    except OSError:
        pass
    return False


def kill(out: str) -> None:
    p = pid(out)
    if p is None:
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(p), "/T", "/F"], capture_output=True)
    else:
        import signal
        try:
            os.killpg(os.getpgid(p), signal.SIGTERM)
        except OSError:
            pass
    try:
        os.remove(os.path.join(out, PID_FILE))
    except OSError:
        pass


# ---------------------------------------------------------------------------
# Status
# ---------------------------------------------------------------------------

STATUS_GROUP = {"Running": "running", "Paused": "open", "Stopped": "open", "Not started": "open",
                "Failed": "open", "Proof verified": "proved", "Complete": "proved"}


def status(out: str) -> str:
    import strategies
    from utils import decomp_failed, is_pipeline_complete, proof_succeeded
    if running(out):
        return "Running"
    if not os.path.isdir(os.path.join(out, "decomposition")) and not os.path.isdir(
            os.path.join(out, "related_info")):
        return "Not started"
    try:
        if strategies.paused(out):
            return "Paused"
    except Exception:
        pass
    if is_pipeline_complete(out):
        return "Complete"
    if proof_succeeded(out):
        return "Proof verified"
    if decomp_failed(out):
        return "Failed"
    return "Stopped"


# ---------------------------------------------------------------------------
# Creating and configuring
# ---------------------------------------------------------------------------

def _slug(text: str) -> str:
    words = re.findall(r"[a-z0-9]+", text.lower())[:6]
    return "-".join(words) or "project"


def defaults() -> dict:
    path = DEFAULTS_PATH if os.path.exists(DEFAULTS_PATH) else ORIGINAL_CONFIG_PATH
    try:
        return load_config(path)
    except Exception:
        return {}


def save_defaults(cfg: dict) -> None:
    os.makedirs(ROOT, exist_ok=True)
    yaml.safe_dump(cfg, open(DEFAULTS_PATH, "w", encoding="utf-8"), sort_keys=False, allow_unicode=True)


def create(problem: str, title: str = "") -> str:
    """New project folder with the problem and a copy of the default settings."""
    plain = " ".join(re.sub(r"\\(begin|end)\{[^}]*\}", " ", problem).split())
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    out = os.path.join(ROOT, f"{_slug(title or plain)}_{stamp}")
    os.makedirs(out, exist_ok=True)
    tex = problem if "\\begin{" in problem else f"\\begin{{theorem}}\n{problem.strip()}\n\\end{{theorem}}\n"
    open(os.path.join(out, "problem.tex"), "w", encoding="utf-8", newline="\n").write(tex)
    yaml.safe_dump({"name": title.strip() or _short(plain), "created": stamp},
                   open(os.path.join(out, "project.yaml"), "w", encoding="utf-8"), sort_keys=False,
                   allow_unicode=True)
    save_config(out, defaults())
    return out


def config_path(out: str) -> str:
    return os.path.join(out, "project_config.yaml")


def config(out: str) -> dict:
    """The project's settings: its own file, else (older runs) the config the
    run used, else the defaults."""
    for path in (config_path(out), os.path.join(out, "ui_run_config.yaml"), os.path.join(out, "config_used.yaml")):
        if os.path.exists(path):
            try:
                cfg = load_config(path)
                if cfg:
                    return cfg
            except Exception:
                pass
    return defaults()


def save_config(out: str, cfg: dict) -> None:
    yaml.safe_dump(cfg, open(config_path(out), "w", encoding="utf-8"), sort_keys=False, allow_unicode=True)


# ---------------------------------------------------------------------------
# Quick settings (the chips under the input bar)
# ---------------------------------------------------------------------------

def quick(cfg: dict) -> dict:
    tiers = cfg.get("tiers") or {}
    arch = tiers.get("architect") or {}
    model = arch.get("model") or (cfg.get("claude", {}).get("subscription", {}) or {}).get("model", "")
    effort = arch.get("reasoning_effort") or cfg.get("claude", {}).get("reasoning_effort", "")
    branches = int(((cfg.get("decomposition") or {}).get("parallel") or {}).get("branches", 1) or 1)
    label = next((k for k, v in MODELS.items() if v == model), model or "default")
    return {"model": label, "effort": effort or "default", "branches": branches}


def _walk(node, fn, path=()):
    if isinstance(node, dict):
        for k, v in node.items():
            if isinstance(v, (dict, list)):
                _walk(v, fn, path + (k,))
            else:
                fn(node, k, v, path)
    elif isinstance(node, list):
        for v in node:
            _walk(v, fn, path)


def apply_quick(cfg: dict, model: str | None = None, effort: str | None = None,
                branches: int | None = None) -> dict:
    """Set every Claude model / every effort (helpers excepted) and the branch count."""
    def fn(d, k, v, path):
        if any(p in _KEEP for p in path):
            return
        if model and k == "model" and isinstance(v, str) and v.startswith("claude-") and "bedrock" not in path:
            d[k] = MODELS.get(model, model)
        if effort and k == "reasoning_effort" and "codex" not in path and "gemini" not in path:
            d[k] = effort
    _walk(cfg, fn)
    if branches:
        cfg.setdefault("decomposition", {}).setdefault("parallel", {})["branches"] = int(branches)
    return cfg
