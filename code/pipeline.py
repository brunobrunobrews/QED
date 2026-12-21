#!/usr/bin/env python3
"""
Proof Agent pipeline: takes a problem.tex (LaTeX) and produces a natural-language proof.

Three-stage pipeline:
  Stage 0 — Literature Survey agent: deep-dives into the problem context and related results
  Stage 1 — Decomposition prover (see decomposition_prover.py):
    Decomposer → Single Prover → Structural Verifier → Detailed Verifier → Regulator
    with a three-level retry hierarchy (REVISE_PROOF / REVISE_PLAN / REWRITE).
  Stage 2 — Summary agent: reads all generated files and writes proof_effort_summary.md

The Stage 0 literature survey can be resumed if interrupted (detected via files
in <output>/related_info/). The decomposition prover manages its own resume
detection inside <output>/decomposition/.
"""

import asyncio
import argparse
import json
import os
import re
import shutil
import sys
import threading
from datetime import datetime
from pathlib import Path

import yaml

from shared.locks import replace_file
from shared.safe_stop import SafeStop
from shared.model_runner import (make_claude_options, redact_config, UsageLimitError,
                          record_usage_limit, clear_usage_limit, heartbeat_loop, set_stage, set_run_dir,
                          write_heartbeat)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def load_prompt(prompts_dir: str, name: str, **kwargs) -> str:
    """Load a prompt template and fill placeholders (every prompt uses prompt_text's <<name>> fields)."""
    from shared import prompt_text
    return prompt_text.file(os.path.join(prompts_dir, name), **kwargs)


def check_prerequisites(config: dict):
    """Check only the CLIs used by the configured pipeline roles."""
    from shared import roles as role_rules
    from shared.model_runner import resolve_agent_provider_config

    prover_mode = str((config.get("prover") or {}).get("mode", "tight")).strip().lower()
    pipeline_cfg = config.get("pipeline") or {}
    needed: list[dict] = []
    if prover_mode == "loose":
        loose_cfg = config.get("loose") or {}
        needed.append(role_rules.agent(config, "key_prover"))
        needed.append(role_rules.apply_tier(config, loose_cfg.get("verifier") or {"tier": "architect"}))
        if loose_cfg.get("brainstorm"):
            needed.append(role_rules.agent(config, "strategist"))
    else:
        needed.append(role_rules.apply_tier(config, pipeline_cfg.get("literature_survey") or {}))
        needed.extend(role_rules.agent(config, name) for name in role_rules.AGENTS)
    needed.extend(role_rules.agent(config, name) for name in role_rules.active_specialists(config))
    if pipeline_cfg.get("proof_summary"):
        needed.append(role_rules.apply_tier(config, pipeline_cfg["proof_summary"]))
    wu_cfg = pipeline_cfg.get("proof_writeup") or {}
    if wu_cfg.get("enabled", True):
        wu_role = {k: v for k, v in wu_cfg.items() if k in ("provider", "model", "tier", "reasoning_effort", "thinking_level")} or {"tier": "architect"}
        needed.append(role_rules.apply_tier(config, wu_role))
    strat_seats = ((config.get("decomposition") or {}).get("strategist") or {}).get("models")
    if isinstance(strat_seats, list):
        for seat in strat_seats:
            if isinstance(seat, dict) and (seat.get("provider") or seat.get("model") or seat.get("tier")):
                needed.append(role_rules.apply_tier(config, seat))

    commands = set()
    for role in needed:
        if not isinstance(role, dict) or not role:
            continue
        provider, provider_cfg = resolve_agent_provider_config(config, role)
        commands.add(provider_cfg.get("cli_path", provider))
    missing = sorted(cmd for cmd in commands if shutil.which(cmd) is None)
    if missing:
        print(f"ERROR: Missing required tools: {', '.join(missing)}")
        print("Please install them before running the pipeline.")
        sys.exit(1)


def _file_nonempty(path: str) -> bool:
    """Return True if *path* exists and has non-whitespace content."""
    if not os.path.exists(path):
        return False
    with open(path, encoding="utf-8", errors="replace") as f:
        return bool(f.read().strip())


def _check_expected_files(
    expected: list[tuple[str, str]],
    logger,
    step_name: str,
) -> None:
    """Verify that all expected output files exist after an agent call.

    Args:
        expected: List of (filepath, description) tuples.
        logger: PipelineLogger instance for logging.
        step_name: Name of the pipeline step (for error messages).

    Raises:
        RuntimeError: If any expected file is missing.
    """
    missing = []
    for path, desc in expected:
        if not os.path.exists(path):
            missing.append((path, desc))
    if missing:
        lines = [f"  - {desc}: {path}" for path, desc in missing]
        msg = f"FATAL — {step_name}: expected output file(s) missing:\n" + "\n".join(lines)
        logger.log(msg)
        logger.append_history(f"{step_name}: FATAL — {len(missing)} expected file(s) missing")
        raise RuntimeError(msg)


def _ensure_utf8(*paths) -> None:
    """Re-save agent files written in the Windows code page; one "\u00e1" in it stopped a run."""
    for path in map(Path, paths):
        if path.is_file():
            data = path.read_bytes()
            try:
                data.decode("utf-8")
            except UnicodeDecodeError:
                path.write_bytes(data.decode("cp1252", errors="replace").encode("utf-8"))


