# Fork notes

This fork of [proofQED/QED](https://github.com/proofQED/QED) adapts the
pipeline to run on Claude (subscription) on native Windows and cuts token
usage through architecture. Upstream remains the reference for the method;
see its README and paper.

## Changes

**Windows.** The UI writes each run's config to `ui_run_config.yaml`,
launches `run.sh` with Git Bash and uses `taskkill` for Immediate Stop.
Safe Stop lets workers finish at checkpoints. Launchers: `start_ui.ps1` (UI) and `run_qed.ps1` (terminal).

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

**Orchestrator and workers** (`tiers:`, `decomposition.prover_mode: split`).
Roles can name a tier (`architect` or `worker`) that supplies their model and
effort. In split mode the architect (`key_prover`) proves only the plan's key
steps, into `key_steps.md`, and states exactly what it needs from the other
steps. The worker (`detail_prover`) proves the routine steps and assembles the
proof, inserting the key-step blocks verbatim. A Python check compares the
blocks (whitespace aside); if they differ the worker gets one repair pass,
then the proof goes to the regulator without verification. Decomposer and
regulator run at the architect tier.

**Targeted patches** (`decomposition.patch_mode`). The regulator now ends its
decision with `Failing steps: ...`. On REVISE_PROOF the previous proof is
copied and only those steps are rewritten: failing key steps go back to the
architect, routine steps to the worker; unchanged key steps are reused.

**Agent board** (`code/board.py`, `<output>/board/`). A shared message log
(`board.jsonl`, rendered as `BOARD.md`) where agents, the orchestrator and the
user post and `@mention` each other (groups: `@architect`, `@worker`,
`@verifiers`, `@all`; `@manager` is the orchestrator). Agents post from Bash
with `python code/board.py post ...`; each agent receives the messages
addressed to it at its next call. The orchestrator posts an event for every
agent call. The UI has an Agent Board section to follow it and post as
`@human`.

**Escalation ("I need to talk to the manager").** A prover that finds a step
false or unprovable posts an `escalation` with evidence (counterexample or
exact obstruction) instead of improvising; the proof then skips verification
and the regulator judges the evidence. A confirmation verifier that cannot
follow a step (as opposed to finding it wrong) posts `cannot_follow`; the pass
is re-run once at `verification_cascade.escalate_tier`, unless that tier is
the same model and effort the verifier already uses.

**Lemma bank** (`code/lemma_bank.py`, `<output>/lemmas/`,
`decomposition.lemma_bank`). Provers can add intermediate results of
independent interest (at most two per call), marked `general` or `strategy`.
It is built to avoid rereading and anchoring:
- *Pull, not push.* The bank is never pasted into prompts. Agents search it
  from Bash when a step needs it. An empty bank adds no prompt text, except
  the "you may add" note for provers.
- *Only what is new.* Each agent is told which lemmas appeared since its
  last call.
- *Role gating.* Decomposer and key prover may search. The detail prover only
  gets the lemmas the architect cited in "Relies on.". Verifiers get only the
  lemmas the proof cites, with how to treat them.
- *No anchoring after a REWRITE.* A new strategy sees only verified `general`
  lemmas.
- *Verification.* Lemmas start `proposed`. The full-effort detailed verifier
  of the proof that contains them writes `Lemma L3: VERIFIED|REFUTED`. Only
  verified lemmas may be cited as established (`[[bank:L3]]`).
- *Evaporation and measurement.* A proposed lemma cited only by failed proofs
  (two by default) is archived. `LEMMAS.md` reports how many finished proofs
  cited the bank; a high rate flags anchoring.

**UI.** The app is now titled QED. Results are in tabs:
- Progress.
- Agent Board, with the lemma bank table.
- Proof graph: the plan's lemmas, key propositions and theorem, with their
  dependencies and status, plus bank lemmas.
- Pipeline: a flowchart showing which stage is running and how often each
  stage ran.
- Agent graph: who messages whom, with escalations highlighted.

Graphs are Graphviz DOT rendered in the browser; no system Graphviz is
needed. Guidance is live: prove guidance and verify rules stay editable
during a run. A saved change applies from each agent's next call, earlier
versions are kept in `human_help/history/`, and the change is announced on
the board to the agents it concerns. The sidebar now exposes the whole
config: model tiers; per-role tier; prover mode; patches; verdict mode;
verification cascade with its escalation tier; lemma bank; context isolation
and agent tools; and the standalone verifier.

**Resume hardening.** A `.writing` marker in the proof directory makes resume
redo an interrupted proof. Without it, a patch-mode copy of the previous,
failed proof would be verified as if it were new. A `.key_done` marker skips
the architect when its key steps were already complete. Lemma-bank
bookkeeping also runs on the resume-to-regulator path. A manual "Resume
From..." prunes lemmas whose proofs were deleted (lemma ids are never reused)
and clears the board and bank on "From scratch". Orchestrator events no
longer address the agents they mention.

**Token economy** (`decomposition.economy`; all deterministic, all on by
default, each switchable in the UI):
- *Pre-checks* (`code/prechecks.py`). Before any verifier, Python rejects
  defects that are certain from the text: the problem not restated or clearly
  altered, placeholders (`TODO`, `BLOCKED`...), malformed or unbalanced
  `<cite>` tags, missing key steps (or missing steps with no declared
  deviation), and nonexistent or refuted bank lemmas. The rejection is an
  automatic REVISE_PROOF on the affected sections, with no regulator call. A
  proof that declares a `## Outcome` (counterexample or gap) goes to the
  regulator instead. The checks are conservative on purpose, because a false
  rejection costs a proof attempt.
- *Incremental screens.* On a targeted revision, the screening passes are told
  which sections changed since the previous proof and which steps depend on
  them, so they can concentrate there. The full-effort confirmation still
  verifies everything, so the acceptance standard is unchanged.
- *Literature digest.* The survey also writes `related_work_digest.md` (at most
  400 words). Planner, provers and regulator read the digest by default, and
  it points to the full survey for when a step needs it.
- *Same-failure cutoff.* If the regulator flags the same plan steps in two
  consecutive proofs, the plan is revised instead of trying another proof;
  the decision file records the override.

**Strategist** (`decomposition.strategist`, prompt `strategist.md`,
module `code/strategies.py`). Before the first plan, an architect-level agent
maps the distinct routes to the theorem:
- families of approach, each viable or dismissed with a reason;
- concrete strategies with core idea, outline, main obstacle, prior art,
  novelty, kill criteria, promise and cost;
- strategies known to fail, marked so no attempt rediscovers them;
- a diversity-aware ranking.

Each attempt (each REWRITE) pursues one strategy, which is injected into the
decomposer's instructions together with the strategies that already failed.
The regulator sees the portfolio and may choose the next one
(`Next strategy: STn`). When every strategy has been used, the strategist
runs in EXPAND mode to add new ones, including variants that address why
earlier ones failed. Ids are permanent, entries it drops are merged back,
and a fruitless EXPAND or an unusable map is not paid for twice.

State lives in `<out>/strategies/` (`strategies.yaml`, `status.json`,
`STRATEGIES.md`). Assignment is idempotent per attempt, so resume needs
nothing special. The UI has a Strategies tab and shows the strategist in the
pipeline graph. The Limits picker shows the effective fresh-plan budget.
`strategies.assign` is also the entry point for the parallel branches of
phase 4: each branch will take one strategy.

**Strategy judge, strategist tier, budget and pause.**
- A `strategist` tier sits above architect; the strategist and the strategy
  judge use it. Give it your strongest model.
- *Strategy judge* (`strategy_judge.md`). When an attempt ends without a
  proof, the judge reads the evidence (plans, verification reports,
  regulator decisions, kill criteria) and rules on the strategy, not the
  attempt:
  - REFUTED: a needed claim is false, or the argument is circular;
  - BLOCKED means a theorem-strength lemma is missing. The Chair can review
    it for [delegation](#nested-subprojects-in-tight-mode) before the branch switches strategies.
  - VIABLE: an execution or plan failure.

  VIABLE (or an unreadable judgment: uncertain is not failure) keeps the
  strategy for another attempt, with the judge's advice, up to
  `attempts_per_strategy`. The judge also records the strongest established
  result and the exact gap.
- *Adversarial pitfalls.* The strategist's map and every judgment add
  problem-specific traps to `strategies/pitfalls.md`, which every verifier
  call receives as a checklist.
- *EXPAND* must justify each new strategy against the closest existing one
  (`differs_from`) and may reopen blocked strategies with a new mechanism
  (`reopen`).
- *Fresh plans in Tight Auto.* `decomposition.auto_plan_budget` defaults to
  true. Settings and Limits → Fresh plans call it **Cover every strategy in Auto**.
  Each project uses the largest of the manual `max_decompositions` value,
  `ceil(1.5 × distinct strategy IDs)`, and assigned plans plus untried strategies.
  For example, 11 strategies get at least 17 plans. All parallel branches
  share the reserve. Expansion recalculates it. First attempts can exceed
  `max_strategies_tried`, including a child's usual cap of three. Retries
  yield when only reserved plans remain. While strategies remain untried,
  the Regulator's GIVE_UP becomes REWRITE unless it reports a verified
  theorem counterexample. Successful proofs still stop the search.
  Switching to HITL or turning coverage off restores standard limits.
  Loose mode and runs without a usable map are unaffected.
- *Strategy exhaustion.* `max_expansions` still bounds map expansions.
  When the budget runs out the run pauses instead of
  failing: it writes `strategies/EXHAUSTION_REPORT.md` (strongest result and
  exact gap per strategy), status AWAITING_USER, and a board question to
  @human. Stage 2 is skipped. The UI shows the report with Continue (more
  strategies, another EXPAND) or Stop; continuing writes
  `strategies/continue.json` and resumes.
- The UI's Strategies tab shows each strategy's judgments and its own proof
  graph.

**Parallel branches** (`decomposition.parallel`; `code/branches.py`). With
`branches > 1` and the strategist on, that many proof lines run concurrently,
each pursuing its own strategy:
- Attempt numbers stay global, so directories, bank rules, strategy
  assignment, graphs and resume work unchanged; a branch is the ordered list
  of attempts it owns (`decomposition/branches.json`).
- Each branch keeps its own plan history and its own board cursors
  (`@key_prover@b2`).
- `max_concurrent_agents` caps simultaneous calls across branches.
- The first verified proof stops the others. Their running CLI calls are
  killed: `model_runner` now uses Popen and kills the process tree on
  cancellation.
- When every branch has run out of strategies, the run pauses once with the
  exhaustion report. Continuing restarts the exhausted branches.

**Independence and cross-pollination (CDC).**
- A branch never sees another strategy's working results. It does see
  verified general results and records of failed approaches.
- A verified result from one strategy becomes visible to the others
  `cross_pollinate_after` rounds after it was added. A round is one judged
  attempt.

**Bank: kinds, dependencies, librarian.**
- Entries have a kind: lemma, partial result, counterexample (to a named
  sublemma), or failed approach.
- An entry may declare `--depends L2,L5`. Refuting an entry demotes the
  verified entries that rely on it (transitively) to proposed.
- The strategy judge adds a failed-approach record (REFUTED or BLOCKED; shared
  with every branch) and the strongest partial result after each attempt.
- `lemma_bank.py ask "<question>"`: a cheap librarian model
  (`models.librarian`, Haiku by default) picks the relevant visible entries.
  Banks up to `direct_max` entries use keyword search, with no model call. The
  CLI reads `lemmas/settings.json`, which the orchestrator writes without
  secrets.

**Strategist brief.** The UI has a "Brief for the strategist" box next to the
problem statement (`human_help/strategist_brief.md`). The strategist reads it
together with the problem before writing the map. It is locked once the map
exists; after that, use Guidance.

**Project graph** (UI tab). One graph of the whole project:
- the theorem;
- every strategy as a cluster colored by status;
- each strategy's attempts (with branch) and their plans' steps;
- the bank's partial results, counterexamples and failed approaches.

A toggle drills into one plan in detail (the former proof graph).

Fixed in passing: the top-level `proof.md` is written for every proof
attempt, so the pipeline now checks the pause flag before deciding whether
to run stage 2.

> **Superseded (2026-12-14).** The `selection` and `selection_seed` settings were removed; see "Module seams (2026-12-14)" at the end.

**Choosing the next strategy by observed progress**
(`strategist.selection: ucb`, after ResearchMathAgent):
- Each judged attempt gets a progress score in [0, 1]: the share of plan steps not
  flagged in its last proof (1 if accepted). A confirmed partial result adds a
  little; a REFUTED or BLOCKED verdict halves the score.
- A strategy judged VIABLE goes back to the pool as `viable`.
- The next strategy is the one with the highest UCB1 score: mean progress plus
  an exploration bonus.
- An untried strategy starts from the strategist's promise, lowered for each
  failure in its family. The run therefore moves away from a family that keeps
  failing.
- The regulator's "Next strategy" gets a small bonus.
- `selection: ranked` keeps the old order.

**Stagnation protocol** (after Station). Suppose the last
`stagnation_after` judged attempts did not beat the best progress seen
before them. The strategist then runs in REFRAME mode:
- It reads the failed routes, the judge's gaps and the bank.
- It names the assumptions those routes share (`shared_assumptions`).
- It adds strategies that drop or reverse them.

The decomposer is told those assumptions. The board announces the review.
At most `max_reframes` reviews run.

**Provenance ledger** (`code/ledger.py`, after Stemma). Every agent call
appends one line to `ledger.jsonl`:
- the author, with its branch, and the model;
- the duration and whether the call succeeded;
- every artifact it created or changed, each with a stable address and a
  content hash. Changes are detected exactly, by comparing file snapshots.

Address formats:
- `qed:a3/r1/p2/proof.md` for a file in an attempt;
- `qed:strategies/...` for the strategy files;
- `qed:bank/L5` for a bank entry;
- `qed:board/57` for a board message.

`ledger.py <dir> who|resolve|list` answers questions from the command line.
The UI has a Provenance tab. The exhaustion report and the bank's `show` cite
these addresses.

**Borrowed from published frontier-math prompts.**
- **Huang & Yang's IMO 2025 pipeline** (arXiv 2507.15855):
  - The detailed verifier classifies each finding as a Critical Error or a
    Justification Gap, with location, evidence and the minimal repair.
  - After a gap it assumes the claim and keeps checking, so one gap does not
    hide later errors.
  - Provers answer every finding with FIXED or an argued DISAGREE. The
    verifier re-judges each disagreement as Upheld or Withdrawn.
  - Provers never bluff: they write `PARTIAL:` / `GAP:` for what they can and
    cannot prove.
  - `verification_cascade.confirm_passes` requires several independent clean
    detailed passes before a proof is accepted. The default is 1.
- **The regulator** maps the finding classes to its decisions. It steers with
  concrete counter-evidence: Aaronson's QMA result came after exactly that
  kind of pushback.
- **FunSearch / AlphaEvolve:** the decomposer sees the best earlier attempts,
  best last, with their progress and addresses.

**UI redesign.**
- The page header shows the run's status as a badge, plus metric tiles for
  strategies, attempts, bank and agent calls.
- Setup is one numbered card: run folder, then problem, brief and guidance.
  It collapses once the run exists.
- Stopping asks for confirmation. Resume is a popover.
- Tabs show an empty state before a run. A Provenance tab is new.
- The Strategies tab shows the selection score, progress per attempt, a
  progress chart and the stagnation review.
- `.streamlit/config.toml` sets a calm dark theme.

Also fixed: a branch's first attempt now writes a plan from scratch (CREATE)
rather than REWRITE.

> **Superseded (2026-12-14).** The `selection` and `selection_seed` settings were removed; see "Module seams (2026-12-14)" at the end.

**Learned strategy selection** (`strategist.selection: judge`;
`code/selection.py`). This replaces UCB, which counted passed steps (that
rewards plans that pass the easy steps) and starved strategies that looked
unpromising.

- **Gap level.** The strategy judge now gives the gap a level by how much is
  known about the missing piece, and must supply that level's evidence:
  1. a local repair, stated;
  2. a precise lemma with support (small cases, numerics);
  3. a precise lemma, untested;
  4. an idea that cannot yet be stated;
  5. a gap as strong as the theorem, with a "gap ⇒ theorem" argument;
  6. a false claim, with a counterexample.

  Levels are grouped as actionable (1–2), open (3–4) and closed (5–6). An
  untried strategy has its own group, "first attempt".
- **Context vector.** The group, plus three measures read from the plan graph
  and the verifiers, with no one asked:
  - the share of the plan that depends on the failing steps;
  - how often the same failing claim failed in earlier attempts of the
    strategy;
  - the share of the plan the detailed verifier passed, key steps counting
    double.
- **Reward from the verifiers only.** 1 for a verified proof; otherwise up to
  0.8 for verified material. The judge's own bank records never count, so
  the judge cannot score its own verdicts.
- **Model.** Bayesian linear regression from context to the next attempt's
  reward. The prior is worth about one observation. Each decision draws
  weights from the posterior and picks the highest prediction (Thompson
  sampling), so little-known contexts still get chosen sometimes. Ties go to
  the regulator's pick, then to the strategist's ranking.
- **Memory per project** (`strategies/selection.json`). `selection_seed`
  optionally starts a project from another project's observations.
- **UI.** The Strategies tab shows each strategy's gap level, the predicted
  reward and the learned weights. `selection: ranked` keeps the
  strategist's order.

**UI as a harness** (`ui/app.py`, `ui/projects.py`, `ui/constellation.py`).
The UI now follows the usual harness layout:

- **Sidebar: projects.** Search, a filter (running, open, proved) and the
  project list, each row showing its status and last activity. "New project"
  opens an empty screen whose input bar takes the theorem. Settings at the
  bottom hold the defaults for new projects (`proof_runs/defaults.yaml`,
  falling back to `config.yaml`).
- **Views bar at the top**: Graph, Progress, Board, Strategies, Provenance,
  Pipeline, Agents and the project's settings. The chosen view unfolds
  between the bar and the input bar.
- **Project settings.** Each project has its own settings: name, folder (the
  run folder is shown only here), brief and guidance, resume points, and run
  settings in `project_config.yaml`.
- **Two prompt pills** at the bottom:
  - **Theorem.** Editable until the run starts, then shown read-only.
  - **Brief for the strategist.** Once the strategy map exists, this pill
    becomes guidance for the agents. Typing `@` lists the agents and groups;
    Tab and Shift+Tab cycle them in place. A message with `@` mentions goes
    to the board for those agents (read at their next call); without them it
    is added to the provers' guidance.

  Under the pills, chips set model, effort and branches for the project,
  plus Start, Continue or Stop.
- **Graphviz views** (pipeline, agents, plan graphs) use the harness's dark
  palette.
- **KaTeX preview.** While you type LaTeX in a pill (`$…$`, `$$…$$`,
  `\(…\)`, `\[…\]`, theorem-like environments, or bare commands), a rendered
  preview opens above the pill, or below it when there is more room there.
  The read-only theorem pill renders its math too. KaTeX 0.16.11 loads from
  jsDelivr, so the preview needs internet; without it, the pills work as
  before.
- **Read-only LaTeX is typeset.** `ui/tex.py` turns `\(…\)`, `\[…\]`, display
  environments, theorem-like environments, proofs and lists into Markdown
  that Streamlit renders with KaTeX. It applies to agent messages, proofs and
  reports in Progress, strategy details, judgments and pitfalls, the pause
  report and the problem in project settings. The graph's tooltips render
  math too. Tables and Graphviz labels stay plain text.
- **Settings** sits pinned at the bottom of the sidebar, level with the last
  row under the pills.
- **Progress for runs started outside the UI.** These runs used to show a
  blank Progress view, because there was no UI smoke-test log. Fixed.
- **Chips under the pills.** They now show on the new-project screen as
  well, and the project is created with those choices. Each tier
  (Strategist, Architect, Worker) has a model (any Opus, Sonnet or Haiku
  version, or a typed model id) and an effort. The architect's also apply
  to the agents without a tier: the single prover and the verifiers.
  "Strategies" replaces "branches": how many strategies are attempted at
  once.
- **Brief attachments.** Files go to `human_help/brief_files/`. The brief
  lists their paths, and the strategist reads them before mapping routes.
- **More LaTeX typeset.** The strategies table and the lemma bank are
  Markdown tables now, so formulas render; long cells are cut and the full
  text stays under Details. Graphviz labels with `$…$` or `\(…\)` get KaTeX
  in place, and label wrapping never splits a formula. The theorem pill
  shows the whole statement and scrolls when it is long. Metric values are
  no longer clipped.
- **Any provider in the chips.** The model picker lists Claude, Gemini (run
  by agy) and GPT (run by codex). The IDs come from the providers' model
  pages, Dec 2026. Picking a model sets the tier's provider too, and the
  effort picker shows that provider's levels: Gemini thinking levels
  (Carbon: low to high) and Codex up to ultra. A typed ID is accepted when
  its prefix names a provider (`claude-`, `gemini-`, `gpt-`); otherwise
  the picker goes back to the saved model.
- **LaTeX without delimiters.** Agents often write `T_k^2 - T_{k-1}^2 = k^3`
  without `$`. `tex.auto` wraps such runs: a run needs one token that is
  surely math (`x_k`, `x^2`, `\cmd`, `>=`), and snake_case names, paths
  and URLs are left alone. Every `tex.md` render uses it, as do Graphviz
  labels and the graph tooltips. Canvas labels and the legend cannot
  typeset, so `tex.plain` turns them into Unicode (Tₖ² − Tₖ₋₁²).
- The graph refits on load when its saved view shows less than half of the
  nodes.
- **Graph.** A force-directed network of the project: the theorem, one hub
  per strategy, plan steps, and bank records as squares. One colour per
  strategy; rings mark verified (green) and failing or refuted (red). It has
  a legend with counts, node search, pan, zoom and fit. It is drawn on a
  canvas with no external scripts.
- **Runs survive a page reload.** The run's pid is kept in the project folder
  (`.ui_pid`).

**The librarian sorts the brief; the strategist reads the bank when it expands.**
- The brief pill may also hold guidance for the decomposer, provers and
  regulator, or rules for the verifiers. Before each strategist call,
  `route_brief` sends a brief that changed since its last routing to the
  librarian (`models.librarian`, Haiku), which copies those notes into
  `additional_prove_human_help_global.md` / `additional_verify_rule_global.md`
  (posting them on the board to the agents concerned) and leaves the core for
  the strategist. The brief as written is kept in `human_help/history/`; any
  failure leaves it whole. Switch: `decomposition.strategist.route_brief`.
- EXPAND (all strategies used) now gets the lemma bank too, as REFRAME did:
  new routes may start from verified lemmas, partial results and
  counterexamples, and must not repeat failed approaches.

**Model wheel, rolling save button, toast stack (ui/widgets.py).**
- The tier chips became one popover holding a wheel: Role | Model | Effort,
  three snapping columns (`st.components.v2`). The role column picks whose
  model and effort the other two show and change; the librarian is a role
  (`decomposition.models.librarian`, Haiku at low effort by default). The
  popover button names the models in use ("Opus 5.5 ×3 · Haiku 5.5").
- The brief is editable during the run. `route_brief` also runs before every
  composer call (no model call when the brief is unchanged), so prover
  notes and verifier rules written into it reach those agents before the
  next plan. Saving goes through a pill whose label rolls to "Saved".
- Every toast is now a card in a stack (top right; hover to fan it out).
  `events.check` compares a small snapshot of the open project on each
  rerun (every 4 s while running) and toasts what matters: run started or
  stopped, each new attempt, the phase (composer, provers, verifiers,
  regulator), strategies settling, questions for the human, a verified proof.
  Questions, pauses, failures and verified results stay until closed.
- Double-click the model in the wheel to type any model id (Enter saves,
  Escape cancels).

**Running out of usage mid-run.**
- `model_runner.is_usage_limit` tells a spent usage limit / quota / credit
  from a passing error (plain "rate limit" and 429 still retry).
  `UsageLimitError` is raised at once instead of after 30/60/120 s retries,
  for Claude when reading the result and for Codex/Gemini in
  `run_model_for_agent`.
- The error goes up before anything is recorded, so no MAP is marked
  unusable, no judgment, proof, lemma or selection observation is written,
  and the brief is not marked routed (`route_brief` re-raises it).
- Branches: one branch at the limit stops them all, left resumable. A branch
  crash that is not a limit now stops the run instead of letting it end as
  "no proof"; `stopped` branches run again on Continue.
- `pipeline.py` stops cleanly (no Stage 2 summary, exit 3): `STATUS.md`
  state `USAGE_LIMIT`, a board note, and `usage_limit.json` with the
  provider's message. The smoke test writes the same note. The UI shows an
  orange "Usage limit" status and a sticky toast; Continue clears the note.
- Stage 2 now decides PASS from the proof the prover returns (only when
  verified), not from `proof.md` existing; the UI shows "No proof" when the
  summary exists without a verified proof.

**Architecture doc.** `docs/architecture.html` (English;
`docs/architecture.es.html` in Spanish): the whole fork with inline SVG
diagrams (stages, proof cycle, verification, strategies, branches, shared
memory, roles, human in the loop, UI, disk, tokens, limits). Labels were
moved so no text crosses a line, a box or another label.

**One look for every diagram.** The Graphviz graphs (plan, project,
pipeline, agents), the constellation and the README's Mermaid diagram use
the doc's palette and hierarchy: dark panels, an outline coloured by role
(strategist violet, architect blue, worker teal, verifiers green, regulator,
librarian and human amber) or by status (green verified, red failing,
amber blocked), a bold title over muted lines (HTML-like Graphviz labels),
failures red, the regulator's revisions amber, a new strategy violet. The
README diagram is now `docs/proof-cycle.svg`, a standalone SVG in the same
style (no Mermaid): the whole flow from the literature survey (and its easy
path) through the cycle to the Stage 2 summary. Checked for overlaps with
Segoe UI, Arial, Helvetica and Verdana.


## Nested subprojects in Tight Mode

The [architecture guide](docs/architecture.html#subprojects) and
[Spanish edition](docs/architecture.es.html#subproyectos) show how a branch delegates
a theorem and receives the result. Both Harness themes show each generation indented
under its parent.

- **Authority.** Only the Top Strategist (`@strategist`, the Chair) can request a child.
  The latest judgment must record `BLOCKED`, a theorem-strength gap at level 5,
  `DOMINANT` dependence and no other major gaps. The judge traces the named step
  to GOAL. QED checks the plan's dependency chain before spending a Chair call.
  The Chair separately justifies the reduction, remaining routine work and failed
  cheaper alternatives. Board requests and HITL approvals use the same checks.
  Partial or unclear cases stay blocked for possible reopening while the branch
  moves on. Unlaunched requests missing the assessment release their slot.
  Existing children keep their original handoff and may still return proofs.
  `decomposition.subprojects.enabled` controls this feature.
- **Approval.** HITL always requires approval for each launch. Auto asks before
  repeated or concurrent work, after three automatic launches per project, or beyond
  three generations. There is no fixed nesting limit. QED checks ancestor theorem
  hashes to reject repeated statements.
- **Historical work.** Send `/subproject ST1 STEP8` to the Chair using **Ask & Reply Now** or **Ask on Continue**.
  This reads ST1’s own plan and evidence even after the branch moved to ST2.
  Explicit plain-language delegation follows the same Auto and HITL checks.
  **Revisit** prioritizes the earlier strategy at the next free assignment.
- **Stopped projects.** Direct requests for any agent wait in `board/queued_asks.json`
  until an explicit start or continuation. Cancel them in the Board. A reply cannot
  override Give Up. A Chair handoff that finishes during a stop waits in the parent’s
  subproject records. Continue rechecks launch conditions without asking the Chair twice.
- **Strategist panel.** Children inherit the parent’s panel size, seat models and efforts,
  including at deeper levels. A single proof branch can have several strategists proposing
  and critiquing ideas. The Chair synthesizes their map. A live panel change applies between phases.
  Completed proposals survive a resize. Critiques are specific to the peer group.
- **Strategy slots.** Each attached child uses one parent strategy slot. A historical
  delegation keeps any newer assignment intact but pauses further strategy calls on
  that slot. The runner records active calls under the same lock used to launch a child.
  A child waits for those calls to finish. Other slots keep working. Nested children
  take turns in the same slot. Final writeups and Board replies are separate.
- **Child refutations.** `ui/refutation_review.py` watches explicit `parent-refutation` reports from child calls. The child Chair checks the evidence and confirms that it defeats a necessary part of the named parent route. A positive decision stops the child subtree safely and notifies the immediate parent Chair. After the stop, QED rechecks the handoff and marks the matching blocked strategy failed. Cancelled stops, stale evidence and ordinary proof failures retire no strategy.
- **Branch ownership.** `code/subprojects.py` records the request and evidence under
  `subprojects/`. The waiting branch releases its model slot and the selection lock.
  `ui/subproject_manager.py` creates a separate child with its own brief, model settings,
  and `subproject_origin.json`. A verified `subproject_result.json` returns one level
  at a time. Each parent checks the proof and still has to verify its own theorem.
- **Child budget reports.** The Harness saves an interim or final report under the
  immediate parent’s `subprojects/` and notifies its Chair. Auto coverage can recover
  an older three-route pause once per assignment count and map size, subject to the
  parent running and quota checks. Genuine Auto exhaustion releases the slot as
  `unproved`. HITL on either side keeps the slot reserved for a decision.

### Steering and recovery

- §code/chair_actions.py§ handles one Chair decision per response from Board requests, synthesis and blocker reviews. It checks the original branch and attempt again at the checkpoint. HITL approval is bound to that specific decision. Abandonment preserves files and retires the route without marking it mathematically refuted.
- **Continue** on a safely stopped parent checks group membership, current links and launch identities before resuming the tree. Released, independently stopped or already resumed projects stay separate. Unfinished panel reviews reuse saved proposals and critiques for that attempt.

- The Harness publishes all three Tight limits in the same launch-scoped file as the branch count and approval mode. The regulator and proof loop reread them at decision boundaries.
- A manual switch reserves its target in `strategies/status.json`. The runner parks the current assignment at a checkpoint. A switch back restores its original branch and attempt files. Other branches cannot claim the reserved target.
- Parents can extend an active child’s budget or retry a specific strategy after an unproved return. A retry reuses the saved handoff and waits for an available parent slot.
- `ui/run_watch.py` coordinates crash reporting and one-time upgrades of older live runners across Harness listeners. A crashed branch asks its siblings to checkpoint. The Harness also requests Safe Stop across attached projects on an unexpected exit. A crash preserves the dependency for recovery.

### Stopping a project tree

| Action | Effect |
| --- | --- |
| Stop a child directly | The dialog warns that the waiting branch will resume the same strategy without a proof. The parent Chair receives a Board notice when the stop takes effect. A stopped parent stays stopped until Continue. |
| Stop an intermediate project | The direct stop also stops its attached descendants. Siblings keep running. |
| Stop a parent | Immediate Stop interrupts its tree. Safe Stop first checks every active worker, then lets calls checkpoint. Descendants inherit the stop and preserve their waiting branches. |
| Abort Safe Stop | Only the project that controls the group can abort it. The first committed checkpoint closes the abort window for everyone. |
| Waiting | Live parent with all strategy slots delegated and no active parent proof call. It wakes when the child releases a slot. |
| Wait & prioritize ST1 | Starts a stopped parent. A verified return from a historical delegation takes the next attempt on its original branch. Other outcomes keep the existing checkpoint. |
| Release child | Releases the dependency. The detached child runs independently of future parent stops. |

If a child requested Safe Stop first, a later parent Safe Stop takes ownership of
the pending child stop. `code/safe_stop.py` invalidates earlier abort tokens under
the per-project locks. Aborting from the parent withdraws the entire pending group.
A previously committed child stop makes the new group irreversible. Parent
Immediate Stop also invalidates pending child aborts. `ui/test_subprojects.py`
covers these sequences with simulated workers across three levels.

### Recovery and stale results

- A child that exits early during a group stop waits for its ancestors to finish before it can restart. Gate approvals and automatic quota retries respect that wait.
- Before deleting or rewinding a parent, stop or release any active descendants. Rewinding detaches requests for discarded attempts and revisions. Restarting a child removes its previous result marker.
- A malformed link or a missing, empty or mismatched result cannot supply a proof. QED checks both theorem statements and the request ID. A later attempt on the same strategy also invalidates an older **Revisit** action.

## Heartbeat and the Agents view

While it runs, the pipeline writes `heartbeat.json` in the run folder every 5 s and at the start and end of every agent call (`model_runner.heartbeat_loop`, `run_model_for_agent`). It holds the stage, the calls in flight (role, model, branch, start time) and the last 30 that finished. The UI reads it (`projects.heartbeat`):

- **alive**: a beat in the last 20 s; the header shows a pulsing green dot and how many agents are working.
- **quiet**: the process lives but has not beaten for over 20 s (stuck); amber, plus a sticky toast.
- **starting**: the process lives and has not beaten yet (run.sh's smoke test, up to 5 min).
- **silent**: alive with no heartbeat after that (a run started by an older version).

The Agents view (`ui/agents_panel.py`) lists every role the project uses: what it is doing now and for how long (branch · attempt · plan · proof), or its last call, plus model, calls and time. The message graph stays below it.

## A usage limit pauses the run; it does not end it

- **Wait and resume** (`usage_limit.on_limit: wait`, the default): when a call hits a limit, `run_model_for_agent` reads when the provider says it resets ("resets 6:50pm (America/Mexico_City)", "resets in 2h", "try again at 15:05"), waits until then plus 90 s, and retries the call. With no reset time it probes every `probe_minutes`. A reset further away than `max_wait_hours` (8 by default, so a weekly limit) stops the run cleanly as before.
- **Resumable sessions**: every Claude call gets a session id chosen up front (`--session-id`), noted in `<run>/resumable_calls.json` until the call succeeds. A call cut short by a limit, a failed attempt, a crash or a Stop is resumed (`--resume`, with a "continue where you stopped" prompt) the next time the same call starts with the same prompt, so its finished turns are not paid again.
- **UI**: the status reads "Waiting for quota" (amber, counted as running), with a toast giving the time it resumes. The heartbeat and the Agents table show "waiting for quota until HH:MM".

## The strategist maps; it does not prove

- The strategist no longer gets `skill/super_math_skill.md` (the proof-writing manual: "confront the hard part directly… do the work"), which pushed it into proving routes. In the first isosceles run it thought for 63 minutes and wrote 637k output tokens without saving anything. It now gets `skill/strategist_skill.md`: survey, do not solve; breadth over depth; save in small steps.
- The prompt says not to carry routes out, to keep each assessment short, and to save the map as it goes with `complete: false` until it is finished. A map cut short by a Stop is finished on Continue.
- Its effort stays `max`.

### Every provider resumes

Every agent call goes through `run_model_for_agent`, whatever its role (survey, strategist, judge, composer, provers, verifiers, regulator, librarian, summary), so every call resumes. How it resumes depends on the provider:

- **Claude**: the session id is chosen up front (`--session-id`) and resumed with `--resume`.
- **Codex**: the id cannot be set up front. The JSONL stream is read line by line, and the `thread_id` of `thread.started` is noted as soon as it appears, so a call killed mid-way still leaves it. The call is resumed with `codex exec … resume <id>`.
- **Gemini**: no id up front and none in the `-o json` output. On resume, the run looks in the CLI's chat files (`<home>/.gemini/tmp/*/chats/`) for the session that holds this call's prompt, and resumes it with `--resume <id>`. The settings home used for thinking options now lives in the run folder (`.qed-gemini-home`), no longer in a temporary one, so its chats survive. Antigravity (`agy`) has no resume.
- **When no session is found** (or the saved one cannot be resumed): the call reruns with a note that an earlier run was interrupted, telling it to check the files already written and build on them.

---

## Desktop Harness UI (Starlette + React 19)

- Replaced the 7-tab Streamlit UI with a local desktop web app served by `ui/server.py` (Starlette + Uvicorn + Watchdog live WebSocket stream) and compiled from `ui/web/` (React 19 + Vite + TypeScript + Motion + Sonner + bundled offline KaTeX). `start_ui.ps1` and `start_ui.cmd` launch the new server on `http://localhost:8501` (`start_ui.ps1 --legacy` keeps `ui/app.py` accessible).
- Consolidated navigation into four graphical, self-explanatory lenses: **Overview** (6-stage pipeline strip + 60fps Constellation canvas + Split Inspector Drawer), **Routes** (strategy cards, step-dot strips, interactive SVG step DAG, Lemma Bank), **Proof** (Verified Proof / Step-by-Step cards + Proof-to-Proof Diff view), and **Activity** (parallel branch swimlane timeline, agent role grid, messages & communication graph, provenance lookup).
- Added **Automatic vs. Human-in-the-Loop (HITL)** approval gates (`code/hitl.py`), **non-destructive checkpoint forking**, searchable settings, Warm Dark / Warm Light themes, and global `rem` UI scaling.

---

## Architecture Evolution: Multi-Strategist Panel, Proof Writeup & Loose Mode

The sections below document the planned pipelines for (1) multi-strategist brainstorming, (2) post-verification proof writeup and simplification, (3) **Tight Mode vs. Loose Mode** (informed by Anthropic's *Unhobbling Agent Harnesses*), and (4) simplifying strategy selection.

### 1. Multi-Strategist Collaborative Brainstorming (`decomposition.strategist.count: 3`)

Instead of a single strategist mapping routes in isolation (which is prone to mode collapse and unchallenged assumptions), a configurable panel of $N$ strategists (default `3`, range `1..5`; `count: 1` retains the fast single-call path) brainstorms together before locking `strategies/strategies.yaml`:

```mermaid
flowchart LR
    P["Problem + Brief + Related Work"] --> S1["Strategist 1 (Structural / Algebraic)"]
    P --> S2["Strategist 2 (Analytic / Combinatorial)"]
    P --> S3["Strategist 3 (Obstruction / Reduction)"]
    S1 --> C["Peer Critique & Hybridization (Parallel)"]
    S2 --> C
    S3 --> C
    C --> M["Chair Synthesis -> strategies.yaml + pitfalls.md"]
```

- **Phase A — Independent ideation (parallel):** Each strategist writes an isolated proposal (`strategies/panel/ideation_<i>.yaml`) from a distinct mathematical lens (or heterogeneous models if configured) without seeing peer outputs, preventing early anchoring.
- **Phase B — Peer critique (1 parallel round):** Each strategist reads the $N - 1$ peer proposals, flags shared hidden assumptions and known pitfalls, sharpens `kill_criteria`, and proposes hybrid routes (`strategies/panel/critique_<i>.md`).
- **Phase C — Chair synthesis:** Compiles the canonical `strategies/strategies.yaml` (annotated with `proposed_by`, `endorsements`, and `dissent`) plus deduplicated `strategies/pitfalls.md`. Applies to `MAP`, `REFRAME`, and `EXPAND`.

### 2. Final Proof Writeup & Simplification Pipeline (`pipeline.proof_writeup`)

Raw Stage 1 verified proofs (`proof.md`) retain decomposition boilerplate (`### STEP1:`, `<key-original-step>`, `<cite>` tags), un-inlined `[[bank:Ln]]` references, and defensive patch verbosity. A post-verification stage runs cleanly between Stage 1 verification and Stage 2 Proof Effort Summary:

```mermaid
flowchart LR
    V["Stage 1 Verified Proof"] --> A["Archive proof_verified_raw.md + Inline [[bank:Ln]]"]
    A --> W["Proof Editor / Simplifier -> proof_polished.md"]
    W --> G["Standalone Verifier Gate (verify/verify.py)"]
    G -->|PASS| P["Promote to proof.md (+ optional proof.tex)"]
    G -->|FAIL 1x repair| W
    G -->|Still FAIL| F["Keep proof_verified_raw.md as proof.md"]
    P --> S["Stage 2 Proof Effort Summary"]
    F --> S
```

- **Immutable baseline:** The winning attempt directory is never altered and is archived as `<out>/proof_verified_raw.md`.
- **Self-contained inlining:** Every `[[bank:Ln]]` reference cited by the proof is automatically resolved and passed to the Proof Editor so the final exposition stands on its own.
- **Mandatory verification gate:** Because simplification can accidentally drop a subtle justification, QED's decomposition-agnostic verifier (`verify/verify.py`) checks `proof_polished.md` (with one repair pass on failure). Only a passing writeup is promoted to `<out>/proof.md`; otherwise `proof_verified_raw.md` remains authoritative.

### 3. Tight Mode vs. Loose Mode (`prover.mode: tight | loose`)

Anthropic's *Unhobbling Agent Harnesses* highlights that rigid scaffolding designed for weaker models (mandatory sub-agent handoffs, per-step procedural micro-management, strict XML/heading rituals) often inflates cost and interrupts warm reasoning on frontier models, while hard tools, independent verification, HITL gates, and resource backstops remain essential.

QED exposes a **`Tight | Loose`** switch in the Composer Dock and Settings:

- **Tight Mode (`tight`, alias `decomposition`):** The structured multi-agent factory — strategist panel, decomposer plans, split/patch provers, deterministic pre-checks, screening/confirmation verification cascade, and regulator loop. Ideal for very hard open problems, cheaper worker models, and granular step-level auditability.
- **Loose Mode (`loose`):** *"Working with the model, not making it work."* Removes mandatory upfront decomposition, split-prover XML locks, and cold-start regulator retries, while keeping a lightweight 4-stage pipeline around a persistent, tool-empowered frontier mathematician session:

```mermaid
flowchart TD
    B["Problem + Brief"] --> Opt{"Optional Brainstorm? (loose.brainstorm)"}
    Opt -->|Yes| Panel["3-Strategist Panel -> IDEAS.md (read-only inspiration)"]
    Opt -->|No| Sess
    Panel --> Sess["Stage 1: Persistent Prover Session (1 session or K parallel branches)"]
    Sess <--> Tools["Direct Tools: Bash (Python/SymPy/Z3/Sage) · Read/Write/Edit · WebSearch · qed_tool.py (verify / ask-human / checkpoint)"]
    Sess -->|"Writes proof.md"| Gate["Stage 1b: Independent Verifier Gate (verify/verify.py, fresh context)"]
    Gate -->|"Gap / Error -> --resume same session"| Sess
    Gate -->|PASS| Writeup["Stage 2: Proof Writeup & Simplification (optional, default ON)"]
    Writeup --> Sum["Stage 3: Proof Effort Summary"]
```

- **Not limited to 1 strategist:** By default Loose Mode gives **1** persistent frontier session (or $K$ parallel independent sessions when `branches > 1`) direct access to proving tools with a minimal ~20-line principled prompt. Enabling `loose.brainstorm` optionally runs the **3-Strategist Panel** once upfront to produce `strategies/IDEAS.md` purely as read-only inspiration—the prover chooses freely whether to follow, combine, or ignore those ideas.
- **Warm-context verification loop:** The prover can invoke `qed_tool.py verify <file>` on demand, and the harness always runs an independent fresh-context verifier gate (`verify/verify.py`) before marking a proof `Proved`. Any critique is fed straight back into the **same `--resume` session** so intuition and scratchpad context stay warm, bounded by `loose.max_verify_rounds` and hard cost/time limits.

### 4. Strategy Selection: Deterministic Priority vs. ML Bandit

> **Superseded (2026-12-14).** The `selection` and `selection_seed` settings were removed; see "Module seams (2026-12-14)" at the end.

Auditing `code/selection.py` showed that a 7-parameter Bayesian linear regression is over-parameterized for typical runs ($N = 2\text{--}10$ attempts), never recorded winning `reward = 1.0` attempts, left `recurrence` at zero under default `attempts_per_strategy: 2`, and tied all untried routes at one shared Thompson draw.

Rather than maintaining heavy statistical machinery for tiny $N$, the recommended default replaces Thompson sampling with a **transparent deterministic priority score** (while keeping `selection: bandit` optional and bug-fixed for cross-project benchmark studies):

- **Untried route:** normalized strategist `promise / cost` + `+0.15` family-novelty bonus if that mathematical family has not yet failed.
- **Viable (previously tried) route:** monotone judge gap score (level 1 = `0.90`, level 2 = `0.75`, level 3 = `0.50`, level 4 = `0.30`) + `0.20 × key_step_progress` − `0.15 × tries_on_strategy` (gentle diminishing returns).
- Every pick has a one-line human explanation in the UI, zero random drift, and fixes the underlying `observe()`-on-success and best-proof progress accounting bugs.

## Module seams (2026-12-14)

An architecture pass gave several concepts a single owner. Callers use these
modules instead of re-deriving the rules.

- **`code/settings.py`: one settings module.** It answers "value X for this run,
  now". Precedence is the launch-scoped live overlay (`.qed-parallel.json`), then
  the project config, then the repository `config.yaml`; clamps are applied once
  (`settings.CLAMPS`). `config.yaml` is the only source of defaults: the code keeps
  no copy (`DEFAULT_CONFIG`/`DEFAULT_MODELS` are gone). It replaces
  `bank/parallel/strategist/economy_settings`, `hitl.settings`,
  `live_branches.publish/controls/limits/count` and the UI's own clamps in
  `projects.quick`/`apply_quick`. `live_branches.py` now holds only `Pool`.
- **`code/roles.py`: one role resolver.** `roles.agent(config, name)` and
  `roles.seat(config, i)` resolve tiers the same way for the runner, the panel,
  the writeup and the UI. A seat with its own tier now resolves that tier.
- **Run identity is public.** `model_runner.run_dir()`, `run_id()` and
  `active_calls()` replace private `_HB`/`_ACTIVE` imports in `safe_stop`,
  `subprojects`, `live_branches` and `loose_prover`.
- **`code/locks.py`: the run-folder lock.** `FileLock` (was `board._Lock`) works
  with `with` and, without blocking the event loop, with `async with`
  (`subprojects.branch_slot` uses it). The module docstring declares the lock
  order: subprojects, strategies, branches, then single-file locks.
- **`code/attempt_store.py`: layout and status.** Attempt, revision and proof
  paths come from here. The line's status is a locked JSON record
  (`decomposition/status.json`); `STATUS.md` is rendered from it, so parallel
  branches no longer interleave half-written status. Older runs are read from
  `STATUS.md`.
- **`ui/run_control.py`: stopping a project tree.** `stop_tree` (was
  `server._stop_tree`) is shared by Stop, quota brakes, Chair review and crash
  recovery.
- **Route portfolio verbs in `strategies.py`.** `settle(out, sid, attempt,
  verdict, config)` decides whether a judged strategy gets another plan (the
  allowance rule lives next to the code that grants extra plans), and
  `decide_switch` records the operator's answer to a pending Chair switch.
  `chair_actions` no longer calls the private `strategies._update`.

Behaviour changes in the same pass:

- **No selection setting.** `strategist.selection` and `selection_seed` are gone.
  The next strategy is the strategist's ranking unless the regulator names one
  (`Next strategy: STn`). `selection.py` only records each attempt's verified
  reward and the judge's gap level. The `viable` status is removed.
- **No upper limit on parallel branches.** The runner, the live controls, the
  server and both UIs accept any count of one or more.
- **Extra plans add up.** Granting N more plans, whether while switching or on
  the active strategy, raises the allowance to
  `max(plans used, attempts_per_strategy, earlier grant) + N`. A switch used to
  grant one plan fewer than requested.
- **Quota retries are cancelled in one place.** Every removal of
  `usage_limit.json` goes through `model_runner.clear_usage_limit`.
- **One frontend build.** `ui/eva/web` no longer has its own `dist` (the server
  never served it); `npm run build` there only type-checks. The six components
  that were byte-identical copies now come from `ui/web/src`.

### The agent seam and subagents

- **`code/agent_runner.py`: the agent-call seam.** Every agent (Tight, Loose,
  survey, writeup) asks for an answer with `agent_runner.call`. The installed
  runner answers: the CLI runner in production, wrapped by the coordinators in
  layers (ledger, delegated-slot wait, concurrency limit) through
  `install`/`restore`; `agent_runner.Scripted` in tests. The coordinators no
  longer rebind a module global. `code/test_proof_cycle.py` drives the
  acceptance gate, the key-step integrity check, the pre-checks and the
  verification cascade through the seam with no model.
- **`code/subagents.py`: every agent can summon subagents.** An agent ends its
  answer with a `qed-subagents` JSON block of up to `subagents.max_per_call`
  tasks. The harness runs them in parallel through the same runner (on the
  caller's model, or on `subagents.tier`), records each in
  `<run>/subagents/<id>.json`, posts a board event, and asks the agent again with
  the results; that second answer is the one the cycle uses. Subagents cannot
  summon subagents, and a failed subagent never fails its caller. The Overview
  lens lists them (`/api/project/subagents`). `subagents.enabled: false` turns
  it off; it is a layer of the seam, so it works the same for every provider.

