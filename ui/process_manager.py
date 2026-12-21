"""Subprocess management and resume cleanup for decomposition-mode runs."""

import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile

import yaml

from utils import (
    PROJECT_ROOT,
    RUN_SH,
    is_survey_complete,
    decomp_root,
    attempt_dir,
    revision_dir,
    proof_dir,
    list_attempt_dirs,
    list_revision_dirs,
    list_proof_dirs,
)


# ---------------------------------------------------------------------------
# Launch / kill (pipeline-agnostic, reused from archived)
# ---------------------------------------------------------------------------

def _git_bash() -> str:
    """Locate Git Bash on Windows (not the WSL bash.exe in WindowsApps)."""
    candidates = [os.environ.get("QED_BASH", "")]
    git = shutil.which("git")
    if git:
        root = os.path.dirname(os.path.dirname(git))
        candidates.append(os.path.join(root, "bin", "bash.exe"))
    candidates += [r"C:\Program Files\Git\bin\bash.exe",
                   r"C:\Program Files (x86)\Git\bin\bash.exe"]
    for c in candidates:
        if c and os.path.isfile(c):
            return c
    return "bash"

def start_pipeline(
    problem_file: str,
    output_dir: str,
    config: dict,
    *, board_gate=None, parents=None,
) -> subprocess.Popen:
    """Start the pipeline as a background subprocess.

    Send this run's config on stdin. Capture output in pipeline_stdout.log.
    """
    problem_abs = os.path.abspath(problem_file)
    output_abs = os.path.abspath(output_dir)

    if parents is None:
        # Older launchers must honor the same delegation and delivery rules.
        import board_queue
        import subproject_manager
        parents = subproject_manager.parent_chain(output_abs)
        if board_queue.pending(output_abs):
            raise ValueError("Continue in the Harness to deliver queued messages before launch.")
    os.makedirs(output_abs, exist_ok=True)
    log_path = os.path.join(output_abs, "pipeline_stdout.log")
    env = os.environ.copy()
    env["QED_HARNESS"] = "1"
    if board_gate:
        env["QED_BOARD_GATE"] = board_gate
    if parents:
        env["QED_PARENT_CHAIN"] = json.dumps(parents)
    env.setdefault("QED_PYTHON", sys.executable)

    if os.name == "nt":
        # Windows: Python can't read bash's /dev/fd streams, and plain "bash"
        # may resolve to WSL. Write the run config to a file and use Git Bash.
        env["QED_PYTHON"] = env["QED_PYTHON"].replace("\\", "/")
        env.setdefault("PYTHONUTF8", "1")
        config_path = os.path.join(output_abs, "ui_run_config.yaml")
        with open(config_path, "w", encoding="utf-8") as f:
            yaml.safe_dump(config, f, sort_keys=False)
        fwd = lambda p: p.replace("\\", "/")
        cmd = [_git_bash(), fwd(RUN_SH), fwd(problem_abs), fwd(output_abs), fwd(config_path)]
        # Detach from the UI server's console and job object so restarting the
        # UI server never kills an active or quota-waiting proof pipeline.
        base_flags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS
        breakaway = getattr(subprocess, "CREATE_BREAKAWAY_FROM_JOB", 0x01000000)
        with open(log_path, "a", encoding="utf-8") as log:
            try:
                return subprocess.Popen(
                    cmd,
                    stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                    creationflags=base_flags | breakaway,
                    cwd=PROJECT_ROOT, env=env,
                )
            except OSError:
                return subprocess.Popen(
                    cmd,
                    stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                    creationflags=base_flags,
                    cwd=PROJECT_ROOT, env=env,
                )

    with tempfile.TemporaryFile(mode="w+", encoding="utf-8") as run_config, open(log_path, "a") as log:
        yaml.safe_dump(config, run_config, sort_keys=False)
        run_config.seek(0)
        return subprocess.Popen(
            ["bash", RUN_SH, problem_abs, output_abs, "-"],
            stdin=run_config, stdout=log, stderr=subprocess.STDOUT,
            start_new_session=True, cwd=PROJECT_ROOT, env=env,
        )


