# Fork Notes

This repository is a fork of [proofQED/QED](https://github.com/proofQED/QED). Upstream QED
introduced the multi-agent decomposition-and-verification pipeline for proving open
mathematical theorems. This fork builds on that foundation across three modes—**Tight**,
**Loose**, and **Hybrid**—adding a live React desktop interface, parallel branches, nested
subprojects, shared institutional memory, resumable provider sessions across Claude, Codex,
and Gemini CLIs, and native Windows/macOS/Linux support.

This guide describes the **full system as it works today**, giving equal clarity to the
original Tight/Loose pipeline machinery, the Hybrid research network, and the newer
anti-fixation and codebase-layout improvements.

---

## 1. How a run proceeds

Each project lives in one folder under `ui/proof_runs/` containing `problem.tex`, its
configuration (`project_config.yaml`), and all artifacts produced by the agents. The folder
is the contract between the runner and the desktop UI: every run executes in its own Python
process, so closing the browser never interrupts a proof search.

- **Launchers:** `start_ui.cmd` (or `.\start_ui.ps1`) starts the Harness on
  `http://localhost:8501`; `start_eva_ui.cmd` opens it in the EVA theme; `.\run_qed.ps1`
  runs `problem\problem.tex` from the terminal (`run.sh` on macOS/Linux).
- **Pipeline stages (`code/pipeline.py`):**
  1. **Smoke test (`code/smoke_test.py`):** one cheap live check per configured model
     (`QED_SKIP_LIVE_SMOKE=1` skips it).
  2. **Stage 0 (Literature survey):** classifies problem difficulty (`Easy` vs. `Hard`) and
     produces `related_work.md` plus a concise ≤ 400-word digest. An `Easy` problem gets a
     direct proof and short-circuits; `Hard` problems proceed to Stage 1.
  3. **Stage 1 (Proof search):** executes in **Tight**, **Loose**, or **Hybrid** mode.
  4. **Stage 1.5 (Proof writeup):** on a verified proof, archives `proof_verified_raw.md`,
     inlines cited Bank lemmas, polishes into `proof_polished.md` and `proof.tex`, and
     re-checks the result with the standalone verifier (`verify/verify.py`). Only a passing
     writeup becomes `proof.md`.
  5. **Stage 2 (Summary):** summarizes the search, deciding success from verified proof
     records rather than file existence.
- **Three ways to stop:** **Safe Stop** waits for active calls to hit checkpoints; **Safe
  Stop Now** sends a cooperative wrap-up request (also used by weekly quota brakes across a
  project tree); **Immediate Stop** kills the process tree immediately.
- **Resumable calls:** Every provider saves session/thread IDs (`--session-id` / `--resume`
  on Claude, `thread_id` resume on Codex, session lookup on Gemini), so interrupted calls
  resume instead of repeating completed turns.

---

## 2. Tight Mode: structured decomposition, branches & subprojects

Tight Mode (`code/modes/tight/`) turns proof search into a disciplined, parallelized
pipeline over explicitly mapped proof strategies:

- **Strategist panel & strategy map (`strategies/strategies.yaml`):** 1–5 strategists
  (default 3) independently propose distinct approach families from different lenses,
  critique each other once (shared assumptions, pitfalls, kill criteria, hybrid routes), and
  the Orchestrator synthesizes a ranked map plus `pitfalls.md` and `IDEAS.md`. Interrupted
  panel rounds reuse saved proposals and critiques on resume.
- **Split provers & targeted patches:** In `split` mode, the **Key Prover** proves only the
  plan's key steps into `key_steps.md`; the **Detail Prover** fills routine steps and copies
  key-step blocks verbatim (checked in Python). On `REVISE_PROOF`, only steps named under
  `Failing steps:` are rewritten while unchanged key steps are reused.
- **Escalation, cutoffs & robust resume:** Provers encountering a false or unprovable step
  post an escalation directly to the **Regulator** rather than improvising. Two consecutive
  failures on the same steps force a `REVISE_PLAN`. The decomposer sees the best earlier
  attempts (after FunSearch/AlphaEvolve), and `.writing`/`.key_done` markers make resume
  safe across crashes.
- **Strategy Judge, stagnation & exhaustion:** After an unsuccessful attempt, the Judge
  rules the *strategy* `VIABLE`, `BLOCKED` (missing a theorem-strength lemma), or `REFUTED`
  (false claim or circularity), grading gaps from 1 (local repair) to 6 (counterexample).
  Repeated failed attempts without progress trigger a panel **REFRAME** (dropping shared
  hidden assumptions); running out of viable routes triggers **EXPAND** or writes
  `EXHAUSTION_REPORT.md` and pauses cleanly for `@human`.
- **Parallel branches (`branches.json`):** With `decomposition.parallel.branches > 1`,
  multiple strategies run concurrently under a global `max_concurrent_agents` cap, with
  per-branch Board cursors (`@key_prover@b2`) and optional Connector / cross-pollination
  leads. The first verified proof stops sibling branches cleanly.
- **Nested subprojects (`subprojects/`):** When a route is `BLOCKED` on a level-5
  theorem-strength lemma, the Orchestrator can spin off a child project to prove that lemma
  independently (or an operator can request one historically via `/subproject ST1 STEP8`).
  Children share family capacity, inherit panel models/efforts and stop controls, return
  verified results up one level at a time, and can post `parent-refutation` counterexamples
  that retire a doomed parent route.
- **Operator steering (`chair_actions.py`, `chair_control.py`):** Talking to the
  Orchestrator on the Board lets it switch or abandon strategies (`qed-strategy`), convene
  `REFRAME`/`EXPAND` rounds, jump a branch to a specific stage, grant extra plans, or update
  live settings (`qed-control`). Any checkpoint can also be forked into a sibling project.

---

## 3. Loose Mode: one warm frontier session

Loose Mode (`code/modes/loose/`, `prover.mode: loose`) drops upfront planning, split
provers, and the regulator for problems where frontier models do better with direct freedom:

- One persistent session (or one per branch) guided by `prompts/loose/loose_math.md` with
  direct tools, a shared WAL-mode SQLite workspace (`loose/workspace.db`), and optional
  `strategies/IDEAS.md` inspiration from a one-shot strategist panel.
- Every candidate proof goes to an independent fresh-context referee, whose critique feeds
  back into the same session up to `loose.max_verify_rounds`.

---

## 4. Hybrid Mode: an autonomous research network

Hybrid Mode (`code/hybrid/`, `code/store/`) runs a project as a self-governing mathematical
institution where agents decide what to investigate and the Harness enforces verification,
human approvals, spending limits, referee independence ([ADR 0001](docs/adr/0001-harness-powers.md)),
and anti-fixation gates ([ADR 0005](docs/adr/0005-track-contracts-and-anti-fixation.md)).

### Core research network mechanics

- **Opening survey & independent readings:** A fresh Hybrid root runs a Literature Survey,
  then configured Strategists read a frozen snapshot independently (in parallel, without
  ranking or assigning work) and hand off concrete mechanisms and first discriminating tests
  to opening peer researchers (`network.opening_peers`, default 2) and the Orchestrator.
- **Unified `qed` command turns & live turn mailbox:** Every colleague acts via fenced `qed`
  commands—and during an active turn can write commands to `requests/NAME.qed` in its turn
  folder and read answers + incoming Board mail from `inbox.json` without burning extra
  provider turns (`code/hybrid/mailbox.py`).
- **Peer initiative, delivery & subscriptions:** Colleagues can open discussions, volunteer
  on threads, `ask` or `invite` peers (including across linked family projects), register
  passive or waking `listen` subscriptions (`claim`, `reply`, `settled`, `at`), query
  `@network` (Messenger) for read-only Research Map queries, convene **family seminars**
  (independent talks + shared Coffee), launch **sealed independent child projects**
  (`start project --independent`), and test **conditional implications** (`argument`,
  `what-if`, `without`).
- **Five differentiated organs (zero legacy middlemen):**
  - **Organ 1 · Foraging Explorers (`researcher`):** own isolated scratch workspaces, read papers directly (`paper`), verify lemmas directly via `verify` (with optional `Monty` `check:` scripts), and submit complete proofs directly via `submit`.
  - **Organ 2 · Unified Field Synthesizer (`synthesizer`, tool-free):** maintains `STATE.md` under demand-driven $D \times C$ homeostasis, curates the Question Queue, updates track plans (`--new-step`), runs **Track-Native Horizontal Gene Transfer** (`discovery.py` + `connect`), and presents failure patterns to `@immune`.
  - **Organ 3 · Attention Allocator (`strategist`, tool-free):** steers portfolio-level track verdicts (`promote`, `refine`, `pivot`, `retire`), coalesces sibling `ask` replies via synaptic summation, and sleeps at 0 tokens between real wake events.
  - **Organ 4 · Blind Referee (`detailed_verifier` / `structural_verifier`):** sealed outside the membrane with zero shared history; the sole authority that mints `verified` Bank lemmas (and re-examines contradicting verified lemmas via `verify L5 --against L9`).
  - **Organ 5 · Adaptive Immune System (`@immune`):** intrinsic non-toggleable falsification organ combining 3 germline Innate antibodies with Acquired Memory Antibodies (`A#`), opsonization (`OP#`), conditional anergy, and the **Living Counterexample Petri Dish** (`research/hybrid/petri/` — zero-token screening of `test_claim(specimen)` checks before Referee calls).
  - **Methodologist (`methodologist`, tool-free):** audits process health from zero-token
    `process_telemetry` on periodic (`network.method_review_every`, default 10) or incident
    triggers, and shares `anomaly-stop` authority with the Attention Allocator.
  - **Deep `literature_survey`:** context-isolated multi-paper obstruction and verbatim-hypothesis
    audits on demand (`literature`), keeping working Explorers' contexts lean.
- **Habituation & Pólya Mutation Reflex:** Repeated failed attempts on an unchanged track step cool its pull (`3 / (3 + attempts)`); once `attempts >= 3`, a standing `mutate/T#` lead invites an Explorer to propose a strictly stronger inductive statement (`track open --exploratory`) instead of grinding local patches. Track attribution is inferred automatically on `ask` turns and `Track: T#` prose headers. Provider refusals close the affected action. QED asks the author to review and revise the request, with human review for ambiguous or generated inputs.

### Question Queue, Track Contracts & direct literature tools

- **Unified Question Queue (`code/store/questions.py`) & `STATE.md`:** Open leads (`Q1`,
  `Q2`, …) are proposed directly via `propose` or `finding` (`open_question:`) and synced
  from public Board questions. Settled questions pin the Bank revisions that answered them
  and automatically reopen if a cited lemma is refuted or revised.
- **Track Contracts & sensory tension (`code/store/tracks.py`, `ADR 0005`):** To keep
  long runs from disappearing into local lemma accumulation, active proof strategies declare
  a contract (`T1`, `T2`, …) with `target`, `leverage` (why the target is strictly easier
  than the main theorem), `bridge` (`A ⇒ Main Theorem`), `bridge_status`
  (`untested | plausible | verified | refuted`), `plan`, and `kill_condition`.
  - New tracks start in **`probe`** (or `track open --exploratory` when the bridge is still
    uncertain) and never impose hard investigation caps — instead, untested-bridge deepening
    and repeated stalls raise sensory tension signals in `STATE.md` and to `@immune`.
  - A `refuted` bridge or target auto-freezes the track (`frozen`, down-weighted for repair)
    and wakes the Attention Allocator; `pivot` retires dead ends into the **Graveyard**.
  - Renewing `deepen` via `refine` without new bridge progress increments `stall_count`
    (max `2`, blocking infinite rubber-stamped renewals and forcing `pivot` or `retire`).
  - Retired tracks remain visible in a **Graveyard** at the top of `STATE.md` and in the
    Research Map so fresh agents do not resurrect dead routes under new wording.
- **Direct `paper` reader vs. specialized `literature_survey` (`code/hybrid/paper_reader.py`):**
  Workers have `WebSearch` + `WebFetch` (Claude) / `--search` (Codex) plus the read-only
  `paper` command (`paper search`, `paper arxiv:ID [--find|--offset]`, `paper https://URL`)
  with SSRF guards and cached HTML/LaTeX/PDF extraction for targeted checks. Broad
  multi-paper obstruction and verbatim-hypothesis audits (`[OPENED]` vs. `[UNVERIFIED LEAD]`)
  go to the context-isolated `literature_survey` specialist.

---

## 5. Verification & executable witnesses

Verification is staged, blind, and grounded in deterministic checks:

- **Blind isolation:** Referees and adversarial reviewers run under the `referee` capability
  profile (`tool_free=True`, `no_search=True`, disposable empty temp dir, zero resume),
  never seeing authorship or team reasoning.
- **Executable Python witness checks (`check:`):** Inside `verify`, researchers can attach
  an optional self-contained Python `check:` script alongside `statement:` and `proof:`.
  `code/hybrid/review.py` executes it in QED's isolated `Monty` sandbox (`32 MB` RAM, `5s`
  timeout, no filesystem or network) *before* invoking the blind Referee: failing assertions
  return `UNRESOLVED` (`failed_check`) immediately with zero Referee tokens spent; passing
  scripts attach the Harness-certified script and stdout to the Referee packet so the
  Referee verifies specification fidelity instead of eyeballing finite graphs by hand.
