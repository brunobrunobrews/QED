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
    if os.name == "nt":
        # Avoid a blocking tasklist subprocess on every UI poll.
        import _winapi
        if not 0 < p <= 0xffffffff:
            return False
        try:
            handle = _winapi.OpenProcess(_winapi.SYNCHRONIZE, False, p)
        except OSError as exc:
            # Only discard the PID file when Windows says the PID is invalid.
            return exc.winerror != 87
        try:
            return _winapi.WaitForSingleObject(handle, 0) == _winapi.WAIT_TIMEOUT
        finally:
            _winapi.CloseHandle(handle)
    try:
        # Check /proc/<pid>/stat on Linux to avoid treating zombie children as alive
        stat_p = f"/proc/{p}/stat"
        if os.path.exists(stat_p):
            st = open(stat_p, encoding="utf-8", errors="ignore").read()
            rp = st.rfind(")")
            if rp != -1 and st[rp + 2:rp + 3] == "Z":
                return False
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
        with open(os.path.join(out, "heartbeat.json"), encoding="utf-8") as f:
            hb = json.load(f)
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
    return {"state": state, "age": age, "stage": (hb or {}).get("stage", ""),
            "active": (hb or {}).get("active", []) if alive else [],
            "recent": (hb or {}).get("recent", []), "ended": (hb or {}).get("ended", ""),
            "since": launched, "waiting_until": (hb or {}).get("waiting_until", 0) if alive else 0}


def kill(out: str) -> None:
    p = pid(out)
    if p is not None:
        if os.name == "nt":
            # Verify the PID still belongs to a Python/bash/QED process before force-killing
            r = subprocess.run(
                ["tasklist", "/FI", f"PID eq {p}", "/FO", "CSV", "/NH"],
                capture_output=True, text=True,
            )
            line = (r.stdout or "").lower()
            if any(tok in line for tok in ("python", "bash", "sh.exe", "claude", "node", "codex", "agy")):
                subprocess.run(["taskkill", "/PID", str(p), "/T", "/F"], capture_output=True)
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
    for fname in (PID_FILE, "usage_limit.json"):
        try:
            os.remove(os.path.join(out, fname))
        except OSError:
            pass


# ---------------------------------------------------------------------------
# Status
# ---------------------------------------------------------------------------

