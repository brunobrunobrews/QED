# QED Harness

**A multi-agent mathematical research harness you can watch, audit, and steer.**
A fork of [proofQED/QED](https://github.com/proofQED/QED) by Chenyang An, Qihao Ye,
Minghao Pan and Jiayun Zhang ([paper](https://arxiv.org/abs/2604.24021)). Upstream
remains the reference for the original decomposition method and its results.

QED takes a theorem stated in LaTeX and coordinates frontier coding/reasoning CLIs
(Claude, Codex, Gemini) across long-horizon mathematical research—producing either an
independently verified proof or a structured, auditable record of every verified lemma,
counterexample, obstruction, and open frontier.

It runs projects in three modes, centered on **Hybrid Mode**:

- **Hybrid (primary)** runs a project as a self-governing research institution with
  explicit anti-fixation guardrails. Researchers explore leads from a **Unified
  Question Queue** (`Q…`), maintain a shared **Knowledge Bank** (`L…`), read papers
  directly (`paper` arXiv/PDF reader + `WebFetch`), and verify claims via a blind
  Referee (with optional **executable Python witness checks** run in an isolated
  sandbox before LLM review). Every proof strategy is governed by a **Track Contract**
  (`T…`) carrying an explicit reduction bridge (`A ⇒ Main Theorem`), a `probe → deepen`
  gate, checkpoint budgets, a Magentic-One-style `stall_count` guardrail, and a
  **Retired Tracks Graveyard**. The **Teacher** curates the queue, updates bridge
  statuses, and maintains a living `STATE.md`; the **Orchestrator** opens, promotes,
  pivots, or retires tracks; and the **Methodologist** audits process telemetry.
- **Tight** runs a fixed multi-stage pipeline: strategist panel map, split key/detail
  provers, targeted patch revisions, nested child subprojects, and a staged
  verification cascade.
- **Loose** gives one persistent frontier session direct tools, a shared SQLite
  workspace, and an independent referee.

<p align="center"><img src="docs/images/harness-overview.png" alt="The QED Harness Overview" width="100%"></p>

## What the fork adds

| Area | What the fork provides |
| --- | --- |
| **Hybrid Institution** | Tool-free Orchestrator, Teacher (`STATE.md` + Question Queue curator + bridge auditor), Methodologist (telemetry-driven process auditor), and peer researchers working in unified `qed` command turns with live turn mailboxes |
| **Track Contracts & Anti-Fixation** | Structured `T…` proof tracks (`probe` / `deepen` / `frozen` / `retired`) with explicit `A ⇒ Main Theorem` bridges, kill conditions, deterministic cycle budgets (`3` probe / `8` deepen), `stall_count` caps against infinite rubber-stamped renewals, auto-freeze on refuted bridges, and a Retired Tracks Graveyard ([ADR 0005](docs/adr/0005-track-contracts-and-anti-fixation.md)) |
| **Verification & Witnesses** | Blind isolated Referees (`tool_free=True, no_search=True`), staged screen/confirmation cascades, deterministic Python verdicts, and optional executable Python `check:` witness scripts executed in an isolated `Monty` sandbox before Referee review |
| **Literature & Tools** | Direct read-only `paper` command (arXiv search, cached HTML/LaTeX/PDF extraction with `--find`/`--offset` slicing and SSRF guards) + `WebFetch` for workers, paired with a specialized context-isolated **Deep `literature_survey`** auditor for multi-paper obstruction and hypothesis audits |
| **Clean 4-Layer Architecture** | Strict acyclic package DAG (`code/store/` ← `code/kernel/` ← `code/hybrid/` ← `ui/routes/`) with isolated legacy `code/modes/{tight,loose}/`, 5 clean `prompts/` folders, and automated architectural tests (`code/test_architecture_dag.py`) |
| **React Desktop Interface** | Fast Starlette + React 19 desktop app (`ui/server.py` + `ui/routes/` + `ui/web/`): Editorial Brief **Research Map** with live Track Contract cards & Graveyard, **Slack-style Board** channels (separating discussions from turn logs), **Flow** activity visualizer, skeleton loading states, and two themes |
| **Reliability & Limits** | Safe Stop, Safe Stop Now, and Immediate Stop across project trees; resumable provider sessions; weekly quota brakes enforced in the kernel; one-click Windows launchers |
| **Scale & Memory** | Parallel branches, nested subprojects, pull-based Knowledge Bank with dependency demotion, provenance ledger, shared SQLite workspace, and Auto/HITL director controls |

[FORK_NOTES](FORK_NOTES.md) details every design decision and module seam.

## Quick start

You need [Git for Windows](https://git-scm.com/download/win) (or bash on macOS/Linux),
Python 3.11+, and at least one signed-in model CLI (`codex`, `claude`, or `gemini`/`agy`).

```powershell
git clone https://github.com/brunobrunobrews/QED.git
cd QED
py -3.11 -m venv .venv
.venv\Scripts\python.exe -m pip install -r ui\requirements.txt
npm install -g @openai/codex   # or Claude Code: irm https://claude.ai/install.ps1 | iex
codex login
```

Double-click **`start_ui.cmd`** (or run `.\start_ui.ps1`). The Harness opens on
<http://localhost:8501>. Choose **New project**, paste the theorem in LaTeX, select
**Hybrid**, **Tight**, or **Loose**, and start. Closing the browser never stops a run;
**Continue** resumes cleanly from the last checkpoint.

From a terminal, `.\run_qed.ps1` proves `problem\problem.tex`. See
[Setup and configuration](docs/setup.md) for macOS/Linux, API keys, models, and quota brakes.

## Architecture at a glance

```text
Layer 3 · ui/          Starlette server (ui/server.py + ui/routes/*) & React 19 desktop app (ui/web/)
Layer 2 · code/hybrid/ Hybrid engine: loop, commands, actions, initiative, wakes, review, mailbox, method_watch
Layer 1 · code/kernel/ Unified model execution chokepoint: capability profiles, quota brakes, provider CLIs
Layer 0 · code/store/  Pure on-disk state (zero model calls): jobs, records, questions, tracks, map
Legacy  · code/modes/  Isolated Tight and Loose mode runners
Prompts · prompts/     Five clean folders: hybrid/, roles/, tight/, loose/, shared/
```

Architectural invariants (layer purity, zero circular imports inside `store/`, `kernel/`,
and `hybrid/`, and prompt layout) are enforced automatically by `code/test_architecture_dag.py`.

## Documentation

| Page | What it covers |
| --- | --- |
| [Setup and configuration](docs/setup.md) | Installing, authentication tracks, models, limits, quota brakes, standalone verifier, security |
| [Editing agent prompts](prompts/README.md) | The 5-folder prompt layout, section headers, placeholders, and runtime loading |
| [Running proofs](docs/guide.md) | Running and steering projects, subprojects, resuming, logs, and output files |
| [Research network & Track Contracts](docs/research-network.md) | Hybrid peer initiative, Question Queue, Track Contracts, `paper` reader, Methodologist, and conditional arguments |
| [Hybrid institution](docs/hybrid-institution.md) · [Decision records](docs/adr/) | Design notebook and ADRs `0001`–`0005` (harness powers, no pause ladder, budgets, question prompts, track contracts) |
| [Architecture guide](docs/architecture.html) ([Spanish](docs/architecture.es.html)) | Visual system guide and diagrams |
| [FORK_NOTES](FORK_NOTES.md) | Complete breakdown of what the fork changes, code layout, and credits |

## Safety

Agents run model CLIs with workspace access inside your project folder. QED enforces
capability profiles in `code/kernel/invoke.py` (sandboxed Codex, restricted Claude Code
without shell execution, sandboxed Gemini, strictly tool-free & search-free Referees and
Coordinators, and `Monty`-sandboxed Python + authorized SQLite in `code/agent_workspace.py`),
plus SSRF guards in `code/paper_reader.py`. Even so, CLI sandboxes are not an OS security
boundary: review `prompts/`, prefer a VM or clean environment, and read the
[security notes](docs/setup.md#security-warning).

## Credits and citation

QED was created by **Chenyang An, Qihao Ye, Minghao Pan and Jiayun Zhang**
([proofQED/QED](https://github.com/proofQED/QED), [paper](https://arxiv.org/abs/2604.24021)).
Their [five expert-verified results](docs/upstream-results.md) were produced with upstream QED.
This fork is maintained by [brunobrunobrews](https://github.com/brunobrunobrews).

The fork's multi-agent architecture also draws from:
- OpenAI's [Cycle Double Cover prompt](https://cdn.openai.com/pdf/04d1d1e4-bc75-476a-97cf-49055cd98d31/cdc_prompt.pdf) (parallel approach families, blocked-route reopening, adversarial verification),
- Anthropic's engineering posts on [Multi-agent governance](https://www.anthropic.com/research/multi-agent-governance), [*Unhobbling agent harnesses*](https://claude.dev/blog/unhobbling-agent-harnesses/), [*How we built our multi-agent research system*](https://www.anthropic.com/engineering/multi-agent-research-system), [*Effective harnesses for long-running agents*](https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents), and [*Building a C compiler with a team of parallel Claudes*](https://www.anthropic.com/engineering/building-c-compiler),
- Microsoft Research's **Magentic-One** (dual task/progress ledger and stall-counter replanning), Steve Yegge's **Beads** (externalized structured task state), and SAIR Foundation's **Open Math Harness** (machine-checkable verification artifacts),
- Simon Patole's [Agent Flow](https://github.com/patoles/agent-flow) (Apache-2.0) for the Activity **Flow** visualizer.

See [FORK_NOTES](FORK_NOTES.md#credits) for full attributions.

<details>
<summary><b>Citations</b></summary>

```bibtex
@inproceedings{an2026qed,
    title={{QED}: An Open-Source Multi-Agent System for Generating Mathematical Proofs on Open Problems},
    author={Chenyang An and Qihao Ye and Minghao Pan and Jiayun Zhang},
    booktitle={3rd AI for Math Workshop: Toward Self-Evolving Scientific Agents},
    year={2026},
    url={https://openreview.net/forum?id=EPCNlZRUc3}
}
```

```bibtex
@article{an2026carleman,
    title={{Carleman} Estimates for Wave Equations on the Half-Line: {AI}-Assisted Weights and Applications},
    author={An, Chenyang and Wang, Yu and Ye, Qihao and Zhang, Zhongqiang and Zhuang, Qiao},
    journal={arXiv preprint arXiv:2609.06283},
    year={2026}
}
```

</details>

## License

MIT, as upstream: see [LICENSE](LICENSE).
