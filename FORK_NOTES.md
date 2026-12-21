# Fork Notes

This repository is a fork of [proofQED/QED](https://github.com/proofQED/QED). Upstream QED
introduced the core decomposition-and-verification method for proving open mathematical
problems. This fork turns that foundation into a **long-horizon, multi-agent research
harness** that runs natively on Windows, macOS, and Linux across Claude, Codex, and Gemini
CLIs, with a live desktop interface for watching and steering runs.

This document describes the system **as it works today**, organized by topic rather than
commit history.

---

## 1. How a run works

Every project is a single folder under `ui/proof_runs/` containing `problem.tex`, its
configuration (`project_config.yaml`), and everything the agents produce. The folder is the
contract between the runner and the desktop UI: each run executes in its own Python process,
so closing the browser never interrupts a proof search.

- **Launchers:** `start_ui.cmd` (or `.\start_ui.ps1`) starts the desktop app at
  `http://localhost:8501`; `start_eva_ui.cmd` opens it with the EVA theme; `.\run_qed.ps1`
  runs a theorem from the terminal.
- **Three ways to stop:**
  - **Safe Stop:** lets in-flight calls reach their next clean checkpoint before exiting.
  - **Safe Stop Now:** sends a cooperative wrap-up notice to active agents (also used by
    weekly quota brakes across a project family).
  - **Immediate Stop:** terminates the process tree immediately.
- **Resumable everywhere:** Every provider tracks session/thread IDs (`--session-id` /
  `--resume` on Claude, `thread_id` resume on Codex, session lookup on Gemini). A crash,
  stop, or quota pause resumes finished work instead of paying for it twice.
- **Three proof modes:** Every project runs in **Hybrid** (default for open problems),
  **Tight** (structured multi-stage pipeline), or **Loose** (one warm frontier session).
- **Proof writeup (Stage 1.5):** When any mode produces a verified proof, QED archives the
  raw proof (`proof_verified_raw.md`), inlines cited Bank lemmas, polishes it into
  `proof_polished.md` and `proof.tex`, and re-checks the writeup with the standalone
  verifier (`verify/verify.py`). Only a passing writeup replaces `proof.md`.

---

## 2. Hybrid Mode: a self-governing research institution

Hybrid Mode replaces rigid attempt choreography with a network of specialized agents sharing
structured state on disk. All agents communicate and act through one compact `qed` command
language—either in fenced blocks at the end of a turn or mid-turn through a live file
mailbox (`code/hybrid/mailbox.py`) without spending extra provider turns.

### Roles and separation of powers

| Role | Capability Profile | Responsibility |
| --- | --- | --- |
| **Orchestrator (`strategist`)** | Tool-free, no search | Portfolio strategy: opens, promotes, refines, pivots, or retires Track Contracts; starts or parks investigations and child projects; submits complete proofs. |
| **Teacher (`teacher`)** | Tool-free, no search | Mathematical memory & curation: maintains the living `STATE.md` brief, deduplicates/settles the Question Queue (`disposition`), audits Track bridges (`track bridge`), and assigns questions to tracks (`track assign`). Woken only when `curation_delta()` shows real Bank or queue changes. |
| **Methodologist (`methodologist`)** | Tool-free, no search | Process auditor: reads zero-token `process_telemetry` (including per-track bridge/budget/stall health) on periodic or incident triggers to catch systemic waste, repeated failures, or local fixation. |
| **Researchers (`researcher`, `key_prover`, `detail_prover`)** | Worker tools + search + `paper` | Do the mathematics: investigate leads, run Python/SQL experiments, read papers directly, verify lemmas via `verify`, and propose follow-up questions. |
| **Literature Survey (`literature_survey`)** | Worker tools + search + `paper` | Deep multi-paper auditor: runs in an isolated context to survey published obstructions, verbatim theorem hypotheses (`[OPENED]` vs. `[UNVERIFIED LEAD]`), and alternative techniques without polluting a researcher's context window. |
| **Referees (`detailed_verifier`, `structural_verifier`, `lemma_verifier`, `adversarial`)** | Strictly isolated, tool-free, no search | Independent mathematical judges: never see who wrote a claim, why the team believes it, or what verdict is hoped for ([ADR 0001](docs/adr/0001-harness-powers.md)). |

### Unified Question Queue & living `STATE.md`

- Open leads live in one structured queue (`code/store/questions.py`, `Q1`, `Q2`, …).
  Researchers add leads via `propose` or `finding` (`open_question:`), and public Board
  questions sync automatically.
- Instead of re-reading hundreds of raw Board posts, every colleague orients from `STATE.md`
  (`state_of_proof`), which pairs the Teacher's concise mathematical summary with a live
  auto-rendered **Track Contracts** header.
- Settled questions track the exact revisions of the Bank lemmas they rely on: if a cited
  lemma is later refuted or revised, the question automatically reopens.

### Track Contracts & anti-fixation gates

Long multi-agent runs naturally suffer from **local lemma accumulation**: agents prove dozens
of locally true facts inside a toy sub-model while forgetting to check whether that sub-model
still connects to the main theorem. QED counters this with lightweight **Track Contracts**
(`code/store/tracks.py`, [ADR 0005](docs/adr/0005-track-contracts-and-anti-fixation.md)):

1. **Explicit contracts (`T1`, `T2`, …):** Every active proof strategy declares:
   - `target`: sub-theorem `A` being pursued,
   - `bridge`: the exact reduction `A ⇒ Main Theorem`,
   - `bridge_status`: `untested | plausible | verified | refuted`,
   - `kill_condition`: what finding retires the approach.
2. **Probe before deepening:** New tracks start in `probe` (default cap: **3** completed
   investigations) to test bridge feasibility and small counterexamples first. Promotion
   `probe → deepen` (`track verdict T1 promote`) is unlocked only after the Teacher marks
   `bridge_status` `plausible` or `verified` with cited `L`/`M`-IDs.
3. **Hybrid sampling gate:** Marking a bridge `refuted` auto-freezes the track (`frozen`)
   and wakes the Orchestrator. Reaching a `probe` (3) or `deepen` (8) cycle budget pauses
   background peer sampling (`initiative.offer`) on that track and wakes the Orchestrator
   once per checkpoint—while untagged exploratory questions stay open for horizontal
   serendipity and the Orchestrator can always explicitly dispatch bridge-repair work.
4. **Stall guardrail:** Renewing `deepen` via `track verdict T1 refine` without new Teacher
   bridge progress increments `stall_count`. One grace cycle is allowed; at
   `stall_count >= 2`, `refine` is blocked, forcing a `pivot` or `retire`.
5. **Retired Tracks Graveyard:** Retired and pivoted tracks stay rendered at the top of
   `STATE.md` and in the Research Map UI with their kill reasons and cited obstructions so
   fresh agent instances do not resurrect dead routes under new wording.

### Direct `paper` lookup vs. deep `literature_survey`

Working researchers do not need a proxy for quick bibliographic lookups: Claude workers get
`WebSearch` + `WebFetch` (still without shell execution), Codex workers get `--search`, and
every worker gets the read-only `paper` command (`code/paper_reader.py`):

- `paper search QUERY` searches the arXiv Atom API.
- `paper arxiv:ID [--find TEXT | --offset N]` fetches and caches arXiv HTML, falling back to
  LaTeX `.tex` source and PDF text extraction, returning bounded 10k-character slices.
- `paper https://URL` reads HTTPS PDFs or web pages with strict SSRF protection (blocking
  `http://`, `localhost`, and private/loopback IPs).

Broad multi-paper surveys stay offloaded to `literature` (`literature_survey`), keeping
researchers' working contexts focused.

---

## 3. Verification & executable witnesses

Verification is where mathematical rigor lives, and QED enforces two strict rules: **blind
isolation** and **deterministic checks wherever possible**.

- **Blind referees:** Verifiers and adversarial reviewers run under the `referee` capability
  profile (`tool_free=True`, `no_search=True`, disposable empty temp directory, zero resume).
  They receive only the statement, proof, and verified dependencies.
- **Executable Python witness checks (`check:`):** Inside `verify`, a researcher proving a
  finite counterexample or combinatorial construction can attach an optional self-contained
  Python `check:` script alongside `statement:` and `proof:`.
  1. `code/hybrid/review.py` runs `check:` inside QED's isolated `Monty` sandbox
     (`code/agent_workspace.py`, 32 MB RAM, 5s timeout, no filesystem or network) *before*
     calling the LLM Referee.
  2. If an assertion or runtime error fails, `verify` returns `UNRESOLVED` (`failed_check`)
     immediately—spending zero Referee tokens.
  3. If it passes, the Harness attaches the executed script and stdout to the Referee's
     packet so the Referee checks whether the code faithfully encodes the theorem rather than
     eyeballing large finite graphs by hand.
- **Staged verification cascade (full proofs & `submit`):**
  1. Cheap structural and detailed **screens** can only reject (for located defects).
  2. Full-effort **confirmation** alone can accept (`confirm_passes`, default 1).
  3. Any step marked `CANNOT FOLLOW:` triggers one re-run at `escalate_tier`.
  4. **Python verdict parsing:** a proof passes only when the final `Overall Verdict` is
     `PASS` and every summary row is `PASS`.

---

## 4. Tight & Loose modes

Both legacy modes remain isolated under `code/modes/` and share the same verification
cascade, Knowledge Bank, Board, and desktop UI.

### Tight Mode (`code/modes/tight/`)

1. **Strategy panel & map:** 1–5 independent strategists propose distinct approach families,
   critique each other once, and the Orchestrator synthesizes `strategies/strategies.yaml`
   plus `pitfalls.md`.
2. **Split provers & targeted patches:** In `split` mode, the **Key Prover** proves hard
   steps into `key_steps.md`, and the **Detail Prover** completes routine steps and assembles
   the proof verbatim (checked in Python). On `REVISE_PROOF`, only failing steps are patched.
3. **Escalation & stagnation:** Provers that hit a false step escalate directly to the
   **Regulator**. When attempts fail, the **Strategy Judge** rules the route `VIABLE`,
   `BLOCKED`, or `REFUTED`. Repeated non-progress triggers a panel `REFRAME`; exhausted maps
   trigger `EXPAND` or pause cleanly for human input.
4. **Parallel branches & nested subprojects:** Multiple routes run concurrently across
   branches (`max_concurrent_agents`). When a route is `BLOCKED` on a theorem-strength lemma,
   the Orchestrator can delegate it to a child project (`subprojects/`), sharing family
   capacity and stop controls, and inheriting verified results back up one level at a time.

### Loose Mode (`code/modes/loose/`)

Drops upfront planning, split provers, and the regulator in favor of one warm frontier
session (`prompts/loose/loose_math.md`) equipped with direct tools, a shared SQLite
workspace (`loose/workspace.db`), and an independent referee loop.

---

## 5. Shared memory & tools

Agents share no hidden chat history—every call starts clean and pulls only what it needs:

- **Knowledge Bank (`code/lemma_bank.py`, `lemmas/`):** Stores `proposed`, `verified`, and
  `refuted` lemmas, partials, and counterexamples with explicit dependencies. Only verified
  entries may be cited as facts (`[[bank:L3]]`); refuting a lemma automatically demotes its
  dependents.
- **Board (`code/board.py`, `board/`):** Persistent message log with `@mentions`, delivery
  receipts, discussions, and direct replies.
- **Provenance ledger (`code/ledger.py`, `ledger.jsonl`):** Records every call's author,
  model, duration, and hashed artifacts under stable `qed:` addresses.
- **Isolated workspace (`code/agent_workspace.py`):** Provides `python` (via the
  `pydantic_monty` sandbox—no host eval, mounts, or subprocesses) and `sql` (dedicated
  SQLite connection with `PRAGMA trusted_schema=OFF` and an explicit authorizer).
- **Subagents (`code/subagents.py`):** Any worker can fan out bounded parallel helper tasks
  via `qed-subagents` without allowing recursive subagent cascades.

---

## 6. Desktop interface & human steering

`ui/server.py` + `ui/routes/*` (Starlette, Uvicorn, Watchdog WebSocket) serve the React 19
app in `ui/web/` (Vite, TypeScript, Motion, Sonner, offline KaTeX). The older Streamlit UI
has been removed.

- **Overview & Editorial Brief Research Map (`ResearchMap.tsx`):** In Hybrid mode, Research
  Map supersedes the old Strategy Map—displaying **Active Proof Tracks** (phase, bridge
  status, cycle progress bars, stall badges, clickable Bank `L`-IDs, and collapsible Retired
  Tracks Graveyard), open proposals with live `what-if` reachability simulation, verified
  backbone lemmas, and frame-by-frame timeline playback.
- **Slack-style Board (`Discuss.tsx`):** Channelized views separating `#general` research
  discussions, `#turn-logs` (turn-completion outputs), and direct/role conversations so
  routine receipts never drown out real discussion.
- **Proof & Diff:** Polished, raw, and step-by-step proof viewer, `.tex` copy, and
  proof-to-proof diff.
- **Activity & Flow:** Non-blocking **Flow** visualizer, branch swimlanes, agent grid, and
  `qed:` provenance lookup.
- **Skeleton screens (`Skeleton.tsx`):** Instant responsive loading states instead of UI
  freezes during large project snapshots.
- **Human controls:** Switch between **Auto** and **HITL** approval gates, edit live guidance
  mid-run, answer `@human` questions from the Attention Inbox, queue asks on stopped
  projects, or fork any saved checkpoint into a sibling project.

---

## 7. Models, token economy & quota brakes

- **Roles & tiers (`code/roles.py`):** Roles resolve through configurable tiers
  (`strategist`, `architect`, `worker`, `librarian`) with per-role model and reasoning-effort
  overrides across Claude (`claude`), Codex (`codex`), and Gemini (`gemini` / `agy`).
- **Capability profiles & context isolation (`code/kernel/invoke.py`):** Every invocation
  passes through one chokepoint assigning `worker`, `coordinator`, or `referee` constraints.
  Claude calls run with `--restricted --strict-mcp-config --disable-slash-commands`, cutting
  fixed overhead from ~48k to ~10k tokens per turn.
- **Demand-driven token savings:** Slim 5-folder prompts (`prompts/README.md`), on-demand
  help (`help VERB`), deterministic Python pre-checks (`code/prechecks.py`), incremental
  verification screens, `curation_delta()` gating for Teacher wakes, dynamic watcher effort
  (`medium` routine / `high` on refutations), and live turn mailboxes.
- **Quota limits & weekly brakes (`code/kernel/brakes.py`):** Provider usage limits trigger
  a clean wait-and-resume (or clean exit code `3`) without writing false failures. Configured
  weekly quota reserves are checked directly in the kernel—even in headless runs—and trigger
  Safe Stop Now across the project family when reached.

---

## 8. Codebase architecture & testing

The codebase enforces a **strict 4-layer acyclic DAG** (`store ← kernel ← hybrid ← ui`) with
legacy modes isolated and thin top-level compatibility shims. Every layer rule, acyclicity
check, and prompt-folder invariant is tested automatically by `code/test_architecture_dag.py`.

| Layer | Location | Responsibility |
| --- | --- | --- |
| **Layer 0 · Store** | `code/store/` (`jobs`, `records`, `questions`, `tracks`, `map`) | Pure on-disk state and deterministic projections (zero model calls). |
| **Layer 1 · Kernel** | `code/kernel/` (`invoke`, `brakes`, `runtime`, `providers/{claude,codex,gemini}`) | Single execution chokepoint for capability profiles, quota brakes, session resume, and CLI runners. |
| **Layer 2 · Hybrid** | `code/hybrid/` (`loop`, `commands`, `actions`, `initiative`, `wakes`, `review`, `opening`, `mailbox`, `mail`, `events`, `method_watch`) | Acyclic Hybrid institution engine: Stage 0 opening, `qed` grammar, action replay, track-gated initiative, wakes, verification, and Methodologist watch. |
| **Tools** | `code/agent_workspace.py`, `code/paper_reader.py` | `Monty` Python sandbox (`compute`, `run_check`), authorized SQLite, and SSRF-safe arXiv/PDF reader. |
| **Legacy Modes** | `code/modes/{tight,loose}/` | Isolated Tight and Loose runners—never imported by `store/`, `kernel/`, or `hybrid/`. |
| **Layer 3 · UI** | `ui/server.py`, `ui/routes/*`, `ui/web/` | Thin Starlette server assembling 6 domain route modules (`board_chat`, `progress_scan`, `projects_api`, `research`, `runs`, `snapshots`) and the React 19 frontend. |
| **Prompts** | `prompts/{hybrid,roles,tight,loose,shared}/` | Five clean folders loaded dynamically via `code/prompt_text.py` (no restart needed on edit). |

### Running the test suite

```powershell
# Backend & architecture DAG tests (381 tests)
cd code && ..\.venv\Scripts\python.exe -m unittest discover -p "test_*.py" -q

# UI & server tests (248 tests)
cd ui && ..\.venv\Scripts\python.exe -m unittest discover -p "test_*.py" -q
```

---

## Credits & inspirations

- **Upstream QED:** Created by **Chenyang An, Qihao Ye, Minghao Pan, and Jiayun Zhang**
  ([proofQED/QED](https://github.com/proofQED/QED), [paper](https://arxiv.org/abs/2604.24021)).
  Their [five expert-verified results](docs/upstream-results.md) were produced with upstream
  QED. This fork builds directly on their decomposition method, verification passes, and
  mathematical guidance.
- **OpenAI, [Cycle Double Cover Conjecture prompt](https://cdn.openai.com/pdf/04d1d1e4-bc75-476a-97cf-49055cd98d31/cdc_prompt.pdf):**
  Inspired parallel approach families, blocked-route reopening only with a new mechanism,
  adversarial verification, and a coordinating root agent.
- **Anthropic engineering & governance research:**
  - [*Multi-agent governance*](https://www.anthropic.com/research/multi-agent-governance),
    [*Safely scaling multi-agent teams with Claude Fable 5.2*](https://claude.dev/blog/safely-scaling-multi-agent-teams-with-fable-5-2/),
    and [*Evidence from scaling agents at Anthropic*](https://www.anthropic.com/institute/scaling-agents)
    informed parallel teams, shared databases, duplicate-effort handling, and layered brakes.
  - [*Unhobbling agent harnesses*](https://claude.dev/blog/unhobbling-agent-harnesses/) guided
    removing rigid decision ladders, keeping hard backstops, and Loose Mode.
  - [*How we built our multi-agent research system*](https://www.anthropic.com/engineering/multi-agent-research-system),
    [*Effective harnesses for long-running agents*](https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents),
    [*Harness design for long-running application development*](https://www.anthropic.com/engineering/harness-design-long-running-apps),
    and [*Building a C compiler with a team of parallel Claudes*](https://www.anthropic.com/engineering/building-c-compiler)
    informed Track Contracts, Probe-then-Deepen effort scaling, isolated deep literature
    surveys, and guarding against Goodharting local verifiers.
- **Microsoft Research, *Magentic-One*:** Inspired the per-track `stall_count` guardrail
  that prevents infinite rubber-stamped renewals and forces an outer-loop pivot or retirement.
- **Steve Yegge, *Beads / Gas Town*:** Validated externalizing structured track and question
  state outside LLM context windows and cutting human supervision tax via contract cards.
- **SAIR Foundation, *Open Math Harness (Nucleus)*:** Inspired executable, machine-checkable
  verification certificates (`check:` Python scripts inside `verify`).
- **Huang & Yang** (IMO 2025 pipeline, arXiv 2507.15855): classified findings,
  `FIXED`/`DISAGREE` dialogue, no bluffing, and independent confirmation passes.
- **FunSearch & AlphaEvolve** (best earlier attempts), **Station** (stagnation reviews), and
  **Stemma** (provenance ledger).
- **Simon Patole, [Agent Flow](https://github.com/patoles/agent-flow)** (Apache-2.0): the
  Activity **Flow** view adapts its web visualizer in `ui/web/src/vendor/agent-flow` (with
  license, trademark notice, and `QED-CHANGES.md`). The view is called **Flow**, not Agent
  Flow, as its trademark notice requests.
