# Fork notes

This is a fork of [proofQED/QED](https://github.com/proofQED/QED). Upstream
remains the reference for the method; see its README and paper. The fork runs
on native Windows with Claude, Codex or Gemini CLIs. It uses less model time
through its architecture, and runs many proof routes at once. It adds a
desktop interface for steering a run.

These notes say **what the fork changes and why**. They describe the system as
it works today; older designs that were replaced are left to the git history.

Today the Harness runs a project in one of three modes, centered on **Hybrid**.
Hybrid runs a project as a self-governing research institution with explicit
anti-fixation guardrails: colleagues work in turns of `qed` commands, pull leads
from a Unified Question Queue (`Q…`), verify claims with a blind Referee (optionally
backed by executable Python `check:` scripts in an isolated sandbox), and read
papers directly (`paper` arXiv/PDF reader + `WebFetch`). Proof strategies are
governed by structured **Track Contracts** (`T…`) with explicit `A ⇒ Main Theorem`
bridges, `probe → deepen` gates, deterministic cycle budgets, `stall_count`
guardrails, and a Retired Tracks Graveyard ([ADR 0005](docs/adr/0005-track-contracts-and-anti-fixation.md)).
The Harness enforces verification, human approvals, hard spending limits, referee
independence ([ADR 0001](docs/adr/0001-harness-powers.md)), and track sampling gates.
**Tight** preserves the fixed multi-stage pipeline (strategy map, split provers,
nested subprojects, verification cascade), and **Loose** gives one Key Prover a long
session with direct tools and an independent referee.
The sections below follow [the architecture guide](docs/architecture.html)
([Spanish](docs/architecture.es.html)), with the 4-layer code layout updated in §14.

## Institutional memory

Completed decisions and closeouts enter the family Bank with scope and provenance.
Failed approaches are reported, including legacy records that used verified for visibility.
The Teacher can nominate pivotal findings. The Orchestrator can commission an independent
check of one local source. An explicit block parks only its author. See
[Hybrid recovery](docs/hybrid.html#events).

## At a glance

| Area | What the fork adds |
| --- | --- |
| [Hybrid mode](docs/guide.md#hybrid-mode) | Research institution with unified `qed` command turns, Unified Question Queue (`Q…`), living `STATE.md`, Track Contracts (`T…`) with Bridge-first / Probe-then-Deepen gates and `stall_count` caps, direct `paper` arXiv/PDF lookup, specialized deep `literature_survey`, and executable Python `check:` witness scripts inside `verify`. |
| [Methodologist](docs/guide.md#review-architecture-changes) | Tool-free Process Auditor reading zero-token `process_telemetry` (including per-track bridge/budget/stall health) on periodic/incident cadence without mathematical curation overlap. |
| Architecture | Strict 4-layer acyclic package DAG (`code/store/` ← `code/kernel/` ← `code/hybrid/` ← `ui/routes/`), isolated legacy `code/modes/{tight,loose}/`, 5 clean `prompts/` folders, and automated DAG invariant tests (`code/test_architecture_dag.py`). |
| Agent conversations | Brief a future proof assignment, ping an individual, interview named agents or convene a random POLLINATE group. |
| Running | Native Windows launchers; Safe Stop, Safe Stop Now and Immediate Stop; resumable calls on every provider; weekly quota brakes enforced in `code/kernel/` |
| Proof cycle | Strategy map before planning; split key/detail provers; targeted patches; escalation instead of improvising |
| Loose Mode | One warm frontier session with direct tools, a shared SQLite workspace and an independent referee |
| Verification | Cheap screens that can only reject; full-effort confirmation that alone can accept; Python verdict; `Monty`-sandboxed `check:` witness verification |
| Strategies | A panel of strategists; a judge that rules on routes; full coverage of the map in Auto; stagnation reviews |
| Scale | Parallel branches; nested subprojects that prove a blocking lemma as a child project |
| Memory | Slack-channel Message Board, pull-based Knowledge Bank, Unified Question Queue, Track Contracts, provenance ledger, subagents |
| People | Auto or HITL approval, live guidance, the Orchestrator's steering, an attention inbox |
| Interface | React 19 desktop harness (Starlette + modular `ui/routes/`): Editorial Brief Research Map with Track Contracts, Slack-style Board rooms, live Flow view, skeleton loading states, two themes |
| Cost | Context isolation, Python pre-checks, a literature digest, demand-driven curation deltas, slimmer 5-folder prompts |

## 1 · Overview

The interface (`ui/server.py`) creates projects, streams file changes and
controls runs. Each project is one folder that holds `problem.tex` and
everything the run writes. The pipeline is one Python process per run that
calls the model CLIs and writes into that folder. The folder is the contract
between the two: closing the browser never stops a run.

**Windows.** `start_ui.cmd` (or `start_ui.ps1`) starts the Harness on
`http://localhost:8501`; `start_eva_ui.cmd` opens it with the EVA theme.
`run_qed.ps1` runs a proof from a terminal. Runs start `run.sh` through Git
Bash. Immediate Stop kills the process tree; Safe Stop lets every call reach a
checkpoint first. All files are read and written as UTF-8 regardless of the
system code page.

## 2 · Pipeline stages and the proof writeup

`run.sh` runs a smoke test (one cheap live call per model;
`QED_SKIP_LIVE_SMOKE=1` skips it), copies guidance into the run folder and
starts `pipeline.py`:

- **Stage 0**, the literature survey, rates the difficulty and collects related
  work. It also writes a digest of at most 400 words, which the other agents
  read first.
- **Stage 1** searches for a proof in Tight, Hybrid or Loose mode.
- **Stage 1.5**, the proof writeup (`pipeline.proof_writeup`), runs on a
  verified proof. It archives the proof as `proof_verified_raw.md` and inlines
  the bank lemmas the proof cites. Then it removes the harness scaffolding,
  polishes the text into `proof_polished.md` (and `proof.tex`) and has the
  standalone verifier (`verify/verify.py`) check it. Only a passing writeup
  becomes `proof.md`, after at most one repair pass. Otherwise the raw verified
  proof stays authoritative.
- **Stage 2** summarises the search. It decides success from the proof the
  prover returned and verified, not from `proof.md` existing.

## 3 · The Tight Mode proof cycle

Each attempt pursues one strategy from the strategy map. The composer
(decomposer) writes a plan, the provers write the proof and the verifiers judge
it. On failure the regulator chooses REVISE_PROOF, REVISE_PLAN or REWRITE. The
Orchestrator controls spending on mapped runs. Plans, edits and retries remain actions
and history. The Orchestrator reviews further work on every mapped run.

- **Split provers** (`decomposition.prover_mode: split`). The Key Prover, in the
  Strategist category, proves only the plan's key steps into `key_steps.md`. It states
  exactly what it needs from the other steps. The detail prover, a worker,
  proves the routine steps and assembles the proof with the key-step blocks
  copied verbatim. Python compares the blocks (whitespace aside). A mismatch
  gets one repair pass; after that the proof goes to the regulator unverified.
  `single` keeps upstream's one prover.
- **Targeted patches** (`decomposition.patch_mode`). The regulator ends its
  decision with `Failing steps: …`. On REVISE_PROOF only those steps are
  rewritten. Failing key steps go back to the key prover and routine steps to
  the detail prover; unchanged key steps are reused.
- **Escalation instead of improvising.** A prover that finds a step false or
  unprovable posts an `escalation` on the board with its evidence. The proof
  then skips verification and the regulator judges the evidence.
- **Same failure twice.** If the regulator flags the same steps in two proofs
  in a row, the plan is revised instead of trying a third proof.
- **Best earlier attempts.** The composer sees the best earlier attempts, best
  last, with their progress and addresses (after FunSearch and AlphaEvolve).
- **Robust resume.** A `.writing` marker makes resume redo an interrupted
  proof, so a patch-mode copy of a failed proof is never verified as new. A
  `.key_done` marker skips key steps that were already finished.

## 3b · Loose Mode

Loose Mode (`prover.mode: loose`) follows Anthropic's *Unhobbling Agent
Harnesses*. Rigid choreography built for weaker models costs frontier models
time and breaks their reasoning, while tools, independent checks and budgets
still matter. So Loose Mode drops the upfront plan, the split provers and the
regulator, and keeps:

- **one persistent session** (or one per branch) with a short skill
  (`prompts/loose/loose_math.md`) and direct tools: Bash with Python, file
  editing, web search, and `qed_tool.py` (`verify`, `ask-human`, `checkpoint`,
  `db`);
- **a shared workspace**, `loose/workspace.db`, a SQLite database in WAL mode
  with starter tables (`kv`, `messages`, `notes`, `experiments`) and free SQL,
  so the session and anything it spawns can store and exchange results;
- **an independent referee**: the standalone verifier, in a fresh context,
  checks every claimed proof. Its critique goes back into the same session
  (`--resume`), up to `loose.max_verify_rounds`;
- **optional ideas**: `loose.brainstorm` runs the strategist panel once and
  writes `strategies/IDEAS.md` as read-only inspiration.

## 3c · Hybrid Mode, Track Contracts & Anti-Fixation Gates

Hybrid Mode is the primary architecture for open-ended mathematical research. Rather
than running a rigid attempt loop, it coordinates autonomous colleagues over three
lightweight on-disk primitives (`code/store/`) and a unified execution kernel
(`code/kernel/invoke.py`):

- **Unified Question Queue & Living `STATE.md` (`code/store/questions.py`).**
  Researchers add concrete leads via `propose` or `finding` (`open_question:`). The
  tool-free **Teacher** curates duplicate/settled questions (`disposition`), maintains
  a compact living `STATE.md` brief, and runs only when deterministic `curation_delta()`
  shows material Bank or queue changes.
- **Track Contracts & Anti-Fixation Gates (`code/store/tracks.py`, [ADR 0005](docs/adr/0005-track-contracts-and-anti-fixation.md)).**
  To prevent multi-agent "lemma-accumulation" drift (proving dozens of locally true
  lemmas inside a sub-model whose reduction to the main theorem is broken or untested),
  active proof approaches are tracked as structured `T…` contracts:
  - **Contract fields:** `title`, `target` (sub-theorem `A`), `bridge` (`A ⇒ Main Theorem`),
    `bridge_status` (`untested | plausible | verified | refuted`), `kill_condition`,
    `phase` (`probe | deepen | frozen | retired`), deterministic cycle budgets (default
    `probe=3`, `deepen=8`), and `stall_count` (default max `2`).
  - **Split ownership:** the Orchestrator opens, promotes, refines, pivots, or retires
    tracks (`track open`, `track verdict T1 promote|refine|pivot|retire`); the Teacher
    audits `bridge_status` (`track bridge`) and links open questions (`track assign`);
    the Methodologist audits systemic fixation from zero-token `telemetry.tracks`.
  - **Hybrid enforcement gate:** marking a bridge `refuted` auto-freezes the track;
    hitting a `probe`/`deepen` cycle budget pauses background peer sampling
    (`initiative.offer`) on that track and wakes the Orchestrator once per cycle, while
    untagged exploratory leads remain open for horizontal serendipity and Orchestrator
    can still explicitly dispatch bridge-repair investigations.
  - **Stall guardrail & Retired Graveyard:** renewing `deepen` via `refine` without new
    bridge progress increments `stall_count` and blocks `refine` at `2` consecutive
    stalled cycles (forcing `pivot` or `retire`). Retired tracks stay rendered at the top
    of `STATE.md` and in the Research Map as a Graveyard so fresh agents never resurrect
    killed approaches under minor rewordings.
- **Direct `paper` Reader vs. Deep `literature_survey` (`code/paper_reader.py`).**
  Working researchers have `WebSearch` + `WebFetch` (Claude) / `--search` (Codex) plus
  a bounded read-only `paper` command (`paper search`, `paper arxiv:ID [--find|--offset]`,
  `paper https://URL`) with SSRF guards and HTML/LaTeX/PDF extraction for targeted checks.
  `literature_survey` is specialized for context-isolated, multi-paper obstruction and
  verbatim-hypothesis audits (`[OPENED]` vs. `[UNVERIFIED LEAD]`) during `probe` or `pivot`.
- **Executable Python Witness Checks inside `verify` (`code/hybrid/review.py`).**
  `verify` accepts an optional `check:` Python script alongside `statement:` and `proof:`.
  The Harness runs `check:` in the isolated `Monty` sandbox (`code/agent_workspace.py`)
  *before* calling the blind Referee: failing assertions return `UNRESOLVED` immediately
  (zero Referee tokens), while passing scripts attach the Harness-certified script and
  stdout to the Referee packet so the Referee audits specification fidelity rather than
  eyeballing finite graphs or combinatorial tables in prose.

## 4 · Verification

Verification is where the tokens go and where nothing may slip, so it is staged
(`decomposition.verification_cascade`):

1. **Screens.** Structural, then detailed, at a lower effort. A screen can only
   reject, and only for a definite, located defect; doubts are passed on. A
   rejecting screen report is also saved under the canonical report name, so
   the regulator, the provers, resume and the UI work unchanged.
2. **Confirmation.** A proof that survives both screens is verified again,
   independently, at full effort. Only this can accept a proof.
   `confirm_passes` asks for several independent clean passes (default 1).
3. **Escalated confirmation.** A verifier that cannot follow a step, as opposed
   to finding it wrong, posts `cannot_follow`. The pass then re-runs once at
   `escalate_tier`, unless that tier is the model and effort it already uses.

How verifiers report (after Huang and Yang's IMO 2025 pipeline):

- Each finding is a **Critical Error** or a **Justification Gap**, with
  location, evidence and the smallest repair. After a gap the verifier assumes
  the claim and keeps checking, so one gap does not hide later errors.
- Provers answer each finding with **FIXED** or an argued **DISAGREE**; the
  verifier rules each disagreement **Upheld** or **Withdrawn**.
- Provers never bluff: they mark what they cannot prove with `PARTIAL:` or
  `GAP:`.

**The verdict is read in Python.** A proof passes only when the last
`Overall Verdict` line says PASS and every row of the report's summary table
says PASS. An empty report, a template line or a report with no verdict never
passes.

**Pitfalls.** The strategy map and every strategy judgment add
problem-specific traps to `strategies/pitfalls.md`, which every verifier gets
as a checklist.

## 5 · The strategist panel and route choice

**The strategy map.** Before the first plan the strategist maps the distinct
routes to the theorem (`strategies/strategies.yaml`, rendered as
`STRATEGIES.md`). It lists families of approach, each viable or dismissed with
a reason. Each strategy has a core idea, outline, main obstacle, prior art,
kill criteria, promise and cost. The map also marks strategies known to fail
and ranks the rest for diversity. The strategist surveys and does not prove: it
gets `prompts/shared/strategy.md` rather than the provers' manual, and saves the
map in small steps (`complete: false` until it is done).

**The panel** (`decomposition.strategist.count`, default 3, 1 to 5). The
strategists write independent proposals from different lenses in parallel.
Each then critiques the others' proposals once: shared assumptions, pitfalls,
sharper kill criteria, hybrid routes. The **Orchestrator** synthesises the map, with
`proposed_by`, `endorsements` and `dissent`, plus `pitfalls.md` and a one-page
`IDEAS.md`. Seats may use different models. A round (MAP, EXPAND, REFRAME)
stays pending until the map is complete and valid. An interrupted round
resumes and reuses the saved proposals and critiques.

**Residency.** Working agents can save partial results and failed tests in fenced
`qed-finding` notes. Teacher queries include these provisional records. The Routes view
lists recent findings, dependencies and debriefs. Independent verdicts remain separate.
Teacher, Python and SQL requests have no per-assignment count limit. When a child
closes, its parent Teacher summarizes the evidence across attempts for both Orchestrators.
The Knowledge Bank keeps the briefing as advice. A stopped parent handles it on Continue.

**Focused research.** Exploration stays with the existing agents. A private
`@adversarial` search can challenge a claim before a proof exists. It shares the
`@verifier` request and resume path, without changing lemma status. The Orchestrator can
commission a [family seminar](docs/research-design.md#family-seminar) at a stall or on a saved 10% draw. Both modes
default on. A seminar requires a specific question and HITL approval when applicable.
Provers from unsuccessful lines present first. Short independent talks precede optional
questions and a single shared Coffee. The Orchestrator summarizes. N contributors need up to 3N + 1 calls.

**Research allocation.** Every mapped Tight project uses periodic Orchestrator reviews and honors configured weekly reserves. The Cartographer
records dependencies with confidence and the Teacher searches attached projects.
The Connector retains the saved `lightbulb` flag. Bounded Loose work requires explicit
permission per project, with a second opt-in for competition. See
[Research decisions](docs/research-design.md) and [chapter 11](docs/architecture-map.svg#part11).

**Which route comes next.** Connector defaults on. Rotate viable routes across
families.
The private monitor compares a saved result with other judged gaps. A concrete
match goes to the Orchestrator for dismissal, bookmarking, investigation or return.
Only the receiving route gets the lead. A switch goes through the ordinary
steering path and HITL approval. After judgment the Orchestrator considers paused
attempts on that branch before another assignment. It can resume a saved step
without charging a plan or defer with a reason. Turning off Connector in Run
limits stops new alerts and preserves the Orchestrator checkpoints.

**Before adding routes.** REFRAME and EXPAND can both add routes. First the
Orchestrator reviews gaps and saved leads. Reusing a route needs a new mechanism
and a test within budget. Explicit panel requests still proceed. A pending
panel resumes its previous round.

**Planning and proof ownership.** Hybrid compares the live Tight checkpoint with
research detours on every decision. It can request the native REFRAME on return.
Strategists challenge mechanisms. The Decomposer separately audits the implication
to the original theorem. Any agent can use [DECOMPOSE or STRATEGIZE](docs/guide.md#on-demand-planning)
for private advice. See [chapter 15](docs/architecture-map.svg#part15).

**Independent checks.** Any agent can use [the on-demand protocol](docs/guide.md#on-demand-verifier).
A fresh Detailed Verifier sees the claim, evidence and verified dependencies.
Private replies resume the original assignment. Rejected proofs and the
Judge’s partial results can also supply independently verifiable lemmas.
See the [full flowchart](docs/architecture-map.svg) and [research decisions](docs/research-design.md).

**Knowledge Bank.** Routes and the Teacher share a searchable view of attached projects.
Local lemma stores retain verification, dependencies and citations. Each family record identifies
its source. The Orchestrator can relay Brief guidance through the Board without waking an agent.
Activity lists concurrent assignments, including bounded Loose work and each SEMINAR turn.

**The strategy judge.** When an attempt ends without a proof, the judge rules
on the strategy, not the attempt:

- **REFUTED**: a needed claim is false, or the argument is circular;
- **BLOCKED**: a theorem-strength lemma is missing (the Orchestrator may delegate it,
  see §6b);
- **VIABLE**: an execution or plan failure.

It also records the strongest established result and the exact gap. It grades
the gap by what is known, from 1 (a stated local repair) to 6 (a false claim
with a counterexample). A VIABLE judgment keeps the strategy available. The Orchestrator reviews whether to invest further.

- **EXPAND.** When no eligible strategy remains, the strategist adds new ones.
  It justifies each against the closest existing one (`differs_from`) and may
  reopen blocked strategies with a new mechanism (`reopen`).
- **Exhaustion pauses, it does not fail.** When no eligible routes remain the run
  writes `strategies/EXHAUSTION_REPORT.md`, with the strongest result and exact
  gap per strategy. It then asks @human on the board and waits; Continue adds
  strategies or another EXPAND.
- **Stagnation review (REFRAME).** When `stagnation_after` (default 3) judged
  attempts since the last review made no progress over the best result before
  them, the whole panel regroups: the strategists name the assumptions the
  failed routes share and add strategies that drop them. Reviews repeat every
  `stagnation_after` failed attempts; `max_reframes` caps them per run (0, the
  default, means no limit), and `stagnation_after: 0` turns them off.

**Steering.** The Orchestrator can switch a branch to another strategy, or abandon
one, on an operator's request or for decisive new evidence
(`code/chair_actions.py`). It acts with one `qed-strategy` block per answer.

**Operator controls** (`code/chair_control.py`). When the operator asks the Orchestrator on
the Board, it may also answer with one `qed-control` block: convene the panel
(REFRAME or EXPAND, outside caps and the stagnation count), move a branch to
another step of its attempt (`revise_plan`, `new_plan`, `prove`, `verify`),
change a whitelisted setting, or grant plans. Only operator chats offer the
block. Rounds and jumps wait in `strategies/status.json` until the branch's next
checkpoint, where a jump restarts the line at the requested point, as a switch
does. Settings go through the settings screen's save path, and the review
settings join the plan limits in the live overlay.
The switch is checked again at the branch's next checkpoint. In Auto it applies
there with no human step; in HITL it waits for approval of that decision. A
switch parks the current work and reserves the target so other branches cannot
take it, and switching back restores the parked checkpoint. Granting N extra
plans adds N to what the strategy may already use. Abandoning keeps the files
and retires the route without calling it refuted.

**The brief.** The strategist reads `human_help/strategist_brief.md`, with any
attached files, together with the problem. A Python router
(`decomposition.strategist.route_brief`) moves explicitly tagged prover
guidance and verifier rules out of the brief into their guidance files. It
uses no tokens, keeps each version in `human_help/history/`, and runs before
each strategist call and each new attempt.

## 6 · Parallel branches

With `decomposition.parallel.branches > 1` several proof lines run at once,
each on its own strategy. There is no upper limit.

- Attempt numbers stay global, so folders, the bank, strategy assignment and
  resume work unchanged. A branch is the ordered list of attempts it owns
  (`decomposition/branches.json`).
- Plan history follows the strategy. Board cursors follow the branch (`@key_prover@b2`).
- `max_concurrent_agents` caps simultaneous calls across branches.
- The first verified proof stops the others and kills their running calls.
- A usage limit on one branch stops them all, resumably. Any other branch crash
  stops the run, rather than letting it end as a false "no proof".
- **Sharing between strategies.** Broader exchange requires explicit
  `decomposition.parallel.cross_pollinate: true` and a judged result and gap on
  both routes. A legacy timer alone does not enable it. The default Connector
  monitor sends only targeted leads approved by the Orchestrator.
- Branch count, panel size and the strategy limits are live settings: the
  runner rereads them at decision boundaries.

## 6b · Nested subprojects

A branch can hand a blocking lemma to a child project and wait for its proof
(`decomposition.subprojects.enabled`).

- **Authority.** Only the Orchestrator (`@strategist`) can request a child. The latest
  judgment must say BLOCKED, with a theorem-strength gap (level 5), dominant
  dependence and no other major gaps. QED checks that the plan connects the
  step to the goal. The Orchestrator separately explains the reduction, the routine
  work that remains and why cheaper repairs failed. Unclear cases stay blocked
  for later while the branch moves on.
- **Approval.** HITL approves every launch. Auto asks before repeated or
  concurrent work, after three automatic launches in a project, or beyond three
  generations. There is no fixed depth limit. QED rejects a statement that an
  ancestor already has.
- **Historical blockers.** Send `/subproject ST1 STEP8` to the Orchestrator with
  *Send message*. A stopped project queues it until Continue. It works after the branch moved
  on; *Revisit* puts the earlier strategy first at the next free assignment.
- **Slots.** A child uses its parent branch's strategy slot. An active parent
  call finishes before the child starts, nested children take turns in that
  slot, and other branches keep working. A waiting branch frees its model slot.
- **Inheritance and results.** The child gets the exact theorem, the Orchestrator's
  brief, the original plan and the judge's evidence. It also inherits the
  parent's panel, seat models and efforts. A verified result
  (`subproject_result.json`) returns one level at a time; each parent checks it
  and still verifies its own theorem.
- **Exhaustion.** Partial results and gaps go to the parent Orchestrator. Genuine
  exhaustion in Auto releases the slot with the lemma unproved. HITL on either
  side waits for the operator. A parent can retry an unproved child.
- **Counterexamples.** A child agent posts evidence tagged `parent-refutation`.
  The child Orchestrator checks that it defeats a necessary part of the parent route.
  A confirmed refutation stops the child subtree safely; the parent's matching
  strategy is then marked failed.

### Which project controls Stop

| Action | Effect |
| --- | --- |
| Stop a child | QED warns that the waiting branch will retry the same strategy without the lemma, and tells the parent Orchestrator once the child stops. |
| Stop an intermediate project | Its descendants stop too; siblings continue. |
| Stop a parent | Immediate Stop interrupts the tree. Safe Stop lets active calls checkpoint; descendants inherit the stop. |
| Abort Safe Stop | Only the project that controls the group can abort, until the first committed checkpoint. Cancelling Safe Stop Now sends CONTINUE to the affected Boards and replaces outstanding wrap-up messages. A later parent Safe Stop takes over a child's pending one. |
| Waiting | A live parent whose slots are all delegated waits and resumes when a child releases one. |
| Release child | Archives an idle child and frees its parent slot. |

**Parent ownership.** While a child runs, each ancestor must be live and reserve
the matching slot. Losing an ancestor stops the subtree. A direct child stop frees
its slot. The parent can restore a still-valid delegation from the saved checkpoint,
or queue it for Continue. From any child, Safe Stop entire project tree keeps the
family together.

**Recovery.** Continue on a stopped parent restores the attached projects that
shared its Safe Stop, each from its saved branch cursor. A crashed branch asks
its siblings to checkpoint, and an unexpected exit requests Safe Stop across
the tree. Stop active descendants before deleting or rewinding a
project. A rewind detaches requests from discarded attempts, and QED rejects
damaged results and proofs of a statement that has since changed.

## 7 · Shared memory

Agents share no conversation: every call is isolated. What they share lives in
files and is pulled when needed, not pasted into every prompt.

- **The board** (`code/board.py`, `board/`). A message log where agents, the
  orchestrator and people post and `@mention` each other. Groups include
  `@architect`, `@worker`, `@verifiers` and `@all`. Each agent gets the
  messages addressed to it at its next call. The orchestrator posts an event
  for every agent call.
- **The lemma bank** (`code/lemma_bank.py`, `lemmas/`). Provers add results of
  independent interest, at most two per call. Entries are lemmas, partial
  results, counterexamples or failed approaches, and may declare dependencies.
  The default rules limit anchoring.
  - Agents can read a filtered snapshot under `lemmas/views/` or use
    `lemma_bank.py ask` or `search` with their attempt number. The complete
    `lemmas/LEMMAS.md` remains available for human review.
  - Each role gets up to ten new entries per prompt for its current strategy.
    Moving to another branch preserves that history. Older branch-only
    histories may repeat a notice once when upgraded.
  - Citation checks use the same strategy filter. `hide_on_rewrite` only
    controls visibility when there is no strategy map.
  - entries start `proposed`; the full detailed verifier rules them VERIFIED or
    REFUTED, and only verified entries may be cited as facts (`[[bank:L3]]`);
  - refuting an entry demotes the verified entries that depend on it;
  - a proposal cited only by failed proofs (two by default) is archived.
- **The provenance ledger** (`code/ledger.py`, `ledger.jsonl`). Every agent
  call records its author, branch, model, duration and every artifact it
  created or changed, each with a content hash and a stable address
  (`qed:a3/r1/p2/proof.md`, `qed:bank/L5`, `qed:board/57`).
  `ledger.py <dir> who|resolve|list` answers questions about them.

## 8 · Roles, tiers and models

Each role can name a tier that supplies its model and effort; the role's own
keys win. The interface's model wheel edits the tiers and, with a panel, each
strategist seat.

| Tier | Agents |
| --- | --- |
| strategist | the strategist seats, Key Prover, strategy judge and Loose prover |
| architect | decomposer, regulator; also the single prover, the verifiers and the writeup |
| worker | detail prover |
| librarian | literature survey and proof summary |

The model's prefix picks the provider (`claude-`, `gemini-`, `gpt-`), and the
effort is translated for each CLI: Claude (`claude`), Gemini (`agy`) and GPT
(`codex`).

**Context isolation.** Every Claude call skips the user's MCP servers, plugins,
skills and settings, and exposes only the tools an agent needs. This cuts the
fixed context each turn rereads from about 48k to about 10k tokens.

**Every call resumes.** A call cut short by a limit, a crash or a Stop resumes
its session the next time the same call starts, so finished turns are not paid
for twice:

- **Claude**: the session id is chosen up front (`--session-id`) and resumed
  with `--resume`.
- **Codex**: the `thread_id` is noted as soon as the stream shows it and resumed
  with `codex exec … resume <id>`.
- **Gemini**: the run finds the session holding this call's prompt in the CLI's
  chat files and resumes it. `agy` has no resume.
- **No session found**: the call reruns, told to build on the files already
  written.

**Subagents.** Any agent, in either mode and on any provider, can hand
independent side tasks to subagents. It ends its answer with a `qed-subagents`
block of up to `subagents.max_per_call` tasks. The harness runs them in
parallel on the caller's model (or `subagents.tier`) and records each in
`subagents/`. It then asks the agent again with the results; that second answer
is the one used. Subagents cannot summon subagents, and a failed one never
fails its caller. The Overview lens lists them, and `subagents.enabled: false`
turns the feature off.

## 9 · Human in the loop

- **Auto or HITL** (`decomposition.hitl`). HITL can pause after the map and
  after a plan, and approves Orchestrator switches and every subproject. Switching to
  Auto keeps pending decisions.
- **Live guidance.** The brief, prover guidance and verifier rules are editable
  during a run. A saved change applies from each agent's next call, is
  announced on the board to the agents it concerns, and is kept in
  `human_help/history/`.
- **Attention inbox.** Unanswered @human questions, approval gates, exhaustion
  pauses and quota notices collect in the header with inline replies.
- **Live messages.** Both composers route role mentions to all active members in
  the project and assignment mentions to the named agent. If the target is idle,
  one Board reply starts. Follow-ups reach that reply's inbox. *Brief for Run*
  saves guidance without a model call. Inbox delivery does not confirm reading.
- **Asking agents.** A stopped project queues addressed messages and Board posts
  in `board/queued_asks.json`. Every launch, including automatic retries, waits
  for delivery before smoke tests and proof work. Direct questions wait for a
  reply. Board-only messages keep their original recipients and reply links.
- **Checkpoint forking.** Any recorded checkpoint can be forked into a sibling
  project without touching the original.

## 10 · The desktop interface

`ui/server.py` + `ui/routes/*` (Starlette, Uvicorn, and a Watchdog WebSocket) serve the
React 19 app built from `ui/web/` (Vite, TypeScript, Motion, Sonner, offline KaTeX).
The legacy Streamlit interface (`ui/app.py`) has been removed.

- **Hybrid-first views:**
  - **Overview & Editorial Brief Research Map** (`ResearchMap.tsx`): replaces the old
    strategy-map view in Hybrid mode with a proof readiness brief, **Active Proof Tracks**
    contract cards (phase/bridge/stall pills, cycle progress bar, clickable Bank `L`-IDs,
    collapsible **Retired Tracks / Graveyard**), open bottlenecks with live `what-if`
    simulation, verified backbone lemmas, and timeline playback.
  - **Slack-style Board** (`Discuss.tsx`): channelized rooms separating `#general`
    research discussions, `#turn-logs` (agent turn completion reports), and direct/role
    threads without flooding the main board.
  - **Proof** (polished, raw, and step-by-step proof, `.tex` copy, proof-to-proof diff)
    and **Activity / Flow** (optimized non-blocking Flow visualizer, branch swimlanes,
    agent grid, `qed:` lookup).
  - **Routes** remains visible in Tight mode and is hidden in Hybrid mode where Research
    Map supersedes it.
- **Skeleton loading screens** (`Skeleton.tsx`) keep view switches responsive instead of
  freezing during snapshots.
- **The composer dock** holds the theorem and brief, `@` recipient picker, model/effort
  and mode chips (Hybrid / Tight / Loose, Auto / HITL), and Start / Continue / Stop.
- **Two themes**, Default and EVA, share one set of views.
- **Liveness.** The pipeline writes `heartbeat.json` every 5 s and around every agent
  call; the header shows alive, quiet, starting, or quota-wait status.

## 11 · Files on disk

The architecture guide has the full tree. The fork adds, inside each run folder:
`project.yaml` and `project_config.yaml` (the project's name and settings),
`human_help/` (brief, attachments, guidance, history), `strategies/` (map,
panel, judgments, pitfalls, status), `decomposition/status.json` and
`STATUS.md` (the line's state), `branches.json`, `board/`, `lemmas/`,
`ledger.jsonl`, `subagents/`, `subprojects/`, `loose/`,
`TOKEN_USAGE.md`, `heartbeat.json` and the writeup files of §2.

## 12 · Token economy

All of these are deterministic, on by default and switchable
(`decomposition.economy` and related settings):

- **Context isolation** on every Claude call (§8).
- **Pre-checks** (`code/prechecks.py`). Before any verifier, Python rejects
  certain defects: the problem not restated or clearly altered, placeholders,
  malformed `<cite>` tags, missing key steps (or missing steps with no declared
  deviation), and nonexistent or refuted bank lemmas. The rejection becomes a
  targeted REVISE_PROOF with no regulator call. A proof that declares an
  `## Outcome` goes to the regulator instead. The checks are conservative,
  because a false rejection costs a proof attempt.
- **Incremental screens.** On a targeted revision the screens are told which
  sections changed and which steps depend on them. The full-effort
  confirmation still checks everything.
- **The literature digest** (§2), the pull-based bank (§7) and the Python
  verdict (§4).
- **Slim prompts.** The Tight prompts were cut by about 80%, removing shouting,
  caution boosters, unparsed rituals, and the proof-writing manual for agents
  that do not prove.
- **Capabilities on request.** Every Tight and Loose working call used to carry
  about 10,000 characters describing everything an agent *could* do (Residency,
  records, Knowledge Bank, messages, planning, checks, tools, the role list).
  Each call now gets one line per capability that applies to it, naming the
  block and its fields (`prompts/shared/index.md`). The full rules and examples
  come back on request with a `qed-help` block. Calls without tools keep the
  full text. A Key Prover prompt went from about 15k to 5k characters.
- **Requests without extra turns.** Every working call in every mode has a live
  mailbox (`code/qed_mailbox.py`). The agent writes a `qed` command to
  `requests/NAME.qed` in its turn folder and reads the answer in `inbox.json`
  while it keeps working; slow checks answer when ready. A calculation, rule
  lookup or Teacher question used to cost a whole provider call. It works
  without a shell, since every provider can write and read files.
- **One command language and four records.** Tight, Loose and Hybrid agents
  all use Hybrid's `qed` verbs, and record work the same way: `finding`
  (a claim; with `proof:` it is proposed to the Bank, and only `verify` makes
  it verified), `checkpoint`, `note` and `observe`. Proposals are `start
  investigation` and `start project`. The referee is `verify --draft FILE`.
  The `qed_tool.py` and `lemma_bank.py` command lines are gone.
- **Prompts lead with the question.** A Tight or Loose prompt starts with the
  task and ends with reference; a Hybrid turn names who asked, labels its
  material without internal IDs, and says where the reply goes. Later turns
  of a provider session skip blocks that are unchanged since the last turn.
- **Rules that apply now.** The Tight Orchestrator is told once that it
  decides the run's next step (no reviewer language). Experiment and
  investigation order rules appear only when something can be commissioned or
  funded; otherwise it can ask for them with `qed-help`. The Hybrid
  Orchestrator opens each sitting with one line per new result, waiting
  question and @human message since its last sitting.
- **Call names say who and what.** Colleague turns are `turn_<role>_<n>`,
  funded investigations `investigation_<role>_<id>_<n>`; the mode is shown
  from the run. Older `hybrid_` names are still read.
- **Loose Mode** skips planning, split provers and regulator calls entirely.
- **Measurement.** `TOKEN_USAGE.md` records cache reads and writes, thinking
  tokens, tool turns, web searches and estimated cost per agent, across
  resumes.

## 13 · Running out of usage mid-run

A usage limit, quota or credit is not a passing error, so it is handled apart
from ordinary errors, which retry after 30, 60 and 120 s.

- **Detection** (`model_runner.is_usage_limit`) reads the CLI's words ("usage
  limit", "quota", "credit balance", "resets 5pm"…). A plain rate limit or 429
  is retried as usual.
- **Wait, then resume** (`usage_limit.on_limit: wait`, the default). The call
  sleeps until the reset the provider names, plus 90 s, or probes every
  `probe_minutes`, then resumes its saved session. While it waits the UI says
  "Waiting for quota" with the time it resumes.
- **Clean stop.** A reset beyond `max_wait_hours` (24 by default), or
  `on_limit: stop`, ends the run cleanly. The run skips Stage 2 and exits with
  code 3. It sets the status to `USAGE_LIMIT`, posts a board note and saves the
  provider's message in `usage_limit.json`. Continue resumes from the finished
  work and clears the note.
- **Nothing false is stored.** The error is raised before any result is
  written. No map is marked unusable, no judgment or proof is recorded, and the
  brief is not marked routed.

## 14 · Code layout

The codebase is organized into a **strict 4-layer acyclic DAG** (`store ← kernel ← hybrid ← ui`)
with isolated legacy modes and thin top-level compatibility shims. Every layer boundary
and acyclicity invariant is verified automatically by `code/test_architecture_dag.py`.

| Layer / Module | Owns |
| --- | --- |
| **Layer 0 · `code/store/`** (`jobs.py`, `records.py`, `questions.py`, `tracks.py`, `map.py`) | Pure on-disk state with zero model calls: locked `research/hybrid/` jobs & receipts, evidence records, Unified Question Queue + living `STATE.md` + `process_telemetry`, Track Contracts & stall/checkpoint projections, and read-only Research Map topology & frame playback. |
| **Layer 1 · `code/kernel/`** (`invoke.py`, `brakes.py`, `runtime.py`, `providers/{claude,codex,gemini}.py`) | Single execution chokepoint for capability profiles (`worker`, `coordinator`, `referee`), weekly quota brakes, session scoping/resume, usage accounting, and provider CLI runners (`code/model_runner.py` stays a thin facade). |
| **Layer 2 · `code/hybrid/`** (`loop.py`, `commands.py`, `actions.py`, `initiative.py`, `wakes.py`, `review.py`, `opening.py`, `mailbox.py`, `mail.py`, `events.py`, `method_watch.py`) | Strictly acyclic Hybrid engine: Stage 0 opening, `qed` grammar & prompt assembly, replayable action execution, track-gated peer initiative, demand-driven wakes & curation, blind Referee + executable `check:` verification, live turn mailbox, and Methodologist incident/periodic watch. |
| **Tools · `code/agent_workspace.py`, `code/paper_reader.py`** | `Monty`-sandboxed Python (`compute`, `run_check`), authorized SQLite workspace, and bounded SSRF-safe arXiv/PDF reader (`paper`). |
| **Legacy · `code/modes/{tight,loose}/`** | Isolated Tight (`decomposition_prover`, `strategies`, `branches`, `hybrid_chair`, `investigations`, `pipeline_advice`) and Loose (`loose_prover`, `loose_research`) runners—never imported by `store/`, `kernel/`, or `hybrid/`. |
| **Layer 3 · `ui/server.py`, `ui/routes/*`, `ui/web/`** | Thin Starlette app assembling 6 domain route modules (`board_chat`, `progress_scan`, `projects_api`, `research`, `runs`, `snapshots`), `institution_panel.py`, `run_control.py`, and the React 19 desktop frontend. |
| **Prompts · `prompts/`** | Five clean folders (`hybrid/`, `roles/`, `tight/`, `loose/`, `shared/`) loaded dynamically by `code/prompt_text.py` (see `prompts/README.md`). |
| **Core shared seams** | `code/settings.py` (single config/overlay reader), `code/roles.py` (tier/model/effort resolution), `code/agent_runner.py` (scriptable call seam), `code/locks.py` (run-folder file locks), `code/lemma_bank.py`, `code/board.py`, `code/ledger.py`. |

**Tests** are `unittest` files in `code/` (`381` tests including `test_architecture_dag.py`,
`test_tracks.py`, `test_paper_and_verify_check.py`, `test_proof_cycle.py`) and `ui/` (`248`
tests), run with `.venv\Scripts\python.exe -m unittest discover -p "test_*.py"`.

## Research network

The [shared runtime](docs/research-network.md) adds independent opening readings,
local specialties, a Messenger, personal subscriptions and conditional arguments.
Existing families can be previewed and migrated from the Research Map.

## Credits

- Anthropic's [Multi-agent governance](https://www.anthropic.com/research/multi-agent-governance)
  informed how QED handles duplicate effort, independent evidence and optional coordination.

QED itself is the work of **Chenyang An, Qihao Ye, Minghao Pan and Jiayun Zhang**
([proofQED/QED](https://github.com/proofQED/QED), [paper](https://arxiv.org/abs/2604.24021)).
This fork keeps their method and builds on their code: the literature survey, the
decomposition and its provers, the Regulator, the structural and detailed verification
passes, the mathematical guidance, the standalone verifier and the problem format. Their five
[expert-verified results](docs/upstream-results.md) were produced with upstream QED.

The fork also borrows from published work:

- **OpenAI, [prompt used for "A Proof of the Cycle Double Cover
  Conjecture"](https://cdn.openai.com/pdf/04d1d1e4-bc75-476a-97cf-49055cd98d31/cdc_prompt.pdf)**: the architecture is loosely based on it. Its search
  heuristics map onto the fork's structure: a diverse portfolio of approaches
  developed independently before ideas are shared (the strategist panel), an
  explicit registry of approach families (the strategy map), routes stalled at
  a theorem-strength lemma marked blocked and reopened only with a new
  mechanism, several incompatible routes kept alive at once (parallel
  branches), adversarial checking of every candidate proof (the verification
  cascade), and a root agent that synthesises, challenges and redirects (the
  Orchestrator).

- **Barry Zhang, Tianyi Peng, Elle Najt, Keller Scholl and Lance Martin,
  [*Safely scaling multi-agent teams with Claude Fable 5.2*](https://claude.dev/blog/safely-scaling-multi-agent-teams-with-fable-5-2/)**
  (claude.dev, November 2026): inspired the architecture. A lead agent directs
  many helpers that share one database and a message board (the Orchestrator,
  its agents, the Knowledge Bank and the Board), long runs stay inside layered
  controls (quota brakes, Safe Stop, approval gates), and agents are pushed not
  to give up on hard problems too early (the Teacher's challenge to a proposed
  pause).

- **The Anthropic Institute (Zhengdong Wang, with Marina Favaro and Jack Clark),
  [*Evidence from scaling agents at Anthropic*](https://www.anthropic.com/institute/scaling-agents)**
  (December 2026): inspired the architecture. Larger agent teams reach a result
  faster for little extra compute, which backs running several routes and
  branches in parallel rather than one at a time.

- **Lance Martin, [*Unhobbling agent harnesses*](https://claude.dev/blog/unhobbling-agent-harnesses/)**
  (claude.dev, December 2026): guides the Hybrid redesign
  (`docs/hybrid-institution.md`). Harness structure that decides for capable
  models should go (the pause ladder was removed), hard limits stay as
  backstops, roles should not be fixed by the program, and checks belong on
  finished work against clear criteria. QED does not show agents quota or
  token meters: its brakes measure shared provider quota, which project token
  counts cannot report reliably (ADR 0003).

- **Simon Patole, [Agent Flow](https://github.com/patoles/agent-flow)** (Apache-2.0): the Activity
  **Flow** view is a copy of its web visualizer, adapted to QED, in
  `ui/web/src/vendor/agent-flow` with its license, trademark notice and a list
  of the changes (`QED-CHANGES.md`). The view is called Flow, not Agent Flow, as
  its trademark notice asks.

- **Huang and Yang**, IMO 2025 pipeline (arXiv 2507.15855): classified findings,
  the FIXED/DISAGREE dialogue, no bluffing, several clean confirmation passes.
- **FunSearch and AlphaEvolve**: showing the best earlier attempts to the
  composer.
- **Station**: the stagnation review.
- **Stemma**: the provenance ledger.
- **Anthropic, *How we built our multi-agent research system*, *Effective harnesses
  for long-running agents*, *Harness design for long-running application development*,
  and *Building a C compiler with a team of parallel Claudes***: informed QED's
  structured sprint/track contracts, Probe-then-Deepen effort scaling, isolated
  context windows for deep literature surveys, and guarding against Goodharting local
  verifiers.
- **Microsoft Research, *Magentic-One***: inspired the per-track `stall_count`
  guardrail that prevents infinite rubber-stamped renewals and forces an outer-loop
  pivot or retirement.
- **Steve Yegge, *Beads / Gas Town***: validated externalizing structured track and
  question state outside ephemeral LLM context windows and minimizing human supervision
  tax via contract cards.
- **SAIR Foundation, *Open Math Harness (Nucleus)***: inspired attaching deterministic,
  machine-checkable verification artifacts (`check:` Python witness scripts in `verify`)
  alongside prose proofs.
- **Anthropic, *Unhobbling Agent Harnesses***: Loose Mode and the prompt
  slimming.

### Research ownership and stop behavior

[Chapter 13](docs/architecture-map.svg#part13) shows how an agent's question becomes a reviewed investigation. The [design](docs/research-design.md#research-ownership) covers durable ownership, authority, the family graph, branch execution and promotion. See [the guide](docs/guide.md#three-ways-to-stop) for Safe Stop Now, the cooperative wrap-up option used by quota brakes.

## Research projects and the Key Prover

The Key Prover now leads Loose sessions as well as conceptual proof assignments. A single
picker controls it. Legacy call names and Board aliases keep old histories readable.
Research proposals share the existing subproject reservation and stop protocol. Separate
records for paused work preserve negative findings, ownership and reactivation criteria.
Custom assignments can keep one role's model and tools while changing the mathematical
specialty. See [the guide](docs/guide.md#research-questions-and-ownership) and
[the execution diagram](docs/architecture-map.svg#part14).


## Hybrid institution · December 2026

The Hybrid runner uses event-driven sittings and a shared family call limit. Every public colleague can start research in Auto. Human reviewers can make independent decisions on several revisions and join the Board as a researcher. The Teacher consolidates results, while Strategists can question the framing. The old numbered decision loop is gone: a run from before the engine is upgraded once on Continue, keeping a proof accepted under its journal and retiring unfinished old actions with a note. Board delivery has one receipt per message and recipient. See the [notebook](docs/hybrid-institution.md), [diagram](docs/hybrid-map.svg) and [operator guide](docs/guide.md#hybrid-mode).