def _fallback_save_response(
    response: str,
    primary_files: list[str],
    error_files: list[str],
    logger=None,
    step_name: str = "",
) -> None:
    """Save agent response to missing primary output files as fallback.

    If the agent wrote the file via tool use, this is a no-op.
    If the agent didn't, the text response is saved so work isn't lost.
    When fallback triggers, error log files record that the pipeline
    (not the agent) saved the output.
    """
    fallback_used = []
    for path in primary_files:
        if not os.path.exists(path) and response.strip():
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                f.write(response)
            fallback_used.append(path)
            if logger:
                logger.log(f"  Fallback: saved response to {path}")
    # Write or append fallback notice to error files
    if fallback_used:
        notice = (f"\n\n# Pipeline Fallback Notice\n\n"
                  f"**Step:** {step_name}\n\n"
                  f"The agent did not write the following expected output file(s) "
                  f"via tool use. The pipeline saved the agent's text response "
                  f"as a fallback:\n\n")
        for fb in fallback_used:
            notice += f"- `{fb}`\n"
        notice += f"\nThe content may not be properly formatted for this file.\n"
        for path in error_files:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "a", encoding="utf-8") as f:
                f.write(notice)
    else:
        for path in error_files:
            if not os.path.exists(path):
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "w", encoding="utf-8") as f:
                    f.write("")


_DIFFICULTY_RE = re.compile(
    r"^\s*(?:#{1,4}\s*)?\*{0,2}(?:classification|difficulty)\*{0,2}\s*:\*{0,2}\s*\*{0,2}(easy|medium|hard)\b",
    re.IGNORECASE,
)


def _parse_difficulty(output_dir: str) -> str:
    """Parse the difficulty classification from difficulty_evaluation.md.

    Matches both legacy '## Classification: Easy' and slimmed 'Difficulty: Easy'
    (with optional markdown bold) without false-matching prose like 'Not Easy'.
    Returns 'easy', 'medium', 'hard', or 'unknown'.
    """
    path = os.path.join(output_dir, "related_info", "difficulty_evaluation.md")
    if not os.path.exists(path):
        return "unknown"
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            m = _DIFFICULTY_RE.match(line)
            if m:
                return m.group(1).lower()
    return "unknown"


def _blocked_survey_files(output_dir):
    """Old fallback copied one failed reply into both required deliverables."""
    folder = Path(output_dir) / "related_info"
    difficulty, related = folder / "difficulty_evaluation.md", folder / "related_work.md"
    if not (difficulty.is_file() and related.is_file()):
        return ()
    text = difficulty.read_text(encoding="utf-8", errors="replace")
    if re.search(r"runtime provisioning (?:service is unavailable|failure)|"
                 r"shell failed before it could read|could not read `?problem\.tex", text, re.I):
        if text == related.read_text(encoding="utf-8", errors="replace"):
            return difficulty, related
    return ()


def literature_survey_complete(output_dir: str) -> bool:
    """Return True if the Stage 0 literature survey is already on disk.

    For Easy problems the survey agent writes ``proof.md`` directly and may
    skip ``related_work.md``; either file then completes the survey.
    """
    related_info_dir = os.path.join(output_dir, "related_info")
    difficulty_file = os.path.join(related_info_dir, "difficulty_evaluation.md")
    if not _file_nonempty(difficulty_file) or _blocked_survey_files(output_dir):
        return False
    if _parse_difficulty(output_dir) == "easy" and _file_nonempty(os.path.join(output_dir, "proof.md")):
        return True
    return _file_nonempty(os.path.join(related_info_dir, "related_work.md"))


# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------

class PipelineLogger:
    """Persistent logging to AUTO_RUN_STATUS.md, .history, and AUTO_RUN_LOG.txt."""

    def __init__(self, log_dir: str, phase: str):
        os.makedirs(log_dir, exist_ok=True)
        self.log_dir = log_dir
        self.phase = phase
        self.status_file = os.path.join(log_dir, "AUTO_RUN_STATUS.md")
        self.history_file = os.path.join(log_dir, "AUTO_RUN_STATUS.md.history")
        self.log_file = os.path.join(log_dir, "AUTO_RUN_LOG.txt")
        self.start_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.pid = os.getpid()

        # Append to history (not truncate) so resumed runs preserve prior history
        self.append_history(f"{phase} started")

    def update_status(self, iteration: int, max_iter: int, step: str, state: str, details: str):
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        history = ""
        if os.path.exists(self.history_file):
            with open(self.history_file, encoding="utf-8") as f:
                history = f.read()
        with open(self.status_file, "w", encoding="utf-8") as f:
            f.write(f"# {self.phase} - Auto Status\n\n")
            f.write("| Field | Value |\n|-------|-------|\n")
            f.write(f"| **Status** | {state} |\n")
            f.write(f"| **Current Iteration** | {iteration} / {max_iter} |\n")
            f.write(f"| **Current Step** | {step} |\n")
            f.write(f"| **Started At** | {self.start_time} |\n")
            f.write(f"| **Last Updated** | {now} |\n")
            f.write(f"| **PID** | {self.pid} |\n\n")
            f.write(f"## Current Activity\n{details}\n\n")
            f.write(f"## Progress History\n{history}\n")

    def append_history(self, msg: str):
        now = datetime.now().strftime("%H:%M:%S")
        with open(self.history_file, "a", encoding="utf-8") as f:
            f.write(f"- [{now}] {msg}\n")

    def log(self, msg: str):
        print(msg)
        with open(self.log_file, "a", encoding="utf-8") as f:
            f.write(msg + "\n")

    def finalize(self, iteration: int, max_iter: int, exit_state: str, details: str):
        self.update_status(iteration, max_iter, exit_state, exit_state, details)
        self.append_history(f"Process ended: {exit_state}")