- **Staged verification cascade (full proofs & `submit`):**
  1. Lower-effort structural and detailed **screens** can only reject for located defects.
  2. Full-effort **confirmation** alone can accept (`confirm_passes`, default 1).
  3. Any `CANNOT FOLLOW:` finding triggers one escalation re-run at `escalate_tier`.
  4. **Structured dialogue & Python verdict:** findings are classified as Critical Errors or
     Justification Gaps (after Huang & Yang); provers mark uncertainty with `PARTIAL:` /
     `GAP:` and answer with `FIXED` or `DISAGREE`; Python accepts a proof only when the
     final `Overall Verdict` and every summary row say `PASS`.

---

## 6. Shared memory, workspace & subagents

Agents share no hidden chat history—every call starts clean and pulls only what it needs:

- **Board (`code/shared/board.py`, `board/`):** Persistent message log with `@mentions`
  (individual seats and groups like `@architect`, `@worker`, `@verifiers`, `@all`),
  delivery receipts, discussions, and live guidance broadcasts.
- **Knowledge Bank (`code/shared/lemma_bank.py`, `code/shared/knowledge.py`, `lemmas/`):**
  Pull-based family store of lemmas, partial results, counterexamples, and failed
  approaches. Entries start `proposed`; only independently `verified` entries may be cited
  as facts (`[[bank:L3]]`); refuting an entry automatically demotes its dependents; proposals
  cited only by failed proofs are archived; strategy-scoped views limit anchoring.
