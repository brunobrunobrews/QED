# Fork notes

This fork of [proofQED/QED](https://github.com/proofQED/QED) adapts the
pipeline to run on Claude (subscription) on native Windows and cuts token
usage through architecture. Upstream remains the reference for the method;
see its README and paper.

## Changes

**Windows.** The UI writes each run's config to `ui_run_config.yaml`,
launches `run.sh` with Git Bash (not the WSL `bash.exe`) and stops runs with
`taskkill`. Launchers: `start_ui.ps1` (UI) and `run_qed.ps1` (terminal).

**Context isolation** (`claude.isolate`, `claude.tools`). Every Claude CLI call
skips the user's MCP servers, plugins, skills and settings and exposes only
the tools an agent needs. The fixed context that each agent turn re-reads
drops from about 48k to about 10k tokens.

**Usage measurement.** `TOKEN_USAGE.md` records cache reads and writes,
thinking tokens, tool turns, web searches and estimated cost, with a
per-agent summary, and continues across resumes.

**Deterministic verdict** (`decomposition.verdict_mode`). The DONE/CONTINUE
decision is read from the reports' `Overall Verdict` line and phase table in
Python. The verdict agent is only a fallback for unparseable reports.

**Verification cascade** (`decomposition.verification_cascade`). Screening
passes at lower effort run first: structural, then detailed. A screen can
only reject, and only for a definite, located defect; doubts are passed on.
A proof that survives both screens is verified again, independently, at the
verifiers' full effort, and only that confirmation can accept it. Screening
reports are kept as `screen_*.md`; a rejecting one is also copied to the
canonical report name, so the regulator, prover, resume logic and UI work
unchanged.

**Per-role effort.** Decomposer, prover and the confirmation verifiers at
`max`; regulator and literature survey at `high`; summary at `medium`; the
fallback verdict at `low`. Retry limits follow the paper (3/2/3).

**Smoke test.** One low-effort live call per Claude model instead of one per
effort level; `QED_SKIP_LIVE_SMOKE=1` skips live calls.