# ---------------------------------------------------------------------------
# Token usage tracking
# ---------------------------------------------------------------------------

class TokenTracker:
    """Accumulates token usage across all agent calls and persists to disk
    after every update so the user can check TOKEN_USAGE.md at any time.

    Besides input/output tokens it records cache reads/creation, thinking
    tokens, tool turns and the CLI's estimated cost when the provider reports
    them (Claude does). Cache reads dominate long agentic calls, so they are
    essential for judging real usage.
    """

    EXTRA_KEYS = ("cache_read_tokens", "cache_creation_tokens", "thinking_tokens",
                  "web_searches", "num_turns", "cost_usd")

    def __init__(self, output_dir: str, model: str):
        self.output_dir = output_dir
        self.model = model  # default model label (backward compat)
        self.calls: list[dict] = []
        self.total_input = 0
        self.total_output = 0
        self.total_elapsed = 0.0
        self.totals = {k: 0 for k in self.EXTRA_KEYS}
        self.totals["cost_usd"] = 0.0
        self.per_provider: dict[str, dict] = {}  # provider -> {input, output, calls, model}
        self.per_agent: dict[str, dict] = {}     # agent role -> aggregated usage
        self.md_path = os.path.join(output_dir, "TOKEN_USAGE.md")
        self.json_path = os.path.join(output_dir, "token_usage.json")
        self.start_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self._lock = threading.Lock()
        self._load_previous()

    @property
    def total_cost_usd(self) -> float:
        return float(self.totals.get("cost_usd", 0.0))

    def _load_previous(self):
        """On resume, keep the usage already recorded instead of overwriting it."""
        try:
            with open(self.json_path, encoding="utf-8") as f:
                previous = json.load(f)
        except (OSError, ValueError):
            return
        self.start_time = previous.get("started", self.start_time)
        from kernel import codex_usage
        calls = previous.get("calls", [])
        if previous.get("usage_format") != "incremental-v1":
            calls = codex_usage.restore(self.output_dir, calls)
        for c in calls:
            if not isinstance(c, dict):
                continue
            self._aggregate(c.get("name", "agent"), c.get("input_tokens", 0),
                            c.get("output_tokens", 0), c.get("elapsed_s", 0.0),
                            c.get("provider", "claude"), c.get("model", ""), c)

    @staticmethod
    def agent_role(call_name: str) -> str:
        """Group calls like 'single_prover_a1_r2_p3' under 'single_prover'."""
        if match := re.fullmatch(r"(?:turn|investigation|hybrid)_(.+)_\d+", call_name or ""):
            return match[1]
        name = re.sub(r"_a\d+.*$", "", call_name or "agent")
        m = re.match(r"^(decomposer|regulator|verdict)_", name)
        return m.group(1) if m else name

    def record(self, call_name: str, input_tokens: int, output_tokens: int,
               elapsed: float, provider: str = "claude", model: str = "",
               extra: dict | None = None):
        with self._lock:
            if provider == "codex" and extra and extra.get("codex_meter"):
                from kernel import codex_usage
                delta = codex_usage.incremental(self.calls, extra["codex_meter"])
                input_tokens, output_tokens = delta["input_tokens"], delta["output_tokens"]
                extra = {**extra, **delta}
            self._aggregate(call_name, input_tokens, output_tokens, elapsed,
                            provider, model, extra or {})
            self._save()

    def _aggregate(self, call_name, input_tokens, output_tokens, elapsed,
                   provider, model, extra):
        self.total_input += input_tokens
        self.total_output += output_tokens
        self.total_elapsed += elapsed
        for k in self.EXTRA_KEYS:
            self.totals[k] += extra.get(k, 0)

        if provider not in self.per_provider:
            self.per_provider[provider] = {
                "input": 0, "output": 0, "calls": 0,
                "model": model or self.model,
            }
        self.per_provider[provider]["input"] += input_tokens
        self.per_provider[provider]["output"] += output_tokens
        self.per_provider[provider]["calls"] += 1

        role = self.agent_role(call_name)
        agg = self.per_agent.setdefault(role, {"calls": 0, "input": 0, "output": 0,
                                               "elapsed_s": 0.0,
                                               **{k: 0 for k in self.EXTRA_KEYS}})
        agg["calls"] += 1
        agg["input"] += input_tokens
        agg["output"] += output_tokens
        agg["elapsed_s"] += elapsed
        for k in self.EXTRA_KEYS:
            agg[k] += extra.get(k, 0)

        self.calls.append({
            "call": len(self.calls) + 1,
            "name": call_name,
            "role": role,
            "provider": provider,
            "model": model or self.model,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            **{k: extra.get(k, 0) for k in self.EXTRA_KEYS},
            "elapsed_s": round(elapsed, 1),
            "cumul_input": self.total_input,
            "cumul_output": self.total_output,
            "timestamp": extra.get("timestamp") or datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            **({"codex_meter": extra["codex_meter"]} if extra.get("codex_meter") else {}),
        })

    def _save(self):
        """Write both TOKEN_USAGE.md and token_usage.json."""
        t = self.totals
        lines = [
            "# Token Usage\n",
            f"**Primary Model:** `{self.model}`  ",
            f"**Started:** {self.start_time}  ",
            f"**Last updated:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}  \n",
            "## Summary\n",
            "| Metric | Value |",
            "|--------|-------|",
            f"| Input tokens (uncached) | {self.total_input:,} |",
            f"| Output tokens | {self.total_output:,} |",
            f"| Thinking tokens (part of output) | {t['thinking_tokens']:,} |",
            f"| Cache read tokens | {t['cache_read_tokens']:,} |",
            f"| Cache creation tokens | {t['cache_creation_tokens']:,} |",
            f"| Tool turns | {t['num_turns']:,} |",
            f"| Web searches | {t['web_searches']:,} |",
            f"| Estimated cost (API list price) | ${t['cost_usd']:.2f} |",
            f"| Total elapsed | {self.total_elapsed:.0f}s |",
            f"| Agent calls | {len(self.calls)} |\n",
            "## Per-Agent Summary\n",
            "| Agent | Calls | Input | Output | Cache read | Cache write | Turns | Est. cost | Time |",
            "|-------|------:|------:|-------:|-----------:|------------:|------:|----------:|-----:|",
        ]
        for role, a in sorted(self.per_agent.items(), key=lambda kv: -kv[1]["cost_usd"]):
            lines.append(
                f"| {role} | {a['calls']} | {a['input']:,} | {a['output']:,} "
                f"| {a['cache_read_tokens']:,} | {a['cache_creation_tokens']:,} "
                f"| {a['num_turns']} | ${a['cost_usd']:.2f} | {a['elapsed_s']:.0f}s |"
            )
        lines.append("")

        if len(self.per_provider) > 1:
            lines.append("## Per-Provider Summary\n")
            lines.append("| Provider | Model | Input | Output | Total | Calls |")
            lines.append("|----------|-------|------:|-------:|------:|------:|")
            for prov, stats in sorted(self.per_provider.items()):
                total = stats['input'] + stats['output']
                lines.append(
                    f"| {prov} | {stats['model']} "
                    f"| {stats['input']:,} | {stats['output']:,} "
                    f"| {total:,} | {stats['calls']} |"
                )
            lines.append("")

        lines.append("## Per-Call Breakdown\n")
        lines.append("| # | Agent | Provider | Input | Output | Cache read | Turns | Est. cost | Time |")
        lines.append("|---|-------|----------|------:|-------:|-----------:|------:|----------:|-----:|")
        for c in self.calls:
            lines.append(
                f"| {c['call']} | {c['name']} | {c.get('provider', 'claude')} "
                f"| {c['input_tokens']:,} | {c['output_tokens']:,} "
                f"| {c.get('cache_read_tokens', 0):,} | {c.get('num_turns', 0)} "
                f"| ${c.get('cost_usd', 0):.2f} | {c['elapsed_s']}s |"
            )
        lines.append("")

        md_tmp = self.md_path + f".tmp.{os.getpid()}"
        with open(md_tmp, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))
        replace_file(md_tmp, self.md_path)

        js_tmp = self.json_path + f".tmp.{os.getpid()}"
        with open(js_tmp, "w", encoding="utf-8") as f:
            json.dump(self.snapshot(), f, indent=2)
        replace_file(js_tmp, self.json_path)

    def snapshot(self):
        return {
            "usage_format": "incremental-v1",
            "model": self.model,
            "started": self.start_time,
            "last_updated": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "total_input_tokens": self.total_input,
            "total_output_tokens": self.total_output,
            "total_tokens": self.total_input + self.total_output,
            **{f"total_{k}": v for k, v in self.totals.items()},
            "total_elapsed_s": round(self.total_elapsed, 1),
            "per_provider": self.per_provider,
            "per_agent": self.per_agent,
            "calls": self.calls,
        }