- **Provenance ledger (`code/shared/ledger.py`, `ledger.jsonl`):** Records every call's
  author, branch, model, duration, and hashed artifacts under stable `qed:` addresses.
- **Isolated compute workspace (`code/shared/agent_workspace.py`):** Provides `python`
  inside the `pydantic_monty` sandbox (no host eval, mounts, or subprocesses) and `sql`
  against a dedicated SQLite connection (`PRAGMA trusted_schema=OFF`, explicit authorizer).
- **Subagents (`code/shared/subagents.py`):** Any working agent can fan out parallel
  bounded side tasks via `qed-subagents` without allowing recursive subagent cascades.

---

## 7. Desktop interface & human in the loop

`ui/server.py` + `ui/routes/*` (Starlette, Uvicorn, Watchdog WebSocket) serve the React 19
app in `ui/web/` (Vite, TypeScript, Motion, Sonner, offline KaTeX). The earlier Streamlit
app (`ui/app.py`) has been removed.

- **Views:**
  - **Overview & Editorial Brief Research Map (`ResearchMap.tsx`):** project stage strip,
    family constellation, and—in Hybrid mode—the Editorial Brief Research Map showing
    **Active Proof Tracks** (phase, bridge status, cycle progress bars, stall badges,
    clickable Bank `L`-IDs, collapsible Retired Tracks Graveyard), open proposals with live
    `what-if` simulation, verified backbone lemmas, and timeline playback.
  - **Routes** (Tight mode): strategy cards, step strips, step graph, lemma bank, panel.
  - **Proof:** polished, raw, and step-by-step proof viewer, `.tex` copy, proof-to-proof diff.
  - **Board (`Discuss.tsx`):** Slack-style channels separating `#general` research
    discussions, `#turn-logs` (agent turn-completion outputs), and direct/role threads.
  - **Activity & Flow:** non-blocking **Flow** visualizer, branch swimlanes, agent grid, and
    `qed:` provenance lookup.
