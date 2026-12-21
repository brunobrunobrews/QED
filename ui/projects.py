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
PREFS_PATH = os.path.join(ROOT, ".ui_prefs.json")
PID_FILE = ".ui_pid"


def ui_scale() -> float:
    """Persisted global UI scale factor (1.0 = 100%)."""
    try:
        data = json.load(open(PREFS_PATH, encoding="utf-8"))
        val = float(data.get("ui_scale", 1.0))
        return max(0.8, min(1.3, round(val, 2)))
    except (OSError, ValueError, TypeError, AttributeError):
        return 1.0


def save_ui_scale(scale: float) -> None:
    os.makedirs(ROOT, exist_ok=True)
    try:
        data = json.load(open(PREFS_PATH, encoding="utf-8"))
        if not isinstance(data, dict):
            data = {}
    except (OSError, ValueError):
        data = {}
    data["ui_scale"] = max(0.8, min(1.3, round(float(scale), 2)))
    json.dump(data, open(PREFS_PATH, "w", encoding="utf-8"), indent=1)

# Model picker choices, newest first in each family (exact API ids).
MODELS = {
    "Fable 5.2": "claude-fable-5-2",
    "Opus 5.5": "claude-opus-5-5", "Opus 5": "claude-opus-5", "Opus 4.8": "claude-opus-4-8",
    "Opus 4.7": "claude-opus-4-7", "Opus 4.6": "claude-opus-4-6",
    "Sonnet 5.5": "claude-sonnet-5-5", "Sonnet 5": "claude-sonnet-5", "Sonnet 4.6": "claude-sonnet-4-6",
    "Haiku 5.5": "claude-haiku-5-5", "Haiku 4.5": "claude-haiku-4-5",
}
EFFORTS = ("low", "medium", "high", "xhigh", "max")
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
        data = yaml.safe_load(open(os.path.join(out, "project.yaml"), encoding="utf-8"))
        return data if isinstance(data, dict) else {}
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

def save_pid(out: str, pid_val: int) -> None:
    payload = {"pid": int(pid_val), "started": time.time()}
    with open(os.path.join(out, PID_FILE), "w", encoding="utf-8") as f:
        json.dump(payload, f)


def pid(out: str) -> int | None:
    try:
        raw = open(os.path.join(out, PID_FILE), encoding="utf-8").read().strip()
        if raw.startswith("{"):
            return int(json.loads(raw)["pid"])
        return int(raw)
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _alive(p: int) -> bool:
    from launch_guard import alive
    return alive(p)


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


QUIET_AFTER = 20   # seconds without a beat (the pipeline beats every 5 s)
STARTUP = 300      # the smoke test takes at most a few minutes


def heartbeat(out: str, alive: bool | None = None) -> dict:
    """The pipeline's heartbeat (heartbeat.json, see model_runner).

    state: "alive" (a beat in the last QUIET_AFTER s), "quiet" (the process lives but
    has not beaten for longer: stuck or busy outside the event loop), "starting" (the
    process lives and has not beaten yet: run.sh's smoke test), "silent" (alive, never
    beaten, launched over STARTUP s ago: a run started by an older version, or a smoke
    test that hangs), "ended" or "none".
    """
    alive = running(out) if alive is None else alive
    try:
        from shared.locks import read_json
        hb = read_json(os.path.join(out, "heartbeat.json"))
    except (OSError, ValueError):
        hb = None
    try:
        launched = os.path.getmtime(os.path.join(out, PID_FILE))
    except OSError:
        launched = None
    if hb and alive and launched and hb.get("ts", 0) < launched - 1:
        hb = None                      # left over from an earlier run
    age = time.time() - hb["ts"] if hb else None
    if alive:
        if hb is None:
            state = "starting" if launched and time.time() - launched < STARTUP else "silent"
        else:
            state = "alive" if age <= QUIET_AFTER else "quiet"
    else:
        state = "ended" if hb else "none"
    return {"loose_checkpoint": alive and (hb or {}).get("loose_checkpoint", False),
            "abort_safe_stop": alive and (hb or {}).get("abort_safe_stop", False),
            "safe_stop": alive and (hb or {}).get("safe_stop", False),
            "live_agents": alive and (hb or {}).get("live_agents", False),
            "live_effort": alive and (hb or {}).get("live_effort", False),
            "method_watch": alive and (hb or {}).get("method_watch", False),
            "watcher_effort": alive and (hb or {}).get("watcher_effort", False),
            "live_timing": alive and (hb or {}).get("live_timing", False),
            "live_strategy_controls": alive and (hb or {}).get("live_strategy_controls", False),
            "live_plan_budget": alive and (hb or {}).get("live_plan_budget", False),
            "decision_guidance": alive and (hb or {}).get("decision_guidance", False),
            "live_branches": alive and (hb or {}).get("live_branches", False),
            "switch_run": (hb or {}).get("switch_run") if alive else None,
            "state": state, "age": age, "stage": (hb or {}).get("stage", ""),
            "active": (hb or {}).get("active", []) if alive else [],
            "recent": (hb or {}).get("recent", []), "ended": (hb or {}).get("ended", ""),
            "since": launched, "waiting_until": (hb or {}).get("waiting_until", 0) if alive else 0}