# ---------------------------------------------------------------------------
# Agent runners
# ---------------------------------------------------------------------------

async def run_auxiliary_agent(
    agent_role_cfg: dict,
    prompt: str,
    working_dir: str,
    config: dict,
    claude_opts: dict,
    logger: PipelineLogger | None = None,
    tracker: TokenTracker | None = None,
    call_name: str = "",
    instructions: str | None = None,
) -> str:
    """Run an auxiliary agent (literature survey, summary).

    ``agent_role_cfg`` is the per-agent config dict (e.g.
    ``config['pipeline']['literature_survey']``) of the form
    ``{provider: 'codex', model?: '...', reasoning_effort?: '...', ...}``.
    The chosen provider's global section is overlaid with these overrides
    before the call.
    """
    from shared import agent_runner

    if logger:
        logger.log(f"[Auxiliary] Running {call_name} with role config={redact_config(agent_role_cfg)}")

    return await agent_runner.call(
        agent_role_cfg=agent_role_cfg,
        prompt=prompt,
        working_dir=working_dir,
        config=config,
        claude_opts=claude_opts,
        logger=logger,
        tracker=tracker,
        call_name=call_name,
        instructions=instructions,
    )


# ---------------------------------------------------------------------------
# Literature survey
# ---------------------------------------------------------------------------

def save_literature_notes(output_dir):
    from shared import knowledge
    folder=Path(output_dir,"related_info")
    for name in ("related_work_digest.md","related_work.md"):
        path=folder/name
        if not path.is_symlink() and _file_nonempty(str(path)):
            source="related_info/"+name
            if name=="related_work_digest.md":
                source+=" (full report in related_info/related_work.md)"
            knowledge.record_literature(output_dir,path.read_text(encoding="utf-8"),source=source)
            break