STATUS_GROUP = {"Running": "running", "Waiting for quota": "running", "Awaiting approval": "open",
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
    import hitl
    import strategies
    from utils import decomp_failed, is_pipeline_complete, proof_succeeded
    if running(out):
        note = usage_limit(out)
        return "Waiting for quota" if note and note.get("waiting") else "Running"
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
    if is_pipeline_complete(out):
        return "No proof"
    if decomp_failed(out):
        return "Failed"
    hb = heartbeat(out, alive=False)
    if str(hb.get("ended") or "").startswith("crashed"):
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
                    return cfg
            except Exception:
                pass
    return defaults()


def save_config(out: str, cfg: dict) -> None:
    yaml.safe_dump(cfg, open(config_path(out), "w", encoding="utf-8"), sort_keys=False, allow_unicode=True)


# ---------------------------------------------------------------------------
# Quick settings (the chips under the input bar)
# ---------------------------------------------------------------------------

# The three model tiers the chips edit, and the agents that follow each.
TIERS = {
    "strategist": "Strategist and strategy judge: map the routes and decide which stay open.",
    "architect": "Decomposer, key prover, regulator; also the single prover and the verifiers. "
                 "An agent with its own effort in the settings (the regulator: high) keeps it.",
    "worker": "Detail prover: routine steps and assembly (split mode).",
}
# Roles the model wheel edits: the three model tiers (+ per-seat strategist overrides).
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
CODEX_EFFORTS = ("low", "medium", "high", "xhigh", "max", "ultra")
# How each provider names its effort levels in its own interface. The saved value stays
# the config value (Codex: model_reasoning_effort; Gemini: thinking_level, upper case).
# Claude and Gemini docs use the config names themselves.
EFFORT_NAMES = {"codex": {"low": "Low", "medium": "Medium", "high": "High", "xhigh": "Extra High",
                          "max": "Max", "ultra": "Ultra"}}


def effort_label(provider: str, value: str) -> str:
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
        return CODEX_EFFORTS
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


def _seat_cfg(cfg: dict, idx: int, create: bool = False) -> dict:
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
        if not models[idx - 1].get("provider"):
            prov, mod = _model_of(cfg, base)
            models[idx - 1]["provider"] = prov
            if mod:
                models[idx - 1]["model"] = mod
        return models[idx - 1]
    if isinstance(models, list) and 0 <= idx - 1 < len(models) and isinstance(models[idx - 1], dict) and (models[idx - 1].get("model") or models[idx - 1].get("provider")):
        return {**base, **models[idx - 1]}
    return base


def quick(cfg: dict) -> dict:
    """Per tier: provider, model label and effort; plus per-seat strategist overrides and branches."""
    out = {}
    for t in ROLES:
        tc = _role_cfg(cfg, t)
        prov, model = _model_of(cfg, tc)
        out[t], out[f"{t}_provider"], out[f"{t}_model_id"] = _label(model), prov, model
        out[f"{t}_effort"] = _effort_of(cfg, tc)
    sc = max(1, min(5, int(((cfg.get("decomposition") or {}).get("strategist") or {}).get("count", 3))))
    out["strategist_count"] = sc
    for i in range(1, sc + 1):
        k = f"strategist_{i}"
        tc = _seat_cfg(cfg, i)
        prov, model = _model_of(cfg, tc)
        out[k], out[f"{k}_provider"], out[f"{k}_model_id"] = _label(model), prov, model
        out[f"{k}_effort"] = _effort_of(cfg, tc)
    out["branches"] = int(((cfg.get("decomposition") or {}).get("parallel") or {}).get("branches", 1) or 1)
    hitl_cfg = ((cfg.get("decomposition") or {}).get("hitl") or {})
    out["hitl_mode"] = "hitl" if str(hitl_cfg.get("mode", "auto")).lower() == "hitl" else "auto"
    raw_mode = str((cfg.get("prover") or {}).get("mode", "tight")).strip().lower()
    out["harness_mode"] = "loose" if raw_mode == "loose" else "tight"
    return out


_UNTIERED = ("single_prover", "structural_verifier", "detailed_verifier")


def _untiered(cfg: dict) -> list[dict]:
    """Agents without a tier that follow the architect: single prover and verifiers."""
    roles = ((cfg.get("decomposition") or {}).get("models") or {})
    return [roles[n] for n in _UNTIERED if isinstance(roles.get(n), dict) and "tier" not in roles[n]]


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
    **chips,
) -> dict:
    """``strategist=``, ``strategist_1..N=``, ``architect=``, ``worker=`` set a role's model (a
    picker label or a model id; the provider follows the model);
    ``<tier>_effort=`` its effort. The architect's also apply to the agents
    without a tier (single prover, verifiers) and, for Claude, the default
    model. ``branches`` is the number of strategies attempted at once."""
    claude = cfg.setdefault("claude", {})
    for key, val in chips.items():
        if not val:
            continue
        m_seat = re.fullmatch(r"strategist_(\d+)(?:_(effort))?", key)
        if m_seat:
            seat_idx = max(1, min(5, int(m_seat.group(1))))
            tc = _seat_cfg(cfg, seat_idx, create=True)
            if m_seat.group(2) == "effort":
                _set_effort(tc, tc.get("provider", "claude"), val)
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
            if tier == "architect" and prov == "claude":
                for opt in ("subscription", "api_key"):
                    if isinstance(claude.get(opt), dict) and str(claude[opt].get("model", "")).startswith("claude-"):
                        claude[opt]["model"] = model
    if branches:
        cfg.setdefault("decomposition", {}).setdefault("parallel", {})["branches"] = int(branches)
    if hitl_mode in ("auto", "hitl"):
        hc = cfg.setdefault("decomposition", {}).setdefault("hitl", {})
        hc["mode"] = hitl_mode
        if hitl_mode == "hitl":
            hc.setdefault("pause_after_map", True)
            hc.setdefault("pause_after_plan", True)
    if harness_mode in ("tight", "loose"):
        cfg.setdefault("prover", {})["mode"] = harness_mode
    if strategist_count is not None:
        cfg.setdefault("decomposition", {}).setdefault("strategist", {})["count"] = max(1, min(5, int(strategist_count)))
    return cfg