def kill(out: str, *, expected_pid: int | None = None) -> None:
    p = pid(out)
    if expected_pid is not None and p != expected_pid:
        raise RuntimeError("Run changed")
    if p is not None:
        if os.name == "nt":
            # Verify the PID still belongs to a Python/bash/QED process before force-killing
            r = subprocess.run(
                ["tasklist", "/FI", f"PID eq {p}", "/FO", "CSV", "/NH"],
                capture_output=True, text=True, timeout=10,
            )
            line = (r.stdout or "").lower()
            if any(tok in line for tok in ("python", "bash", "sh.exe", "claude", "node", "codex", "agy")):
                subprocess.run(["taskkill", "/PID", str(p), "/T", "/F"], capture_output=True, timeout=15)
        else:
            import signal
            try:
                pgid = os.getpgid(p)
                os.killpg(pgid, signal.SIGTERM)
                deadline = time.time() + 3.0
                while time.time() < deadline and _alive(p):
                    time.sleep(0.15)
                if _alive(p):
                    os.killpg(pgid, signal.SIGKILL)
            except OSError:
                pass
    if expected_pid is not None and (_alive(expected_pid) or pid(out) != expected_pid):
        return
    from shared.model_runner import clear_usage_limit
    clear_usage_limit(out)
    try:
        os.remove(os.path.join(out, PID_FILE))
    except OSError:
        pass


# ---------------------------------------------------------------------------
# Status
# ---------------------------------------------------------------------------

STATUS_GROUP = {"Running": "running", "Waiting": "running", "Waiting for quota": "running", "Awaiting approval": "open",
                "Paused": "open", "Stopped": "open", "Not started": "open",
                "Failed": "open", "Usage limit": "open", "No proof": "open",
                "Proof verified": "proved", "Complete": "proved"}