def kill_pipeline(proc: subprocess.Popen | None) -> None:
    """Kill the pipeline and its entire process tree."""
    if proc is None or proc.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                       capture_output=True)
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            pass
        return
    try:
        pgid = os.getpgid(proc.pid)
        os.killpg(pgid, signal.SIGTERM)
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            os.killpg(pgid, signal.SIGKILL)
            proc.wait(timeout=3)
    except (ProcessLookupError, OSError):
        pass


def is_alive(proc: subprocess.Popen | None) -> bool:
    if proc is None:
        return False
    return proc.poll() is None


# ---------------------------------------------------------------------------
# Resume options (decomposition mode)
# ---------------------------------------------------------------------------

def get_resume_options(output_dir: str) -> list[dict]:
    """Enumerate resume points based on existing on-disk progress.

    Each item:

        {
            "kind": "scratch"|"after_survey"|"redo_attempt"|"redo_revision"|"redo_proof",
            "attempt": int|None,
            "revision": int|None,
            "proof": int|None,
            "label": str,
        }
    """
    options: list[dict] = [
        {
            "kind": "scratch",
            "attempt": None, "revision": None, "proof": None,
            "label": "From scratch (keep theorem, brief, attachments and settings)",
        }
    ]

    if is_survey_complete(output_dir):
        options.append({
            "kind": "after_survey",
            "attempt": None, "revision": None, "proof": None,
            "label": "After survey (start decomposition from attempt 1)",
        })

    for n in list_attempt_dirs(output_dir):
        a_path = attempt_dir(output_dir, n)
        options.append({
            "kind": "redo_attempt",
            "attempt": n, "revision": None, "proof": None,
            "label": f"Redo attempt {n}  (deletes attempt_{n}/ and later)",
        })
        for m in list_revision_dirs(a_path):
            r_path = revision_dir(output_dir, n, m)
            options.append({
                "kind": "redo_revision",
                "attempt": n, "revision": m, "proof": None,
                "label": (
                    f"Attempt {n} / Redo revision {m}  "
                    f"(deletes revision_{m}/ and later in attempt {n})"
                ),
            })
            for k in list_proof_dirs(r_path):
                options.append({
                    "kind": "redo_proof",
                    "attempt": n, "revision": m, "proof": k,
                    "label": (
                        f"Attempt {n} / Rev {m} / Redo proof {k}  "
                        f"(deletes proof_{k}/ and later)"
                    ),
                })

    return options


# ---------------------------------------------------------------------------
# Resume cleanup
# ---------------------------------------------------------------------------

def _rm(path: str) -> None:
    if os.path.isdir(path) and not os.path.islink(path):
        shutil.rmtree(path, ignore_errors=True)
    elif os.path.exists(path):
        try:
            os.remove(path)
        except OSError:
            pass


def _wipe_stage2(output_dir: str) -> None:
    """Always clear Stage 1.5 writeup & Stage 2 summary artifacts so they regenerate cleanly."""
    for name in (
        "proof_effort_summary.md",
        "error_proof_effort_summary.md",
        "proof_verified_raw.md",
        "proof_polished.md",
        "proof.tex",
    ):
        _rm(os.path.join(output_dir, name))
    _rm(os.path.join(output_dir, "summary_log"))
    _rm(os.path.join(output_dir, "writeup_log"))
    # Top-level proof.md is only written on success; remove so the new run
    # doesn't believe the prior attempt's proof is still valid.
    _rm(os.path.join(output_dir, "proof.md"))
    _rm(os.path.join(output_dir, "subproject_result.json"))
    # Failure marker would block retry logic.
    _rm(os.path.join(decomp_root(output_dir), "failure_analysis.md"))