async def run_literature_survey(
    output_dir: str,
    problem_file: str,
    claude_opts: dict,
    prompts_dir: str,
    config: dict,
    math_skill: str = "",
    tracker: TokenTracker | None = None,
) -> str:
    """Run the literature survey agent before proof search.
    Returns the path to the related_info directory.
    """
    related_info_dir = os.path.join(output_dir, "related_info")
    os.makedirs(related_info_dir, exist_ok=True)
    log_dir = os.path.join(output_dir, "literature_survey_log")
    blocked = _blocked_survey_files(output_dir)
    if blocked:
        archive = Path(log_dir) / datetime.now().strftime("blocked-%Y%m%d-%H%M%S-%f")
        archive.mkdir(parents=True)
        for path in blocked:
            path.rename(archive / path.name)
        print(f"Archived incomplete survey at {archive}. Retrying with workspace access.")

    logger = PipelineLogger(log_dir, "Literature Survey")
    logger.update_status(1, 1, "Literature Survey", "RUNNING", "Running literature survey agent...")

    from shared.roles import apply_tier
    agent_role_cfg = apply_tier(config, config.get("pipeline", {}).get("literature_survey", {}))

    proof_file = os.path.join(output_dir, "proof.md")
    survey_prompt = load_prompt(
        prompts_dir, "roles/literature_survey.md",
        problem_file=problem_file,
        related_info_dir=related_info_dir,
        output_dir=output_dir,
        proof_file=proof_file,
        error_file=os.path.join(related_info_dir, "error_literature_survey.md"),
    )

    response = await run_auxiliary_agent(
        agent_role_cfg=agent_role_cfg,
        prompt=survey_prompt,
        working_dir=output_dir,
        config=config,
        claude_opts=claude_opts,
        logger=logger,
        tracker=tracker,
        call_name="Literature Survey",
        instructions=math_skill or None,
    )

    from shared import knowledge
    # Structured entries remain provisional even when the source was opened.
    response = knowledge.collect(output_dir,"literature_survey",response or "",address="literature_survey")

    # Required output depends on the difficulty the agent chose. Easy → the
    # agent must produce proof.md directly and may skip related_work.md;
    # Medium/Hard → the agent must produce related_work.md. A complete proof in
    # proof.md is reviewed either way.
    _ensure_utf8(proof_file, *Path(related_info_dir).glob("*.md"))
    difficulty = _parse_difficulty(output_dir)
    # Without a proof file the reply is saved as related work: a chat reply is not a proof.
    if difficulty == "easy" and _file_nonempty(proof_file):
        primary_files = [
            os.path.join(related_info_dir, "difficulty_evaluation.md"),
            proof_file,
        ]
        expected_files = [
            (os.path.join(related_info_dir, "difficulty_evaluation.md"), "difficulty evaluation"),
            (proof_file, "proof (Easy short-circuit)"),
            (os.path.join(related_info_dir, "error_literature_survey.md"), "error log"),
        ]
    else:
        primary_files = [
            os.path.join(related_info_dir, "difficulty_evaluation.md"),
            os.path.join(related_info_dir, "related_work.md"),
        ]
        expected_files = [
            (os.path.join(related_info_dir, "difficulty_evaluation.md"), "difficulty evaluation"),
            (os.path.join(related_info_dir, "related_work.md"), "related work"),
            (os.path.join(related_info_dir, "error_literature_survey.md"), "error log"),
        ]

    _fallback_save_response(
        response, primary_files,
        [os.path.join(related_info_dir, "error_literature_survey.md")],
        logger, step_name="Literature Survey",
    )
    _check_expected_files(expected_files, logger, "Literature Survey")

    if literature_survey_complete(output_dir):
        save_literature_notes(output_dir)
    logger.finalize(1, 1, "FINISHED", "Literature survey complete.")
    return related_info_dir




# ---------------------------------------------------------------------------
# Main pipeline
# ---------------------------------------------------------------------------

def _count_decomposition_attempts(output_dir: str) -> tuple[int, int]:
    """Count attempts and total proofs produced under ``decomposition/``.

    Returns ``(num_attempts, num_proofs)``.
    """
    decomp_dir = os.path.join(output_dir, "decomposition")
    attempts = 0
    proofs = 0
    if not os.path.isdir(decomp_dir):
        return 0, 0
    for a_name in os.listdir(decomp_dir):
        a_path = os.path.join(decomp_dir, a_name)
        if not (a_name.startswith("attempt_") and os.path.isdir(a_path)):
            continue
        attempts += 1
        for r_name in os.listdir(a_path):
            r_path = os.path.join(a_path, r_name)
            if not (r_name.startswith("revision_") and os.path.isdir(r_path)):
                continue
            for p_name in os.listdir(r_path):
                if p_name.startswith("proof_") and os.path.isdir(os.path.join(r_path, p_name)):
                    proofs += 1
    return attempts, proofs