def usage_limit(out: str) -> dict | None:
    """The note the pipeline leaves when the account ran out of usage (None if none)."""
    try:
        with open(os.path.join(out, "usage_limit.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def status(out: str) -> str:
    from shared import hitl
    from modes.tight import strategies
    from utils import decomp_failed, is_pipeline_complete, proof_succeeded
    if running(out):
        note = usage_limit(out)
        if note and note.get("waiting"):
            return "Waiting for quota"
        if os.path.isdir(os.path.join(out, "subprojects")):
            from modes.tight import branches
            from shared import safe_stop
            from shared import subprojects
            occupied = {subprojects.slot(r) for r in subprojects.requests(out) if r["state"] == "started"}
            if occupied:
                beat = heartbeat(out, alive=True)
                run = beat.get("switch_run")
                if (run and not beat.get("active") and (beat.get("stage") in ("proof search","hybrid chair") or str(beat.get("stage")).startswith("loose proving"))
                        and not safe_stop.requested(out, run)):
                    slots = branches.names(quick(config(out))["branches"])
                    if all(b in occupied and not subprojects.busy(out, b, run) for b in slots):
                        return "Waiting"
        return "Running"
    if (
        not os.path.isdir(os.path.join(out, "decomposition"))
        and not os.path.isdir(os.path.join(out, "related_info"))
        and not os.path.isdir(os.path.join(out, "loose"))
    ):
        return "Not started"
    if usage_limit(out):
        return "Usage limit"
    try:
        if hitl.active_gate(out):
            return "Awaiting approval"
    except Exception:
        pass
    try:
        if strategies.paused(out):
            return "Paused"
    except Exception:
        pass
    # Only a verified proof counts as proved: the summary is also written when the
    # retry limits ran out without one.
    if proof_succeeded(out):
        return "Complete" if is_pipeline_complete(out) else "Proof verified"
    if str(heartbeat(out, alive=False).get("ended") or "").startswith("crashed"):
        return "Stopped"
    if is_pipeline_complete(out):
        return "No proof"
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
        cfg = with_agent_roles(load_config(path))
        # Only migrate the template for newly created projects. This function
        # can run before the UI adds code/ to sys.path.
        dec = cfg.setdefault("decomposition", {})
        if "research" not in dec and path != ORIGINAL_CONFIG_PATH:
            original = load_config(ORIGINAL_CONFIG_PATH)
            dec["research"] = dict(original.get("decomposition", {}).get("research", {}))
        return cfg
    except Exception:
        return {}


def save_defaults(cfg: dict) -> None:
    os.makedirs(ROOT, exist_ok=True)
    yaml.safe_dump(cfg, open(DEFAULTS_PATH, "w", encoding="utf-8"), sort_keys=False, allow_unicode=True)


def create(problem: str, title: str = "", cfg: dict | None = None) -> str:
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
    save_config(out, cfg or defaults())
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
                    return with_orchestrator(cfg)
            except Exception:
                pass
    return defaults()


def save_config(out: str, cfg: dict) -> None:
    import tempfile
    from shared.locks import replace_file
    with tempfile.NamedTemporaryFile("w", dir=out, encoding="utf-8", delete=False) as stream:
        yaml.safe_dump(cfg, stream, sort_keys=False, allow_unicode=True)
    replace_file(stream.name, config_path(out))


# ---------------------------------------------------------------------------
# Quick settings (the chips under the input bar)
# ---------------------------------------------------------------------------

# The model tiers the chips edit, and the agents that follow each.
TIERS = {
    "orchestrator": "Directs Hybrid research, synthesizes strategy maps and reviews family decisions.",
    "strategist": "Strategist seats, Strategy Judge, Key Prover and Researcher.",
    "architect": "Decomposer, Cartographer, Regulator, Single Prover and reviewers. "
                 "An agent with its own effort in the settings (the regulator: high) keeps it.",
    "worker": "Detail Prover, proof assembly and Evidence Extractor.",
    "librarian": "Literature Survey, Proof Summary, Teacher and Connector.",
}
# The same categories as Hybrid uses them: name, what follows it.
HYBRID_CATEGORIES = {
    "orchestrator": ("Allocator", "Attention Allocator."),
    "strategist": ("Explorers", "Explorers and the opening readers."),
    "architect": ("Review", "Blind Referees, Immune System, Methodologist and final writeup."),
    "worker": ("Support", "Messenger and routine help."),
    "librarian": ("Synthesis", "Field Synthesizer, literature survey and final summary."),
}
# Roles the model wheel edits: the model tiers (+ per-seat strategist overrides).
ROLES = dict(TIERS)


def _role_cfg(cfg: dict, role: str, create: bool = False) -> dict:
    """The config dict a role's model lives in (a tier, or decomposition.models.<role>)."""
    if role in TIERS:
        tiers = cfg.setdefault("tiers", {}) if create else (cfg.get("tiers") or {})
        return tiers.setdefault(role, {"provider": "claude"}) if create else (tiers.get(role) or {})
    models = cfg.setdefault("decomposition", {}).setdefault("models", {}) if create else         ((cfg.get("decomposition") or {}).get("models") or {})
    if create:
        d = models.setdefault(role, {"provider": "claude", "model": "claude-haiku-5-5"})
        d.pop("tier", None)
        return d
    return models.get(role) or {"provider": "claude", "model": "claude-haiku-5-5"}


# Other providers (ids from the providers' model pages, Dec 2026). agy runs Gemini, codex runs GPT.
GEMINI_MODELS = {
    "Gemini 4 Carbon": "gemini-4-carbon", "Gemini 4 Neon": "gemini-4-neon",
    "Gemini 4 Hydrogen": "gemini-4-hydrogen", "Gemini 3.8 Flash": "gemini-3.8-flash",
    "Gemini 3.6 Flash": "gemini-3.6-flash", "Gemini 3.5 Lite": "gemini-3.5-flash-lite",
}
CODEX_MODELS = {
    "GPT-6.3 Astra": "gpt-6.3-astra",
    "GPT-6.2 Astra": "gpt-6.2-astra", "GPT-6.2 Sol": "gpt-6.2-sol", "GPT-6 Astra": "gpt-6-astra",
    "GPT-6.1 Sol": "gpt-6.1-sol", "GPT-6.1 Terra": "gpt-6.1-terra", "GPT-6 Luna": "gpt-6-luna",
}
CATALOG = {**{k: ("claude", v) for k, v in MODELS.items()},
           **{k: ("gemini", v) for k, v in GEMINI_MODELS.items()},
           **{k: ("codex", v) for k, v in CODEX_MODELS.items()}}
# How each provider names its effort levels in its own interface. The saved value stays
# the config value (Codex: model_reasoning_effort; Gemini: thinking_level, upper case).
# Claude and Gemini docs use the config names themselves.
EFFORT_NAMES = {"codex": {"low": "Low", "medium": "Medium", "high": "High", "xhigh": "Extra High",
                          "max": "Max", "ultra": "Ultra", "persistent": "Persistent", "default": "Default"}}


def effort_label(provider: str, value: str, model: str = "") -> str:
    if provider == "codex" and model.endswith("-astra") and value == "low":
        return "Light"
    return EFFORT_NAMES.get(provider, {}).get(value, value)


def provider_of(model: str) -> str | None:
    """The provider that runs a model id, from its prefix (None if unknown)."""
    m = (model or "").lower()
    if m.startswith("claude-"):
        return "claude"
    if m.startswith("gemini-"):
        return "gemini"
    if re.match(r"(gpt-|o\d|codex-)", m):
        return "codex"
    return None


def efforts(provider: str, model: str = "", cfg: dict | None = None) -> tuple:
    """Effort choices the provider accepts (Gemini: thinking levels, shown in lower case)."""
    if provider == "codex":
        from shared.model_runner import codex_efforts
        return codex_efforts(model)
    if provider == "gemini":
        agy = os.path.basename(((cfg or {}).get("gemini") or {}).get("cli_path", "agy")).lower() in ("agy", "agy.exe")
        if agy and model.lower() != "gemini-4-carbon":
            return ("low", "medium", "high", "xhigh", "max")
        return ("low", "medium", "high")
    return EFFORTS


def _label(model: str) -> str:
    return next((k for k, (_, v) in CATALOG.items() if v == model), model or "default")


def _model_of(cfg: dict, tc: dict) -> tuple[str, str]:
    """(provider, model id) of a tier, falling back to that provider's global model."""
    prov = tc.get("provider", "claude")
    if tc.get("model"):
        return prov, tc["model"]
    if prov == "claude":
        return prov, ((cfg.get("claude") or {}).get("subscription") or {}).get("model", "")
    return prov, (cfg.get(prov) or {}).get("model", "")


def _effort_of(cfg: dict, tc: dict) -> str:
    prov = tc.get("provider", "claude")
    if prov == "gemini":
        v = tc.get("thinking_level") or (cfg.get("gemini") or {}).get("thinking_level", "")
        return str(v).lower() or "default"
    if prov == "codex":
        from shared.model_runner import codex_reasoning_effort
        return codex_reasoning_effort({**(cfg.get(prov) or {}), **tc})
    glob = (cfg.get(prov) or {}).get("reasoning_effort", "")
    return tc.get("reasoning_effort") or glob or "default"


STRATEGIST_LENSES = (
    "Structural & Algebraic",
    "Analytic, Extremal & Combinatorial",
    "Obstruction, Reduction & Duality",
    "Geometric & Topological",
    "Computational & Constructive",
)

_STRATEGIST_LENS_MAP = {
    1: ("Unified (All Mathematical Lenses)",),
    2: ("Structural, Algebraic & Geometric", "Analytic, Constructive & Obstruction"),
    3: ("Structural, Algebraic & Geometric", "Analytic, Extremal & Constructive", "Obstruction, Reduction & Duality"),
    4: ("Structural & Algebraic", "Analytic, Extremal & Constructive", "Obstruction, Reduction & Duality", "Geometric & Topological"),
    5: STRATEGIST_LENSES,
}


def strategist_lenses(count: int) -> tuple[str, ...]:
    return _STRATEGIST_LENS_MAP[max(1, min(5, int(count or 3)))]


def _seat_cfg(cfg: dict, idx: int, create: bool = False, pin: bool = True) -> dict:
    """Config dict for panel strategist seat idx (1..5), inheriting tiers.strategist."""
    base = _role_cfg(cfg, "strategist", create=create)
    strat = cfg.setdefault("decomposition", {}).setdefault("strategist", {}) if create else ((cfg.get("decomposition") or {}).get("strategist") or {})
    models = strat.get("models")
    if create:
        if not isinstance(models, list):
            models = []
            strat["models"] = models
        while len(models) < idx:
            models.append({})
        if not isinstance(models[idx - 1], dict):
            models[idx - 1] = {}
        if pin and not models[idx - 1].get("provider"):
            prov, mod = _model_of(cfg, base)
            models[idx - 1]["provider"] = prov
            if mod:
                models[idx - 1]["model"] = mod
        return models[idx - 1]
    if isinstance(models, list) and 0 <= idx - 1 < len(models) and isinstance(models[idx - 1], dict):
        return {**base, **models[idx - 1]}
    return base


# id -> display name, tier offered when clearing an override.
AGENTS = {
    "chair": ("Orchestrator", "orchestrator"),
    "literature_survey": ("Literature Survey", "librarian"),
    "strategy_judge": ("Strategy Judge", "strategist"),
    "teacher": ("Teacher", "librarian"),
    "synthesizer": ("Synthesizer", "librarian"),
    "immune": ("Immune System", "architect"),
    "messenger": ("Messenger", "worker"),
    "methodologist": ("Methodologist", "architect"),
    "connector": ("Connector", "librarian"),
    "cartographer": ("Cartographer", "architect"),
    "lemma_verifier": ("Lemma Verifier", "architect"),
    "adversarial_reviewer": ("Adversarial Reviewer", "architect"),
    "extractor": ("Evidence Extractor", "worker"),
    "researcher": ("Researcher", "strategist"),
    "decomposer": ("Decomposer", "architect"),
    "key_prover": ("Key Prover", "strategist"),
    "detail_prover": ("Detail Prover", "worker"),
    "single_prover": ("Single Prover", "architect"),
    "regulator": ("Regulator", "architect"),
    "structural_verifier": ("Structural Verifier", "architect"),
    "detailed_verifier": ("Detailed Verifier", "architect"),
    "escalated_verifier": ("Escalation Verifier", "architect"),
    "loose_verifier": ("Writeup Verifier", "architect"),
    "proof_writeup": ("Proof Writeup", "architect"),
    "proof_summary": ("Proof Summary", "librarian"),
}


def agent_settings(cfg, role, create=False):
    if role == "chair":
        role = "strategist"
    def child(d, key):
        return d.setdefault(key, {}) if create else (d.get(key) or {})
    if role in ("literature_survey", "proof_summary", "proof_writeup"):
        return child(child(cfg, "pipeline"), role)
    if role.startswith("loose_"):
        return child(child(cfg, "loose"), role[6:])
    return child(child(child(cfg, "decomposition"), "models"), role)


def with_orchestrator(cfg):
    """Split the old shared tier once, preserving a project's actual decision model."""
    tiers = cfg.setdefault("tiers", {})
    from shared import roles
    key = agent_settings(cfg, "key_prover")
    if key or (cfg.get("loose") or {}).get("prover"):
        resolved = roles.raw(cfg, "key_prover")
        key = agent_settings(cfg, "key_prover", True)
        legacy = (cfg.get("loose") or {}).pop("prover", None)
        if legacy and legacy != resolved:
            cfg.setdefault("legacy_models", {}).setdefault("loose_prover", legacy)
        if key and key != resolved and legacy == resolved:
            cfg.setdefault("legacy_models", {}).setdefault("key_prover", dict(key))
        key.clear()
        key.update(resolved)
        pins = cfg.get("agent_pins") or []
        if "loose_prover" in pins:
            pins.remove("loose_prover")
            if "key_prover" not in pins:
                pins.append("key_prover")
    agent = agent_settings(cfg, "chair", True)
    if "orchestrator" not in tiers:
        inherited = tiers.get(agent.get("tier", "strategist"))
        if not inherited:
            inherited = load_config(ORIGINAL_CONFIG_PATH).get("tiers", {}).get("orchestrator", {})
        tiers["orchestrator"] = {**inherited, **agent} if not agent.get("model") else dict(agent)
        tiers["orchestrator"].pop("tier", None)
        agent.clear()
        if "chair" in cfg.get("agent_pins", []):
            cfg["agent_pins"].remove("chair")
    if not agent or agent.get("tier") == "strategist":
        agent["tier"] = "orchestrator"
    return cfg


def with_agent_roles(cfg):
    """Upgrade legacy defaults once. Existing projects keep their saved calls until edited."""
    tiers = cfg.setdefault("tiers", {})
    with_orchestrator(cfg)
    if "librarian" not in tiers:
        tiers["librarian"] = dict(tiers.get("worker") or {"provider": "claude"})
        for role, (_, tier) in AGENTS.items():
            if tier == "librarian" and role not in cfg.get("agent_pins", []):
                _edit_agent(cfg, role, "inherit")
    return cfg


def agent_tier(cfg, role):
    if role == "key_prover":
        from shared import model_handoff
        return model_handoff.role_for(cfg, role)
    raw = agent_settings(cfg, role)
    if raw.get("tier"):
        return raw["tier"]
    if role in _UNTIERED and role not in cfg.get("agent_pins", []):
        return "architect"
    if role == "escalated_verifier" and not raw:
        return ((cfg.get("decomposition") or {}).get("verification_cascade") or {}).get("escalate_tier", "architect")
    if not raw.get("provider") and not raw.get("model"):
        return AGENTS[role][1]
    return None


def agent_config(cfg, role):
    raw = agent_settings(cfg, role)
    tier = agent_tier(cfg, role)
    from shared import roles
    if role in roles.SPECIALISTS or role in ("methodologist", "key_prover"):
        return roles.agent(cfg, role)
    return {**((cfg.get("tiers") or {}).get(tier) or {}), **raw}


def _edit_agent(cfg, role, value, effort=False):
    current = agent_config(cfg, role)
    raw = agent_settings(cfg, role, True)
    if effort:
        if not raw.get("tier") and not raw.get("provider") and not raw.get("model"):
            raw["tier"] = agent_tier(cfg, role)
        _set_effort(raw, current.get("provider", "claude"), value)
        return
    if value == "inherit":
        tier = AGENTS[role][1]
        if not tier:
            raise ValueError("Select a separate model for this agent.")
        for key in ("provider", "model", "reasoning_effort", "thinking_level", "cli_path"):
            raw.pop(key, None)
        raw["tier"] = tier
        if role in cfg.get("agent_pins", []):
            cfg["agent_pins"].remove(role)
        return
    provider, model = resolve(value)
    resolved = dict(current)
    _set_model(cfg, resolved, provider, model)
    raw.pop("tier", None)
    raw.pop("cli_path", None)
    raw.update(provider=provider, model=model)
    _set_effort(raw, provider, _effort_of(cfg, resolved))
    if role not in cfg.setdefault("agent_pins", []):
        cfg["agent_pins"].append(role)


def quick(cfg: dict) -> dict:
    """Per tier: provider, model label and effort; plus per-seat strategist overrides and branches."""
    from shared import settings  # code/ is on the path once the server or runner starts
    out = {}
    for t in (*ROLES, *AGENTS):
        tc = agent_config(cfg, t) if t in AGENTS else _role_cfg(cfg, t)
        if t == "librarian" and not tc:
            tc = _role_cfg(cfg, "worker")
        prov, model = _model_of(cfg, tc)
        out[t], out[f"{t}_provider"], out[f"{t}_model_id"] = _label(model), prov, model
        out[f"{t}_effort"] = _effort_of(cfg, tc)
    strat = settings.strategist(cfg)
    sc = strat["count"]
    out["strategist_count"] = sc
    out["max_strategies_tried"] = strat["max_strategies_tried"]
    for i in range(1, sc + 1):
        k = f"strategist_{i}"
        tc = _seat_cfg(cfg, i)
        prov, model = _model_of(cfg, tc)
        out[k], out[f"{k}_provider"], out[f"{k}_model_id"] = _label(model), prov, model
        out[f"{k}_effort"] = _effort_of(cfg, tc)
    from hybrid import wakes as watcher_effort
    out["watcher_efforts"] = {}
    for role in watcher_effort.ROLES:
        rule = watcher_effort.policy(cfg, role)
        levels = efforts(out[role+"_provider"], out[role+"_model_id"], cfg)
        for level in ("routine", "deep"):
            if rule[level] not in levels:
                rule[level] = out[role+"_effort"]
        out["watcher_efforts"][role] = rule
    out["branches"] = settings.parallel(cfg)["branches"]
    # "immune" names the Immune System's model here; its on/off value would replace it.
    out.update({k: v for k, v in settings.research(cfg).items() if k not in AGENTS})
    network = {**(cfg.get("network") or {}), **(cfg.get("hybrid") or {})}
    out["communication_capacity"]=network.get("communication_capacity",True)
    out["opening_peers"]=network.get("opening_peers",2 if network.get("opening","inherit")!=0 else 0)
    out["method_watch"]=network.get("method_watch",False)
    out["method_review_every"]=network.get("method_review_every",10)
    out["methodologists"]=network.get("methodologists",1)
    out["opening_readings"]=network.get("opening","inherit") != 0
    out["verified_wave_wake"]=int(network.get("verified_wave_wake", 5))
    out["lightbulb"] = settings.parallel(cfg)["lightbulb"]
    out.update(settings.plans(None, cfg))
    out["loose_verify_rounds"] = settings.clamp(
        "loose_verify_rounds", settings.value(cfg, "loose", "max_verify_rounds", default=5), 5)
    out["hitl_mode"] = settings.hitl(cfg)["mode"]
    out["harness_mode"] = "hybrid" if out["chair_led"] else settings.harness_mode(cfg)
    out["branch_capacity"] = settings.parallel(cfg)["max_concurrent_agents"]
    return out


_UNTIERED = ("single_prover", "structural_verifier", "detailed_verifier")


def _untiered(cfg: dict) -> list[dict]:
    """Agents without a tier that follow the architect: single prover and verifiers."""
    roles = ((cfg.get("decomposition") or {}).get("models") or {})
    return [roles[n] for n in _UNTIERED if n not in cfg.get("agent_pins", []) and isinstance(roles.get(n), dict) and "tier" not in roles[n]]


def _set_effort(d: dict, provider: str, val: str) -> None:
    if provider == "gemini":
        d.pop("reasoning_effort", None)
        d["thinking_level"] = val.upper()
    else:
        d.pop("thinking_level", None)
        d["reasoning_effort"] = val


def _set_model(cfg: dict, d: dict, provider: str, model: str) -> None:
    """Point one tier or agent at a model, keeping its effort when the provider takes it."""
    cur = _effort_of(cfg, d).lower()
    d["provider"], d["model"] = provider, model
    allowed = efforts(provider, model, cfg)
    _set_effort(d, provider, cur if cur in allowed else ("high" if "high" in allowed else allowed[-1]))


def resolve(label_or_id: str) -> tuple[str, str]:
    """(provider, model id) for a picker label or a typed id; ValueError if unknown."""
    if label_or_id in CATALOG:
        return CATALOG[label_or_id]
    prov = provider_of(label_or_id)
    if not prov:
        raise ValueError(f"Unknown model {label_or_id!r}: ids start with claude-, gemini- or gpt-.")
    return prov, label_or_id.strip()


def apply_quick(
    cfg: dict,
    branches: int | None = None,
    hitl_mode: str | None = None,
    harness_mode: str | None = None,
    strategist_count: int | None = None,
    max_strategies_tried: int | None = None,
    weekly_brakes: dict | None = None,
    auto_plan_budget: bool | None = None,
    lightbulb: bool | None = None,
    quota_only: bool | None = None,
    adversarial: bool | None = None,
    prover_residency: bool | None = None,
    seminar: bool | None = None,
    conference: bool | None = None,  # Older Harness clients.
    hybrid: bool | None = None,
    chair_led: bool | None = None,
    chair_edits: bool | None = None,
    methodologist_auto: bool | None = None,
    methodologist_edits: bool | None = None,
    competing: bool | None = None,
    max_decompositions: int | None = None,
    max_revisions: int | None = None,
    max_proof_attempts: int | None = None,
    loose_verify_rounds: int | None = None,
    **chips,
) -> dict:
    """``strategist=``, ``strategist_1..N=``, ``architect=``, ``worker=`` set a role's model (a
    picker label or a model id; the provider follows the model);
    ``<tier>_effort=`` its effort. The architect's also apply to the agents
    without a tier (single prover, verifiers). ``branches`` is the number of strategies attempted at once."""
    from shared import settings  # code/ is on the path once the server or runner starts
    with_orchestrator(cfg)
    if chips.pop("openai_profile",False) is True:
        import openai_profile
        updated=openai_profile.apply(cfg)
        cfg.clear()
        cfg.update(updated)
    if "communication_capacity" in chips:
        val = bool(chips.pop("communication_capacity"))
        cfg.setdefault("network",{})["communication_capacity"]=val
        if "hybrid" in cfg:
            cfg["hybrid"]["communication_capacity"]=val
    if "verified_wave_wake" in chips:
        wave = chips.pop("verified_wave_wake")
        if type(wave) is not int or not 0 <= wave <= 50:
            raise ValueError("Choose 0 to 50 for verified_wave_wake (0 disables).")
        cfg.setdefault("hybrid", {})["verified_wave_wake"] = wave
        cfg.setdefault("network", {})["verified_wave_wake"] = wave
    for key,minimum in (("opening_peers",0),("methodologists",1)):
        if key in chips:
            count=chips.pop(key)
            if type(count) is not int or not minimum<=count<=5:
                raise ValueError(f"Choose {minimum} to 5 for {key}.")
            cfg.setdefault("network",{})[key]=count
    if "method_watch" in chips:
        cfg.setdefault("network",{})["method_watch"]=bool(chips.pop("method_watch"))
    if "method_review_every" in chips:
        count=chips.pop("method_review_every")
        if type(count) is not int or count<1:
            raise ValueError("Choose a positive whole number of completed investigations.")
        cfg.setdefault("network",{})["method_review_every"]=count
    if "opening_readings" in chips:
        cfg.setdefault("network",{})["opening"]="inherit" if chips.pop("opening_readings") else 0
    if any(key in chips for key in ("librarian", "all_agents")):
        with_agent_roles(cfg)
    all_model = chips.pop("all_agents", None)
    if all_model:
        resolve(all_model)
        # Set inherited roles through their tiers. Keep independent agents independent.
        chips.update(dict.fromkeys(TIERS, all_model))
        for role in AGENTS:
            raw = agent_settings(cfg, role)
            if role in _UNTIERED and role not in cfg.get("agent_pins", []):
                chips[role] = "inherit"
            elif not agent_tier(cfg, role) or raw.get("model"):
                chips[role] = all_model
            elif not raw and role not in ("escalated_verifier", "proof_writeup", "loose_prover", "loose_verifier"):
                chips[role] = "inherit"
        for i, seat in enumerate(((cfg.get("decomposition") or {}).get("strategist") or {}).get("models") or [], 1):
            if seat:
                chips[f"strategist_{i}"] = all_model
        models = cfg.setdefault("decomposition", {}).setdefault("models", {})
        models["strategist"] = {"tier": "orchestrator"}
        (cfg["decomposition"].get("verification_cascade") or {}).pop("screen_model", None)
    for key, val in chips.items():
        if not val:
            continue
        agent = key.removesuffix("_effort")
        if agent in AGENTS:
            if val == "inherit" and AGENTS[agent][1] == "librarian":
                tiers = cfg.setdefault("tiers", {})
                tiers.setdefault("librarian", dict(tiers.get("worker") or {"provider": "claude"}))
            _edit_agent(cfg, agent, val, agent != key)
            continue
        m_seat = re.fullmatch(r"strategist_(\d+)(?:_(effort))?", key)
        if m_seat:
            seat_idx = max(1, min(5, int(m_seat.group(1))))
            if val == "inherit":
                _seat_cfg(cfg, seat_idx, create=True)
                cfg["decomposition"]["strategist"]["models"][seat_idx - 1] = {}
                continue
            tc = _seat_cfg(cfg, seat_idx, create=True, pin=not m_seat.group(2))
            if m_seat.group(2) == "effort":
                _set_effort(tc, _seat_cfg(cfg, seat_idx).get("provider", "claude"), val)
            else:
                prov, model = resolve(val)
                _set_model(cfg, tc, prov, model)
            continue
        tier, _, what = key.partition("_")
        if tier not in ROLES:
            continue
        tc = _role_cfg(cfg, tier, create=True)
        followers = _untiered(cfg) if tier == "architect" else []
        if what == "effort":
            prov = tc.get("provider", "claude")
            for d in [tc, *followers]:
                _set_effort(d, prov, val)
        else:
            prov, model = resolve(val)
            for d in [tc, *followers]:
                _set_model(cfg, d, prov, model)
    if branches is not None:
        if int(branches) < 1:
            raise ValueError("Choose at least one strategy branch.")
        cfg.setdefault("decomposition", {}).setdefault("parallel", {})["branches"] = int(branches)
    if max_strategies_tried is not None:
        cfg.setdefault("decomposition", {}).setdefault("strategist", {})["max_strategies_tried"] = max(0, int(max_strategies_tried))
    if hitl_mode in ("auto", "hitl"):
        hc = cfg.setdefault("decomposition", {}).setdefault("hitl", {})
        hc["mode"] = hitl_mode
        if hitl_mode == "hitl":
            hc.setdefault("pause_after_map", True)
            hc.setdefault("pause_after_plan", True)
    if harness_mode in ("tight", "hybrid", "loose"):
        chair_led = harness_mode == "hybrid"
        cfg.setdefault("prover", {})["mode"] = harness_mode
        if chair_led:
            cfg.setdefault("decomposition", {}).setdefault("strategist", {})["enabled"] = True
    if strategist_count is not None:
        cfg.setdefault("decomposition", {}).setdefault("strategist", {})["count"] = settings.clamp("strategists", strategist_count, 3)
    if "watcher_efforts" in chips:
        from hybrid import wakes as watcher_effort
        changes = chips["watcher_efforts"]
        if not isinstance(changes, dict):
            raise ValueError("Invalid watcher effort choices.")
        q = quick(cfg)
        for role, patch in changes.items():
            if role not in watcher_effort.ROLES or not isinstance(patch, dict) or set(patch)-{"dynamic","routine","deep"}:
                raise ValueError("Unknown watcher effort setting.")
            levels = efforts(q[role+"_provider"], q[role+"_model_id"], cfg)
            rule = {**q["watcher_efforts"][role], **patch}
            if type(rule["dynamic"]) is not bool or any(rule[k] not in levels for k in ("routine","deep")):
                raise ValueError("Choose supported watcher reasoning levels.")
            cfg.setdefault("watcher_efforts", {})[role] = rule
    if weekly_brakes is not None:
        cfg.setdefault("usage_limit", {})["weekly_brakes"] = weekly_brakes
    if seminar is None:
        seminar = conference
    # Accept stale clients' quota_only key without letting it turn off Orchestrator reviews.
    for key, value in (("adversarial", adversarial), ("seminar", seminar),
                       ("prover_residency", prover_residency),
                       ("hybrid", hybrid), ("competing", competing),
                       ("chair_led", chair_led), ("methodologist_auto", methodologist_auto),
                       ("methodologist_edits", methodologist_edits if methodologist_edits is not None else chair_edits)):
        if value is not None:
            if not isinstance(value, bool):
                raise ValueError(f"Expected a switch for {key}.")
            policy = cfg.setdefault("decomposition", {}).setdefault("research", {})
            policy[key] = value
            if not value and key == "hybrid":
                policy["competing"] = False
                policy["hybrid"] = False
            if value and not settings.research(cfg)[key]:
                raise ValueError("Enable mapped Tight research and its parent switches first.")
    if lightbulb is not None:
        if not isinstance(lightbulb, bool):
            raise ValueError("Connector must be on or off.")
        cfg.setdefault("decomposition", {}).setdefault("parallel", {})["lightbulb"] = lightbulb
    if auto_plan_budget is not None:
        if not isinstance(auto_plan_budget, bool):
            raise ValueError("Auto plan budget must be enabled or disabled.")
        cfg.setdefault("decomposition", {})["auto_plan_budget"] = auto_plan_budget
    if max_decompositions is not None:
        cfg.setdefault("decomposition", {})["max_decompositions"] = settings.clamp("max_decompositions", max_decompositions, 3)
    if max_revisions is not None:
        cfg.setdefault("decomposition", {})["max_revisions"] = settings.clamp("max_revisions", max_revisions, 2)
    if max_proof_attempts is not None:
        cfg.setdefault("decomposition", {})["max_proof_attempts"] = settings.clamp("max_proof_attempts", max_proof_attempts, 3)
    if loose_verify_rounds is not None:
        cfg.setdefault("loose", {})["max_verify_rounds"] = settings.clamp("loose_verify_rounds", loose_verify_rounds, 5)
    return cfg