- **Responsiveness & themes:** Skeleton loading screens (`Skeleton.tsx`) keep navigation
  smooth; Default and EVA themes share one component set; `heartbeat.json` drives live
  alive/quiet/starting/quota-wait status indicators.
- **Human controls:** Auto or HITL approvals (map, plan, switches, subprojects), editable
  live guidance (versioned in `human_help/history/` and routed without tokens via
  `route_brief`), Attention Inbox for `@human` questions and approval gates, and queued asks
  delivered automatically before proof work resumes.

---

## 8. Models, token economy & quota handling

- **Roles & tiers (`code/shared/roles.py`):** Roles resolve through `strategist`,
  `architect`, `worker`, and `librarian` tiers with per-role model and reasoning-effort
  overrides across Claude (`claude`), Codex (`codex`), and Gemini (`gemini` / `agy`).
- **Unified capability profiles (`code/kernel/invoke.py`):** Every call passes through one
  chokepoint applying `worker`, `coordinator`, or `referee` rules. Claude calls run with
  `--restricted --strict-mcp-config --disable-slash-commands`, trimming fixed per-turn
  overhead from ~48k to ~10k tokens.
- **Deterministic token economy:** Python pre-checks (`code/modes/tight/prechecks.py`)
  reject placeholders, altered statements, malformed citations, or refuted lemmas before
  spending a verifier call; incremental screens narrow targeted revisions; dynamic watcher
  effort defaults to `medium` and escalates to `high` only on refutations or urgent signals;
  slim 5-folder prompts (`prompts/README.md`) load full help on demand; `TOKEN_USAGE.md`
  tracks cache reads/writes, thinking tokens, tool turns, and estimated cost across resumes.