def clear_completion_markers(output_dir: str) -> None:
    """Clear Stage 1.5 / Stage 2 completion & failure markers while preserving all attempts."""
    _wipe_stage2(output_dir)


def prepare_resume(output_dir: str, option: dict) -> None:
    """Clean up for the chosen resume point, then keep the shared stores
    (agent board, lemma bank) consistent with what is left on disk."""
    from shared import provider_sessions
    provider_sessions.rewind(output_dir)
    _prepare_resume_files(output_dir, option)
    if option.get("kind", "scratch") == "scratch":
        return
    try:
        from shared import board
        from shared import lemma_bank
        dropped = lemma_bank.prune_missing(output_dir)
        board.post(output_dir, "orchestrator",
                   f"Manual resume: {option.get('label', option.get('kind'))}."
                   + (f" Dropped lemmas from deleted proofs: {', '.join(dropped)}." if dropped else ""),
                   type="event", parse_mentions=False)
    except Exception as exc:  # never block a resume on the shared stores
        print(f"[UI] could not update board/lemma bank on resume: {exc}")


def _prepare_resume_files(output_dir: str, option: dict) -> None:
    """Clean up *output_dir* so the next ``start_pipeline`` resumes from *option*.

    The decomposition prover's own ``detect_decomposition_resume`` reads the
    filesystem to figure out where to continue, so the UI just needs to delete
    anything past the chosen resume point.
    """
    _wipe_stage2(output_dir)

    kind = option.get("kind", "scratch")

    if kind == "scratch":
        # Keep human_help intact. It contains the brief, user uploads and guidance.
        for name in (
            "decomposition",
            "loose",
            "workspace",
            "subagents",
            "related_info",
            "literature_survey_log",
            ".qed-handoffs",
            "subprojects",
            "tmp",
            "board",
            "lemmas",
            "strategies",
            "writeup_log",
        ):
            _rm(os.path.join(output_dir, name))
        for name in (
            "TOKEN_USAGE.md",
            "token_usage.json",
            "pipeline_stdout.log",
            "AUTO_RUN_STATUS.md.history",
            "resumable_calls.json",
            "ledger.jsonl",
            "heartbeat.json",
            ".qed-watch.json",
            ".qed-upgrade.json",
            ".qed-crash.json",
            ".qed-parallel.json",
            "usage_limit.json",
            "ui_run_config.yaml",
        ):
            _rm(os.path.join(output_dir, name))
        return

    if kind == "after_survey":
        _rm(decomp_root(output_dir))
        return

    if kind == "redo_attempt":
        n = option["attempt"]
        for k in list_attempt_dirs(output_dir):
            if k >= n:
                _rm(attempt_dir(output_dir, k))
        if n == 1:
            _rm(os.path.join(decomp_root(output_dir), "plan_history.md"))
        return

    if kind == "redo_revision":
        n, m = option["attempt"], option["revision"]
        # Delete every later attempt entirely.
        for k in list_attempt_dirs(output_dir):
            if k > n:
                _rm(attempt_dir(output_dir, k))
        # Inside this attempt, delete revision m and later.
        a_path = attempt_dir(output_dir, n)
        for j in list_revision_dirs(a_path):
            if j >= m:
                _rm(os.path.join(a_path, f"revision_{j}"))
        return

    if kind == "redo_proof":
        n, m, k_target = option["attempt"], option["revision"], option["proof"]
        # Delete every later attempt entirely.
        for a in list_attempt_dirs(output_dir):
            if a > n:
                _rm(attempt_dir(output_dir, a))
        # Inside this attempt, delete every later revision.
        a_path = attempt_dir(output_dir, n)
        for j in list_revision_dirs(a_path):
            if j > m:
                _rm(os.path.join(a_path, f"revision_{j}"))
        # Inside this revision, delete this proof and later.
        r_path = revision_dir(output_dir, n, m)
        for p in list_proof_dirs(r_path):
            if p >= k_target:
                _rm(os.path.join(r_path, f"proof_{p}"))
        return
