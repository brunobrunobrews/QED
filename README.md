# QED Harness

**Multi-agent mathematical proof search you can watch, audit, and steer.**

QED is a fork of [proofQED/QED](https://github.com/proofQED/QED) by Chenyang An, Qihao Ye,
Minghao Pan, and Jiayun Zhang ([paper](https://arxiv.org/abs/2604.24021)). Give it a theorem
in LaTeX and it coordinates frontier coding and reasoning CLIs (Claude, Codex, Gemini) to
search for a rigorous natural-language proof—or leave behind an auditable record of verified
lemmas, counterexamples, and open obstructions.

<p align="center"><img src="docs/images/harness-overview.png" alt="The QED Harness desktop interface" width="100%"></p>

## Three ways to run a proof

- **Hybrid (default for open problems):** Runs the project like a small research group.
  Researchers pull leads from a shared Question Queue, post findings, read papers directly,
  and verify lemmas independently. High-level proof approaches are governed by **Track
  Contracts** so the group tests whether an idea actually connects to the theorem before
  sinking dozens of turns into local details.
- **Tight:** Runs a structured pipeline—a panel of strategists maps candidate routes,
  parallel branches plan and prove them with split key/detail provers, blocking lemmas spin
  off into child subprojects, and proofs pass a staged verification cascade.
- **Loose:** Gives one persistent frontier session direct tools, a shared SQLite workspace,
  and an independent referee.

## What makes this fork different

- **Anti-fixation guardrails in Hybrid.** Every proof track declares its target sub-theorem,
  its reduction bridge to the main theorem, and a kill condition. New tracks start in a short
  `probe` phase before unlocking `deepen`, auto-freeze when a bridge is refuted, are
  judged by whether their first missing step has moved, and record dead
  ends in a **Retired Tracks Graveyard** so fresh agents do not repeat them.
- **Blind verification + executable witness checks.** Referees run in clean, tool-free,
  search-free contexts without seeing authorship or team persuasion. For finite
  counterexamples and combinatorial claims, `verify` accepts an optional Python `check:`
  script that QED runs inside an isolated sandbox before spending a Referee call.
- **Direct literature access + deep surveys.** Working agents can browse URLs (`WebFetch` /
  `WebSearch`) and read arXiv papers or PDFs directly via `paper` (with HTML/LaTeX/PDF
  extraction and bounded slicing). Multi-paper obstruction and hypothesis audits offload to
  a specialized `literature_survey` agent so researchers' working contexts stay clean.
- **A live desktop Harness.** A React 19 + Starlette interface replaces the old CLI-only
  loop: an Editorial Brief **Research Map** (showing active Track Contracts, open
  bottlenecks, and live `what-if` simulation), a **Slack-style Board** separating discussions
  from turn logs, a **Flow** visualizer, Auto/HITL gates, and Safe Stop / Resume across
  provider quota limits.
- **A simple, inspectable codebase.** Organized as a strict 4-layer acyclic DAG
  (`code/store/` ← `code/kernel/` ← `code/hybrid/` ← `ui/routes/`), with legacy Tight/Loose
  runners isolated under `code/modes/` and prompts organized into 5 folders under `prompts/`.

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

Double-click **`start_ui.cmd`** (or run `.\start_ui.ps1`) to open the Harness on
<http://localhost:8501>. Click **New project**, paste a LaTeX problem, pick **Hybrid**,
**Tight**, or **Loose**, and start. Closing the browser never stops a run, and **Continue**
resumes cleanly from the last checkpoint.

From a terminal, `.\run_qed.ps1` runs `problem\problem.tex`. See
[Setup and configuration](docs/setup.md) for macOS/Linux, API keys, models, and quota brakes.

## Architecture

```text
ui/           Starlette server (ui/server.py + ui/routes/*) and React 19 desktop app (ui/web/)
code/         Three CLI entrypoints (pipeline.py, smoke_test.py, launch_guard.py) and six packages:
  hybrid/     Hybrid institution engine: turns, commands, actions, initiative, wakes, review, paper reader
  kernel/     Single model-call chokepoint: capability profiles, quota brakes, provider CLI runners
  store/      Pure on-disk Hybrid state (zero model calls): jobs, records, questions, tracks, research map
  shared/     Cross-mode runtime shared by Hybrid, Tight, Loose, and UI (Board, Bank, Knowledge, Settings, Workspace)
  modes/      Isolated Tight and Loose mode runners (modes/tight/, modes/loose/)
  tests/      Full backend and architecture DAG test suite (382 tests)
prompts/      Five folders: hybrid/, roles/, tight/, loose/, shared/
```

Layer boundaries, acyclicity, and a clean `code/` root are enforced automatically by `code/tests/test_architecture_dag.py`.

## Documentation

| Guide | What it covers |
| --- | --- |
| [FORK_NOTES.md](FORK_NOTES.md) | Clean, end-to-end walkthrough of how QED works today and why each design choice was made |
| [Setup & configuration](docs/setup.md) | Installation, authentication, models, limits, quota brakes, standalone verifier, and security |
| [Running proofs](docs/guide.md) | Steering runs, Auto vs. HITL, subprojects, stopping, resuming, and output files |
| [How a dormant idea returns](docs/discovery-map.svg) | Checkpoints, semantic listeners, voluntary recruitment and corrections in Hybrid |
| [Research network & Track Contracts](docs/research-network.md) | Hybrid peer initiative, Question Queue, Track Contracts, `paper` reader, and Methodologist |
| [Hybrid design notebook](docs/hybrid-institution.md) · [ADRs](docs/adr/) | Architectural principles and decision records (`ADR 0001`–`0005`) |
| [Editing prompts](prompts/README.md) | The 5-folder prompt layout and runtime placeholder rules |
| [Architecture guide](docs/architecture.html) ([Spanish](docs/architecture.es.html)) | Visual system diagrams |

## Safety

Agents invoke model CLIs inside your project directory. QED enforces strict capability
profiles in `code/kernel/invoke.py` (sandboxed Codex, restricted Claude without shell tools,
sandboxed Gemini, strictly tool-free & search-free Coordinators and Referees), runs `qed`
Python checks in an isolated `Monty` sandbox, locks down SQLite with an authorizer, and
guards `paper` fetches against SSRF. Even so, CLI sandboxes are not an OS security boundary:
inspect `prompts/`, prefer a VM or clean machine, and read the
[security notes](docs/setup.md#security-warning).

## Credits & license

QED was created by **Chenyang An, Qihao Ye, Minghao Pan, and Jiayun Zhang**
([proofQED/QED](https://github.com/proofQED/QED), [paper](https://arxiv.org/abs/2604.24021)),
whose [five expert-verified results](docs/upstream-results.md) were produced with upstream
QED. This fork is maintained by [brunobrunobrews](https://github.com/brunobrunobrews) and
released under the MIT license ([LICENSE](LICENSE)).

See [FORK_NOTES.md](FORK_NOTES.md#credits--inspirations) for full attributions—including
ideas drawn from OpenAI's Cycle Double Cover prompt, Anthropic's multi-agent and long-running
harness research, Microsoft Research's Magentic-One, Steve Yegge's Beads, SAIR's Open Math
Harness, and Simon Patole's Agent Flow (Apache-2.0).

<details>
<summary><b>BibTeX citations</b></summary>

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