async def main():
    parser = argparse.ArgumentParser(description="Proof Agent: natural-language proof search pipeline")
    parser.add_argument("--input", required=True, help="Path to problem.tex file")
    parser.add_argument("--output", required=True, help="Output directory for proof and logs")
    parser.add_argument("--config", required=True, help="Path to config.yaml")
    args = parser.parse_args()

    with open(args.config, encoding="utf-8") as f:
        config = yaml.safe_load(f)

    check_prerequisites(config)

    claude_cfg = config.get("claude", {})
    prover_mode = str((config.get("prover") or {}).get("mode", "tight")).strip().lower()
    if prover_mode in ("decomposition", "hybrid"):  # Hybrid runs on the Tight prover configuration.
        prover_mode = "tight"

    if prover_mode not in ("tight", "loose"):
        print(f"ERROR: prover.mode must be 'hybrid', 'tight' (or 'decomposition') or 'loose' (got: {prover_mode!r}).")
        sys.exit(1)

    problem_file = os.path.abspath(args.input)
    output_dir = os.path.abspath(args.output)

    if not os.path.exists(problem_file):
        print(f"ERROR: Input file not found: {problem_file}")
        sys.exit(1)

    # Resolve paths relative to project root (one level up from code/)
    script_dir = os.path.dirname(os.path.abspath(__file__))
    project_base = os.path.dirname(script_dir)
    prompts_dir = os.path.join(project_base, "prompts")

    os.makedirs(output_dir, exist_ok=True)
    clear_usage_limit(output_dir)   # a new start: the smoke test already got through
    from shared import settings
    set_run_dir(output_dir, loose=prover_mode == "loose",
                methodologist_auto=settings.research(config)["methodologist_auto"])
    from modes.tight.strategies import promote_checkpoint
    asyncio.create_task(heartbeat_loop(output_dir, maintenance=promote_checkpoint))

    problem_copy = os.path.join(output_dir, "problem.tex")
    if not os.path.exists(problem_copy):
        shutil.copy2(problem_file, problem_copy)

    # Snapshot the config actually used by this run so the UI (and the user)
    # can verify what was active. Overwrite on every invocation so resumes
    # reflect the latest config.
    snapshot_path = os.path.join(output_dir, "config_used.yaml")
    if os.path.exists(snapshot_path) and os.path.samefile(snapshot_path, args.config):
        raise ValueError("Choose an input configuration outside the run's config_used.yaml file.")
    with open(snapshot_path, "w", encoding="utf-8") as f:
        yaml.safe_dump(redact_config(config), f, sort_keys=False)

    claude_opts = make_claude_options(claude_cfg, output_dir)
    tracker = TokenTracker(output_dir, claude_opts["model"])

    skip_survey = literature_survey_complete(output_dir)

    decomp_cfg = config.get("decomposition", {})

    print("=" * 60)
    print("  Proof Agent Pipeline")
    print("=" * 60)
    print(f"  Problem:    {problem_file}")
    print(f"  Output:     {output_dir}")
    print(f"  Mode:       {prover_mode}")
    limits = settings.limits(None, config)
    if settings.research(config)["quota_only"]:
        print("  Spending governed by Orchestrator reviews and enabled quota brakes.")
    else:
        for key, label in (("max_proof_attempts", "Max proof attempts"), ("max_revisions", "Max revisions"),
                           ("max_decompositions", "Max decompositions")):
            print(f"  {label + ':':<23}{limits[key]}")
    print(f"  Token log:  {tracker.md_path}")
    if skip_survey:
        print()
        print("  RESUMING previous run:")
        print("    - Literature survey: SKIP (already complete)")
    print()

    def _print_file(title: str, path: str):
        print("=" * 60)
        print(f"  {title}")
        print(f"  ({path})")
        print("=" * 60)
        if os.path.exists(path):
            with open(path, encoding="utf-8") as fh:
                content = fh.read()
            print(content if content.strip() else "(empty)")
        else:
            print("(file not found)")
        print()

    _print_file("CONFIGURATION", snapshot_path)
    _print_file("PROBLEM STATEMENT", problem_copy)
    _print_file(
        "HUMAN GUIDANCE (prove)",
        os.path.join(output_dir, "human_help", "additional_prove_human_help_global.md"),
    )
    _print_file(
        "VERIFY RULE",
        os.path.join(output_dir, "human_help", "additional_verify_rule_global.md"),
    )

    from shared import research_projects
    await research_projects.teach_transition(output_dir,config,tracker)
    from hybrid import loop as hybrid_engine
    mode = settings.research_mode(config)

    async def lead():
        if mode == "hybrid":
            from modes.tight import prover as decomposition_prover
            set_stage("proof search")
            try:
                return await decomposition_prover.run_decomposition_prover(
                    problem_file, os.path.join(output_dir, "related_info", "related_work.md"),
                    output_dir, config, prompts_dir, claude_opts, tracker=tracker)
            finally:
                set_stage("hybrid chair")
        elif prover_mode == "loose":
            print("=" * 60)
            print("STAGE 1: Proof Search  [LOOSE MODE — Unhobbled]")
            print("  (Persistent tool-empowered frontier session + independent verification gate)")
            print("=" * 60)
            from modes.loose.prover import run_loose_prover
            set_stage("loose proving")
            verified = await run_loose_prover(
                problem_file=problem_file,
                output_dir=output_dir,
                config=config,
                prompts_dir=prompts_dir,
                claude_opts=claude_opts,
                tracker=tracker,
            )
        else:
            # -------------------------------------------------------
            # Stage 0: Literature Survey (Tight Mode)
            # -------------------------------------------------------
            related_info_dir = os.path.join(output_dir, "related_info")
            if skip_survey:
                print("=" * 60)
                print("STAGE 0: Literature Survey  [SKIPPED — already complete]")
                print("=" * 60)
                print(f"  Using existing survey at: {related_info_dir}")
            else:
                print("=" * 60)
                print("STAGE 0: Literature Survey")
                print("=" * 60)
                set_stage("literature survey")
                related_info_dir = await run_literature_survey(
                    output_dir, problem_file, claude_opts, prompts_dir,
                    config=config, math_skill="", tracker=tracker,
                )
                print(f"  Survey saved to: {related_info_dir}")

            difficulty = _parse_difficulty(output_dir)
            if difficulty != "unknown":
                print(f"  Difficulty: {difficulty.upper()}")
            print()

            # -------------------------------------------------------
            # A complete proof from the survey goes straight to independent verification
            # -------------------------------------------------------
            proof_file = os.path.join(output_dir, "proof.md")
            easy_verified = False
            if _file_nonempty(proof_file) and not os.path.isdir(os.path.join(output_dir, "decomposition")):
                from shared import proof_writeup
                print("=" * 60)
                print("EASY PATH: Survey agent produced proof directly — verifying independently")
                print("=" * 60)
                set_stage("verifying easy proof")
                from shared import roles
                ver_role = roles.agent(config, "detailed_verifier")
                easy_report = os.path.join(related_info_dir, "easy_verification.md")
                easy_ok, _ = await proof_writeup.run_independent_verifier(
                    output_dir=output_dir,
                    problem_file=problem_file,
                    proof_file=proof_file,
                    report_file=easy_report,
                    prompts_dir=prompts_dir,
                    config=config,
                    claude_opts=claude_opts,
                    role_cfg=ver_role,
                    tracker=tracker,
                    call_name="easy_path_verify",
                )
                if easy_ok:
                    easy_verified = True
                    verified = open(proof_file, encoding="utf-8").read()
                    print("  Easy proof PASSED independent verification.")
                else:
                    print(f"  Easy proof FAILED independent verification ({easy_report}) — escalating to Stage 1.")
                    rw = os.path.join(related_info_dir, "related_work.md")
                    if not _file_nonempty(rw):
                        with open(rw, "w", encoding="utf-8") as f:
                            f.write(f"# Escalated from Easy Path\n\nInitial survey proof failed verification. See `{easy_report}`.\n")

            if not easy_verified:
                # -------------------------------------------------------
                # Stage 1: Decomposition prover (Tight Mode)
                # -------------------------------------------------------
                print("=" * 60)
                print("STAGE 1: Proof Search  [TIGHT MODE]")
                print("  (Structured decomposition-based proving with step-by-step verification)")
                print("=" * 60)

                from modes.tight.prover import run_decomposition_prover
                set_stage("proof search")

                related_work_file = os.path.join(related_info_dir, "related_work.md")
                verified = await run_decomposition_prover(
                    problem_file=problem_file,
                    related_work_file=related_work_file,
                    output_dir=output_dir,
                    config=config,
                    prompts_dir=prompts_dir,
                    claude_opts=claude_opts,
                    logger=PipelineLogger(output_dir, "DecompositionProver"),
                    tracker=tracker,
                )

        return verified

    async def opening_survey():
        # Reuse Stage 0's durable outputs. A survey draft is never an acceptance.
        set_stage("literature survey")
        try:
            if not literature_survey_complete(output_dir):
                await run_literature_survey(output_dir,problem_file,claude_opts,prompts_dir,
                                             config=config,tracker=tracker)
            if not literature_survey_complete(output_dir):
                raise RuntimeError("Literature Survey did not produce a usable report. Check related_info before Continue.")
            folder=Path(output_dir,"related_info")
            save_literature_notes(output_dir)
            result=dict(difficulty=_parse_difficulty(output_dir))
            for name in ("related_work_digest.md","related_work.md"):
                path=folder/name
                if _file_nonempty(str(path)):
                    result["literature"]=path.read_text(encoding="utf-8").strip()
                    break
            if _file_nonempty(os.path.join(output_dir,"proof.md")):
                result["draft"]="proof.md is an unverified survey draft."
            return result
        finally:
            set_stage("hybrid chair")

    if mode == "hybrid":
        set_stage("hybrid chair")
    verified = await hybrid_engine.run(output_dir, config, tracker, prompts_dir, claude_opts,
                                       opening_survey, lead)

    # The prover returns the proof only when it was verified. proof.md alone is not
    # enough: it is written for every proof attempt, verified or not.
    ok = bool((verified or "").strip())

    from shared import hitl
    from modes.tight import strategies
    gate = hitl.active_gate(output_dir)
    if gate:
        print(f"  PAUSED (HITL gate): {gate.get('summary', gate.get('kind'))}")
        print("  Approve from the UI (or switch to Auto mode) and continue.")
        return
    pause = strategies.paused(output_dir)
    if pause:   # proof.md may exist from failed attempts; the pause decides
        print(f"  PAUSED: strategy budget exhausted. Report: {pause['report']}")
        print("  Continue from the UI (Strategies tab) or write strategies/continue.json, then resume.")
        return

    if ok:
        origin = Path(output_dir, "subproject_origin.json")
        if origin.is_file():
            from shared import subprojects
            link = subprojects.origin(output_dir)
            if link:
                subprojects.write(Path(output_dir, "subproject_result.json"), {
                    "request": link["request"], "theorem": subprojects.read(problem_file), "proof": verified,
                })
        print(f"  Prover ({prover_mode} mode) completed successfully")
        # -------------------------------------------------------
        # Stage 1.5: Final Proof Writeup & Simplification
        # -------------------------------------------------------
        from shared import proof_writeup
        await proof_writeup.run_proof_writeup(
            output_dir=output_dir,
            problem_file=problem_file,
            verified_proof_text=verified,
            prompts_dir=prompts_dir,
            config=config,
            claude_opts=claude_opts,
            tracker=tracker,
        )
    else:
        print(f"  Prover ({prover_mode} mode) failed to produce a proof")

    # -------------------------------------------------------
    # Stage 2: Proof Effort Summary
    # -------------------------------------------------------
    summary_file = os.path.join(output_dir, "proof_effort_summary.md")

    if _file_nonempty(summary_file):
        print()
        print("=" * 60)
        print("STAGE 2: Proof Effort Summary  [SKIPPED — already exists]")
        print("=" * 60)
        print(f"  Using existing summary at: {summary_file}")
    else:
        attempts, proofs = _count_decomposition_attempts(output_dir)
        outcome = (
            "PASS — Proof verified successfully" if ok
            else "FAIL — Retry limits exhausted without a verified proof"
        )

        print()
        print("=" * 60)
        print("STAGE 2: Proof Effort Summary")
        print("=" * 60)
        set_stage("summary")

        summary_log_dir = os.path.join(output_dir, "summary_log")
        summary_logger = PipelineLogger(summary_log_dir, "Proof Effort Summary")

        from shared.roles import apply_tier
        summary_role_cfg = apply_tier(config, config.get("pipeline", {}).get("proof_summary", {}))
        summary_logger.update_status(1, 1, "Summary", "RUNNING",
                                     f"Writing proof effort summary ({summary_role_cfg.get('provider', '?')})...")

        max_attempts = strategies.plan_budget(output_dir, config)["limit"] or "quota-based"
        summary_prompt = load_prompt(
            prompts_dir, "roles/proof_summary.md",
            output_dir=output_dir,
            outcome=outcome,
            total_attempts=attempts,
            total_proofs=proofs,
            max_attempts=max_attempts,
            summary_file=summary_file,
            error_file=os.path.join(output_dir, "error_proof_effort_summary.md"),
        )
        response = await run_auxiliary_agent(
            agent_role_cfg=summary_role_cfg,
            prompt=summary_prompt,
            working_dir=output_dir,
            config=config,
            claude_opts=claude_opts,
            logger=summary_logger,
            tracker=tracker,
            call_name="Proof Effort Summary",
        )
        _fallback_save_response(response, [summary_file],
            [os.path.join(output_dir, "error_proof_effort_summary.md")],
            summary_logger, step_name="Proof Effort Summary")
        _check_expected_files([
            (summary_file, "proof effort summary"),
            (os.path.join(output_dir, "error_proof_effort_summary.md"), "error log"),
        ], summary_logger, "Proof Effort Summary")
        summary_logger.finalize(1, 1, "FINISHED", "Summary complete.")
        print(f"  Summary saved to: {summary_file}")

    print()
    print("=" * 60)
    if ok:
        print("  PIPELINE COMPLETE")
    else:
        print("  PIPELINE STOPPED — Retry limits exhausted")
    print("=" * 60)
    print(f"  Proof at:    {os.path.join(output_dir, 'proof.md')}")
    print(f"  Summary at:  {summary_file}")
    print(f"  Token usage: {tracker.md_path}")
    print(f"  Output:      {output_dir}")