- **Quota limits & weekly brakes (`code/kernel/brakes.py`):** Provider usage limits trigger
  a clean wait-and-resume (or exit code `3` without writing false failures). Configured
  weekly quota reserves are enforced in the kernel—even headless—and trigger Safe Stop Now
  across the project family when reached.

---

## 9. Codebase layout & testing

`code/` contains only **3 CLI entrypoints** (`pipeline.py`, `smoke_test.py`,
`launch_guard.py`) and **6 packages**, enforcing a **strict 4-layer acyclic DAG**
(`store ← kernel ← hybrid ← ui`) verified automatically by
`code/tests/test_architecture_dag.py`:

| Location | Responsibility |
| --- | --- |
| `code/pipeline.py`, `smoke_test.py`, `launch_guard.py` | Top-level CLI entrypoints invoked by `run.sh`. |
| **Layer 0 · `code/store/`** (`jobs`, `records`, `questions`, `tracks`, `map`) | Pure on-disk Hybrid state and deterministic projections (zero model calls). |
| **Layer 1 · `code/kernel/`** (`invoke`, `brakes`, `runtime`, `codex_usage`, `providers/{claude,codex,gemini}`) | Single execution chokepoint for capability profiles, weekly quota brakes, session resume, and CLI runners. |
| **Layer 2 · `code/hybrid/`** (`loop`, `commands`, `actions`, `initiative`, `wakes`, `review`, `opening`, `mailbox`, `mail`, `events`, `method_watch`, `migrate`, `paper_reader`) | Acyclic Hybrid institution engine: Stage 0 opening, `qed` grammar, replayable actions, track-gated peer initiative, wakes, verification, arXiv/PDF reader, and Methodologist watch. |
| **`code/shared/`** (33 modules) | Cross-mode primitives shared by Hybrid, Tight, Loose, and UI (`settings`, `roles`, `prompt_text`, `locks`, `board`, `lemma_bank`, `knowledge`, `ledger`, `agent_workspace`, `agent_runner`, `model_runner`, `private_review`, `proof_writeup`, `safe_stop`, `hitl`, `dialogue`, `seminar`, `strategist_panel`, `subprojects`, `research_projects`, …). |
| **`code/modes/{tight,loose}/`** | Isolated Tight (`prover`, `strategies`, `branches`, `prechecks`, `live_branches`, `chair_actions`, `chair_control`, `hybrid_chair`, …) and Loose (`prover`, `research`) runners—never imported by `store/`, `kernel/`, or `hybrid/`. |
| **`code/tests/`** (38 files, 382 tests) | Backend unit, integration, proof-cycle, and architecture DAG tests. |
| **Layer 3 · `ui/`** (`server.py`, `routes/*`, `web/`) | Thin Starlette server assembling 6 domain route modules (`board_chat`, `progress_scan`, `projects_api`, `research`, `runs`, `snapshots`), `institution_panel.py`, `run_control.py`, and the React 19 frontend (`248` UI tests). |
| **`prompts/`** (`hybrid/`, `roles/`, `tight/`, `loose/`, `shared/`) | Five clean prompt folders loaded dynamically via `code/shared/prompt_text.py` (edits take effect on the next turn). |

### Running tests

```powershell
# Backend & architecture DAG suite (382 tests)
cd code && ..\.venv\Scripts\python.exe -m unittest discover -s tests -t . -p "test_*.py" -q

# UI & server suite (248 tests)
cd ui && ..\.venv\Scripts\python.exe -m unittest discover -p "test_*.py" -q
```

---

## Credits & inspirations

- **Upstream QED:** Created by **Chenyang An, Qihao Ye, Minghao Pan, and Jiayun Zhang**
  ([proofQED/QED](https://github.com/proofQED/QED), [paper](https://arxiv.org/abs/2604.24021)).
  Their [five expert-verified results](docs/upstream-results.md) were produced with upstream
  QED. This fork builds on their decomposition method, verification passes, and mathematical
  guidance.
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
  preventing infinite rubber-stamped renewals.
- **Steve Yegge, *Beads / Gas Town*:** Validated externalizing structured track and question
  state outside ephemeral LLM context windows and cutting human supervision tax.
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