def stop_for_usage_limit(output_dir: str, exc: Exception) -> None:
    """The account ran out of usage mid-run. Finished work is on disk and every stage
    resumes from it, so stop cleanly: no summary, no outcome, a note for the UI."""
    provider = getattr(exc, "provider", "?")
    message = str(exc.args[0] if getattr(exc, "args", None) else exc)
    record_usage_limit(output_dir, provider, message)
    try:
        from modes.tight.prover import DecompositionLogger
        if os.path.isdir(os.path.join(output_dir, "decomposition")):
            DecompositionLogger(output_dir).update_status(
                state="USAGE_LIMIT", recent_activity=f"Usage limit reached ({provider}); Continue after it resets")
        from shared import board
        board.post(output_dir, "orchestrator",
                   f"Usage limit reached ({provider}): {message}. The run stopped; finished work is kept "
                   "and Continue resumes from it once the limit resets.", type="info", parse_mentions=False)
    except Exception as e:   # the note above is what matters
        print(f"  (could not update status/board: {e})")
    print()
    print("=" * 60)
    print(f"  STOPPED — usage limit reached ({provider})")
    print(f"  {message}")
    print("  Finished work is kept. Continue (UI) or rerun this command after the limit resets.")
    print("=" * 60)


if __name__ == "__main__":
    try:
        asyncio.run(main())
        write_heartbeat(ended="finished")
    except SafeStop:
        write_heartbeat(ended="stopped")
        print("Safe stop complete. Continue to resume from saved work.")
    except UsageLimitError as exc:
        write_heartbeat(ended="usage limit")
        out = argparse.ArgumentParser(add_help=False)
        out.add_argument("--output", default="")
        stop_for_usage_limit(os.path.abspath(out.parse_known_args()[0].output or "."), exc)
        sys.exit(3)
    except BaseException as exc:
        if isinstance(exc, KeyboardInterrupt):
            ended_msg = "stopped"
        else:
            first_line = str(exc).strip().splitlines()[0][:200] if str(exc).strip() else ""
            ended_msg = f"crashed: {type(exc).__name__}" + (f": {first_line}" if first_line else "")
            from shared import safe_stop
            safe_stop.crash_stop(exc)
        write_heartbeat(ended=ended_msg)
        raise
