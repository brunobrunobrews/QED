# Running proofs

How a run proceeds, how to steer it, and what it writes. Installation and
configuration are in [Setup and configuration](setup.md). The
[architecture guide](architecture.html) ([Spanish](architecture.es.html)) has
the diagrams, and [FORK_NOTES](../FORK_NOTES.md) explains each design choice.

## How it works

QED takes a LaTeX problem statement, orchestrates multiple LLMs to search for a proof, verifies the proof through multi-phase checking, and iterates until the proof passes or retry limits are exhausted. The final output is a rigorous natural-language proof with citations and a summary of the entire proof effort.

The pipeline runs in three stages: literature survey (Stage 0), the decomposition prover (Stage 1), and the proof-effort summary (Stage 2).

The literature survey, decomposer, and prover share the mathematical guidance in [`skill/super_math_skill.md`](../skill/super_math_skill.md).

**Easy short-circuit.** During Stage 0, the survey agent classifies the problem as Easy / Medium / Hard. If the classification is **Easy**, the survey agent writes `proof.md` directly and the pipeline exits — Stages 1 and 2 are skipped, so `proof_effort_summary.md`, `summary_log/`, and `decomposition/` are not produced. Medium / Hard problems run all three stages.

## Research controls

The Chair decides how much work to spend on each strategy in every mapped Tight
project, including saved projects. Counts of plans, edits and retries record history.
In **Settings → Research and quota**, set a weekly reserve for each model you want
to monitor. Reaching one configured reserve requests Safe Stop across the project
family. An empty reserve leaves that model without a weekly threshold.

In **Settings → Agent models**, Teacher and Connector follow Librarian.
Cartographer, Lemma Verifier and Adversarial Reviewer follow Architect.
Evidence Extractor follows Worker. Loose Researcher follows Strategist.
Override each model and its effort separately. SEMINAR uses each speaker's assignment.

The root project's **Family Chair** reviews spending for all descendants after judged
attempts and during long repairs. Local Chairs choose proof routes. A funding pause
holds the parent slot for review on Continue. A release lets the parent move on with
the delegated claim unresolved. See [Spending decisions](research-design.md#spending-decisions).
The **Teacher** answers questions across attached projects. Agents can consult
the Teacher and run Python and SQL as often as needed within an assignment.
When a child closes, look in **Routes → Knowledge Bank** or the parent Board
for the Teacher's briefing to the Family Chair. It covers the strongest findings,
failed tests, effects on other routes and when to revisit the problem.
The **Cartographer** identifies shared assumptions.
On the Overview graph, choose a Cartographer map or **Proof only**. Thicker arrows
indicate higher confidence in a relationship. **Line key** shows the pattern for each
relationship and lets you expand the evidence behind it. Read arrows from subject to
object, as in “A weakens B.” Equivalence, contradiction and alternative routes have
arrows at both ends. Small diamonds represent advisory
claims without an exact local proof node. Even a high-confidence link requires a
separate proof check. Each project shows its own maps to keep step numbers local.

**SEMINAR** and **Adversarial** are on by default under **Settings → Research and quota**.
At a stall or a random opportunity (10% per regular review), the Chair can invite
contributors across linked projects. Provers from unsuccessful branches present first.
Each participant gives a brief talk (aim for 100–150 words). Then everyone reads all
talks privately and can ask questions, contribute or pass. One global Coffee discussion
follows. The Chair summarizes the lessons. With eight people, allow up to 25 calls.
See [Family seminar](research-design.md#family-seminar) for details.

To allow one specific Loose test in a Tight slot, enable **Bounded Loose research**.
With multiple strategy slots also enable **Competing Loose research**. Both controls
start off. See [Research decisions](research-design.md) for approval and stop behavior.

## The proof cycle

In Tight Mode a strategist panel maps the routes to a proof, a decomposer plans
the chosen route as a graph of claims, key and detail provers write the proof,
cheap screens and full verifiers check it, and a regulator decides what to do
on failure. Loose Mode gives one warm frontier session the same tools and an
independent referee. Each stage is described in the
[architecture guide](architecture.html).

**Connector** is on by default in Tight Mode. Use **Settings → Research and quota → Connector**
to turn alerts off for the current project or in the defaults for new projects.
Chair checkpoints and saved work remain available with alerts off.
Suppose ST1 stalled on a parity argument. ST3 later computes something relevant.
A private monitor compares the saved work with the gap on ST1. The worker on ST3
receives no prompt to look for a connection. The Chair immediately reviews a
concrete match and can dismiss it, bookmark it, request a check or return to ST1.
An active ST1 receives a private lead. Otherwise switching waits for a safe
boundary and, in HITL, approval. ST3 appears under **Routes → Paused**.
After the detour, the Chair considers ST3 before assigning that branch another
strategy. It can resume the saved step without spending a fresh plan, or explain
why to defer and consider ST3 again later. Other branches keep working.
An explicit operator instruction to abandon a route still retires it.

Before either REFRAME or EXPAND adds routes, the Chair reviews gaps and bookmarks.
A return needs a new mechanism and a first test. An explicit operator request still convenes the panel.
**Cross-pollinate strategies** separately enables broader exchange on later plans
when both routes have a judged result and gap. It defaults to off.

### On-demand counterexample search

Any working agent can ping `@adversarial` before it has a proof. The Harness sends
a fresh critic only the statement and optional focus or proof. The caller can keep
a private `resume` note. Return the block as the entire response.

````text
@adversarial
```qed-adversarial
{"statement":"Every connected graph has an even number of edges.","focus":"Check small trees.","resume":"Determine which degree assumptions are missing."}
```
````

The critic returns a candidate counterexample, a gap or an inconclusive search.
The requester must check the evidence. The critic cannot mark a lemma verified
or refuted. Agents may request further checks as needed, including in HITL.
Only a separate Chair assignment requires human approval in HITL. Neither private
request is a public Board mention.

### On-Demand Verifier

Any agent, including a strategist proposing a route or critiquing a peer,
can pause its assignment and return the following request as its entire reply.

````text
@verifier
```qed-verify
{"statement":"Every finite tree with n vertices has n-1 edges.","proof":"For n=1 this is immediate. For n>1 an endpoint of a longest simple path has degree one, since another neighbor would extend the path or form a cycle. Removing that leaf preserves connectedness and acyclicity. Induction gives n-2 edges in the smaller tree. Restoring the leaf adds one edge.","depends":[],"resume":"Check the edge count before using it in the plan."}
```
````

This is an agent protocol. The Harness sends a fresh verifier the statement,
argument and verified dependencies only. The optional `resume` note stays with
the caller. Use a self-contained argument when no proof attempt is assigned.
The caller resumes with VERIFIED, REFUTED or INSUFFICIENT and an explanation.
There is no fixed request count. Revised evidence or a new attack can prompt another
review. QED reuses identical checks and saves requests across Safe Stop.
Private reviewers cannot request further reviews themselves.

For a tagged plan or proof, conclusive results can enter the route’s bank.
A panelist gets a private reply without creating a proof attempt. When a
whole proof fails, including at a cheap screen, QED also tries to verify
proposals with exact supporting passages. Missing evidence, unsupported
dependencies and circular arguments leave claims open. The full theorem
still needs its own verification.

**Repair decisions.** The Regulator chooses a mathematical repair. The Chair reviews
further spending.

| Action | When to use it |
| --- | --- |
| **REVISE_PROOF** | Repair a proof while keeping a sound plan. |
| **REVISE_PLAN** | Edit a flawed step or supply a missing lemma. |
| **REWRITE** | Ask for another approach and judge the preceding attempt. |

**Residency** lets agents pursue useful side questions within their role. Open
**Routes → Knowledge Bank** to search the same family records the Teacher uses. Expand an entry
to check evidence, scope and origin. A verified lemma in a child still needs justification before
a parent can cite it locally. Use **Verified only** to separate these results from research leads.

Use the Brief to tell the Chair which constraints matter to which agents. For example,
`@teacher Track which reductions assume planarity.` The Chair can also relay guidance on the Board.
Recipients read it on their next scheduled turn. **Activity → Current assignments** shows concurrent
calls, including Loose research and the three SEMINAR blocks.
See [how to record a finding](research-design.md#residency).

## Pipeline Details

### Stage 0: Literature Survey

A survey agent evaluates the problem's difficulty (Easy / Medium / Hard) and researches the mathematical landscape: classifying the problem domain, identifying applicable theorems, and cataloguing related results. Output is saved to `<output>/related_info/` (`difficulty_evaluation.md` plus, for Medium / Hard, `related_work.md`) for downstream agents.

If the agent classifies the problem as **Easy**, it also writes the final `proof.md` directly and the pipeline returns immediately — Stages 1 and 2 are skipped. For Medium / Hard problems, control passes to Stage 1.

### Stage 1: Decomposition Proof Loop

The decomposition prover runs here. See [The proof cycle](#the-proof-cycle) for the retry levels and the [architecture guide](architecture.html) for the roles.

### Stage 2: Summary

After the proof loop finishes (success or a final failure), a summary agent reads all generated files and writes `proof_effort_summary.md` — a comprehensive record of the entire proof journey. Stage 2 only runs for Medium / Hard problems; the Easy short-circuit skips it.

### Verification System

Verification is split into two phases, each run by a separate agent:

**Structural verification (phases 1-5):**

1. **Problem-Statement Integrity** — Word-by-word comparison: does the proof actually prove the stated problem?
2. **Citation Verification** — Checks every `<cite>` block; fetches source URLs and verifies that quoted statements match the source.
3. **Subgoal Tree Structure** — Validates the proof's decomposition into subgoals for completeness and well-formedness.
4. **Additional Rules** — Applies any human-provided verification criteria from `human_help/` files.
5. **Decomposition Adherence** — Checks that the proof follows the decomposition plan.

**Detailed verification (phase 6):**

6. **Step-by-step verification** — Fine-grained logical checking with computational verification, subgoal resolution, `<key-original-step>` mismatch analysis, and coverage checks.

### Structured Tags

The proof search agent is required to use two tag formats that the verifier checks:

- **`<cite>...</cite>`** — Every external result (theorem, lemma, etc.) must include: type, title, authors, source URL, exact statement, and usage description. The verifier independently checks each citation's faithfulness.
- **`<key-original-step>...</key-original-step>`** — Every nontrivial, original step must be wrapped in this tag with maximal detail. The verifier flags untagged hard steps and inflated tags.

### How Models are Called

No agent framework is used. All model calls are bash subprocesses:

- **Claude:** `claude -p --output-format json --model <model> <prompt>`
- **Codex:** `codex --search -m <model> exec --json -C <dir> <prompt>`
- **Gemini:** `agy --model <model> --effort <level> --output-format json -p <prompt>`

Each call is wrapped in `asyncio.run_in_executor` so the event loop stays non-blocking. Token usage from each call is parsed from JSON stdout and tracked in `TOKEN_USAGE.md` and `token_usage.json`.

## Human Guidance

You can steer both the prover and the verifier while the pipeline runs. The decomposition prover reads optional per-run guidance files from `human_help/`:

- **`human_help/additional_prove_human_help_global.md`** — Hints for the decomposer / single prover. Editable at any time during a run.
- **`human_help/additional_verify_rule_global.md`** — Verification criteria treated as hard requirements by the structural verifier.

### Asking the Top Strategist to change the run

In tight mode, message `@strategist` on the Board and say what you want. When you ask, the Chair can:

- **Gather the panel**: run a REFRAME (question the assumptions the failed routes share) or EXPAND (add routes) round now, whatever the stagnation count or the caps. For example: *Gather the strategists one last time and rethink the plan.*
- **Move a branch to another step**: revise the current plan, start a new plan, write a new proof of the current plan, or verify the current proof again from scratch. The branch first finishes the agent call it is in.
- **Change a setting** such as branch count, panel size, Auto or HITL approval, or the stagnation review interval.

The Chair acts only on your request, never on its own; the pipeline's own Chair calls do not offer these controls. The Harness checks every action against the same bounds as the settings screen and posts what it applied, or why not, on the Board. If the project is stopped, rounds and step changes wait for Continue. To switch a branch to another strategy, ask the same way; that uses the existing strategy change.

### Delegating a blocked theorem in tight mode

Only the **Top Strategist** (`@strategist`, the Chair) can request a subproject. Panelists, decomposers and provers should record the exact missing statement, failed repairs and counterexamples. The strategy judge must mark the latest attempt **BLOCKED**. An untried, active, refuted or simply exhausted route is ineligible.

**When a child is worth the cost.** The judge must identify a theorem-strength gap at level 5 and explain why one saved step carries almost all the remaining difficulty. Assuming that step, the rest of the route should follow by concrete deductions and routine checks. The Harness checks that the plan connects the step to GOAL. The Chair then independently explains the reduction, the work left and why cheaper repairs failed. These reasons appear in the handoff before approval. If the step is incidental, other major gaps remain or the reduction is unclear, the branch moves on. Its judgment records what could justify a later revisit. A workspace failure, routine calculation or restatement of the main problem is ineligible.

To disable this feature, set `decomposition.subprojects.enabled` to `false` in the project configuration. Loose mode and standalone terminal runs do not initiate automatic reviews.

**Board messages while stopped.** QED queues direct questions, @mentions, replies and
Board posts for the addressed project. You can cancel a pending item on the Board.
Messages do not start a run. On the next launch, including automatic quota recovery,
QED delivers them in order before provider checks, proof calls or new delegations.
Direct questions wait for a reply. Board-only posts go into the recipients’ inboxes
without buying a reply. If delivery fails, startup stops and the pending item stays
available for retry. A child’s queue waits for the child’s own launch.

**Revisit a historical blocker.** In Overview or Board, choose **Draft ST1 STEP8 for Chair**, edit the draft and select **Ask & Reply Now** or **Ask on Continue**. You can also address `@strategist` on the Board with, for example,

```text
/subproject ST1 STEP8
Revisit the forced pairing case. Include the 46-vertex counterexample to the
shortest-splice shortcut and isolate the remaining selection lemma.
```

Replace both IDs with those from your project. QED reads the blocked strategy's own last attempt and revision. The same evidence is required for a Board request or a HITL approval. Older judgments without a recorded reduction cannot start a new child. Already running children can still return their results. In Auto an explicit request such as “Return to ST1 and spawn a subproject for STEP8” follows the same checks as the command. The command never restarts the parent or replaces a newer assignment.

**Approval and cost.** Each review uses the Chair model. Each child is a separate run using your quota. HITL always shows the proposed theorem and handoff for **Approve & start** (or **Approve for Continue** while stopped) or **Decline**, even when map or plan approvals are disabled. Switching to Auto leaves pending decisions pending. Auto asks first for repeat work, a concurrent child, a delayed request, a quota warning, an external project, or after three automatic launches. Discussion alone cannot authorize a launch. QED rechecks the saved handoff and current mode on Continue. Time deliberately spent waiting for Continue does not count as a launch delay.

**Concurrent strategies.** A delegated theorem uses its originating branch’s strategy slot, including when you revisit an earlier blocker. With **1 strat**, a child proving ST1 STEP8 and the parent working on ST2 take turns. An active parent call finishes before the child starts. The parent keeps ST2 assigned and waits before its next strategy call until the child returns a result, stops directly, or is released. With more slots, unrelated branches continue. Nested delegations pass the same slot down the tree. An attached child runs one branch. Finish or release a delegation before removing its slot. This limit applies to strategy work. Board replies and final writeups can still use quota independently.

**While the child works**, the parent holds its branch slot and waits without using
a model call. Each child needs a live parent, a reserved branch and the original
delegation at every level of the tree. A paused child can continue from its own
entry only while those conditions hold. When an ancestor exits unexpectedly, QED
stops the affected subtree. Completed results remain on disk for the parent to check.
**Release child** archives an inactive handoff and frees the slot.

**When a child runs out of strategies**, open the report under the parent’s subproject entry to see partial results and gaps. The parent Chair gets a Board notice. In Auto, a child paused by an older cap can resume from its checkpoint to try the remaining routes without a new grant. Once the child has no eligible route in Auto, the branch resumes with the step **unproved**. No refutation is inferred. If either project uses HITL, the branch waits for you to continue or stop the child.

**Waiting and Stopped.** A live parent shows **Waiting** when children occupy every configured strategy slot and no parent proof calls are active. It resumes automatically as slots are released. Stop remains available. A stopped parent still requires Continue. If a subproject is working on an older strategy, **Wait & prioritize ST1** starts the parent and waits on that branch. A verified handoff starts a fresh ST1 attempt to check the proof, preserving the interrupted attempt’s files. Without a valid proof the branch resumes its existing checkpoint.

**When a child finds a refutation.** A child agent can send a `board-post` to `@strategist` with `type: info` and `refs: parent-refutation`. Include a reproducible contradiction or counterexample, the hypothesis checks and the precise dependency on the parent route. The child Chair independently checks it with the configured Chair model. That review uses model quota. A failed example or a hard proof does not justify stopping.

If the Chair confirms the finding, QED requests Safe Stop for that child and its attached descendants and alerts the immediate parent Chair. After the stop, QED rechecks the delegation, retires only the original blocked attempt’s strategy and saves the reasoning in `subprojects/<request>-refutation.md`. Other strategies keep their assignments. A stopped parent stays stopped. A nested finding goes up one level. Each further escalation requires its own evidence and review.

**Handoff and return.** Each child inherits the parent’s full strategist panel, including each seat’s model and effort, the Chair and the approval settings. The panel proposes and critiques ideas in parallel before the Chair synthesizes the map. The child pursues one strategy at a time. A size change during a panel takes effect between phases. QED keeps completed proposals and refreshes critiques if the peer group changes. The Chair's statement becomes its problem. Its brief links to `human_help/brief_files/parent-context.md` with the parent theorem, constraints, original plan, judgment and excerpts of prior proof work. The parent stores request records and evidence in `subprojects/`. Only a matching verified child result returns a proof there. The waiting branch retries the same strategy with a fresh attempt and must check the proof and hypotheses. For an older strategy whose branch has moved on, choose **Revisit ST1** after the proof returns to prioritize it for the next free assignment. Existing assignments and overall budget stay intact. The parent still needs its own verification.

### Nested subprojects and stopping a branch

A child can have its own blocked theorem. Its Chair can delegate that theorem to a grandchild under the same rules. The parent branch waits for the child, and the child branch waits for the grandchild. Each proof returns one level at a time. QED checks for repeated ancestor statements and asks for approval beyond three generations of automatic delegation. There is no hard depth limit. HITL applies at every level.

- **Stop a subproject directly** to return the unresolved step to the waiting branch. The dialog names the parent strategy and explains the effect. When the stop takes effect, QED tells the parent Chair on the Board and resumes the same strategy from its saved attempt in a new attempt slot. The branch gets no proof credit. If the parent itself is stopped, the branch resumes when you continue it. If the original branch has moved on, use **Revisit** to prioritize the historical strategy.
- **Stop a parent** to apply your choice to its attached descendants, including grandchildren. Immediate Stop interrupts active calls. Safe Stop allows active calls to checkpoint, and fails before issuing any stops if a live runner cannot accept it. Only the initiating project can abort the group, and only until one member commits. If a parent requests Safe Stop while a child’s stop is pending, the parent takes control. The child’s old Abort button can no longer cancel the stop. A stop inherited from a parent preserves the dependency. Use **Continue** on the parent to resume the attached projects that took part in the same Safe Stop. The button shows the number of children that will resume. Projects stopped separately, completed projects and approval or quota waits keep their own state.
- **Safe Stop entire project tree** in a child’s Stop dialog pauses the family together. Continue from the top parent.
- **Restore a stopped child** from the parent’s Subprojects section. Choose **Queue … for Continue** if the parent is off, then **Continue**. With the parent running choose **Resume**. QED checks the original evidence and reserves the original slot before the saved child resumes. Other attempts keep their files. If the strategy has already been retried, the Chair must assess the newer attempt.
- **Stop an intermediate project** to do both. Its descendants stop and its own parent receives the unresolved handoff. Siblings keep running.

## Resuming a Run

Wait for an ancestor’s Safe Stop to finish before restarting a child. Stop active descendants before deleting a project or rewinding its history. A rewind detaches subprojects associated with discarded checkpoints and preserves their separate folders.

If the pipeline is interrupted (crash, Ctrl-C, machine shutdown), press **Continue** in the Harness, or re-run with the same output directory (`.\run_qed.ps1 run.sh <problem> <output>` on Windows):

```bash
# Same command — the pipeline detects prior progress automatically
bash run.sh /path/to/problem.tex /path/to/output
```

The pipeline will:

- Skip the literature survey if already complete.
- Hand off to the decomposition prover, which scans its own `decomposition/` directory hierarchy (attempt → revision → proof) and restores the full state — counters, decomposition plan, attempt history — then continues from the exact interruption point.

## Monitoring a Run

Each pipeline stage writes logs to its own directory under `<output>/`:

| Log file | Location | What it records |
|----------|----------|-----------------|
| `AUTO_RUN_STATUS.md` | `literature_survey_log/`, `summary_log/` | Current pipeline state — step, timestamps, PID. Overwritten on each update. |
| `AUTO_RUN_STATUS.md.history` | Same directories | Append-only event history with timestamps. |
| `AUTO_RUN_LOG.txt` | Same directories | Full streaming output from all agent calls — tool invocations, model responses, token stats. |
| `TOKEN_USAGE.md` | `<output>/` root | Running total of tokens used, broken down per call and per provider. Updated after every agent call. |
| `status.json` | `decomposition/` | Current decomposition state — attempt, revision, proof number, current activity. Updated under a lock. |
| `STATUS.md` | `decomposition/` | The same state rendered for reading. |
| `log.txt` | `decomposition/` | Timeline of all decomposition agent calls. |

## Output Structure

For Medium / Hard problems the full layout below is produced. **Easy** problems only produce `problem.tex`, `proof.md`, `TOKEN_USAGE.md`, `token_usage.json`, `related_info/difficulty_evaluation.md`, and the `literature_survey_log/` directory — Stages 1 and 2 don't run, so `proof_effort_summary.md`, `summary_log/`, and `decomposition/` are absent.

```
<output>/
├── problem.tex                           # Copy of input problem
├── proof.md                              # Final proof
├── proof_effort_summary.md               # Stage 2 summary (Medium / Hard only)
├── TOKEN_USAGE.md                        # Human-readable token tracking
├── token_usage.json                      # Machine-readable token tracking
├── related_info/                         # Stage 0 output
│   ├── difficulty_evaluation.md          #   Easy / Medium / Hard
│   └── related_work.md                   #   Applicable theorems (Medium / Hard only)
├── summary_log/                          # Stage 2 logs (Medium / Hard only)
└── decomposition/                        # Stage 1 artifacts (Medium / Hard only)
    ├── status.json                       # Current state (attempt, revision, proof, activity)
    ├── STATUS.md                         # The same state, rendered for reading
    ├── log.txt                           # Timeline of all agent calls
    ├── failure_analysis.md               # Written when all retry limits exhausted
    └── attempt_N/
        └── revision_N/
            ├── decomposition.yaml        # The proof plan (DAG of intermediate claims)
            ├── decomposer_response.md    # Raw decomposer output
            └── proof_N/
                ├── proof.md              # Complete proof
                ├── prover_response.md    # Raw prover output
                ├── scratchpad.md         # Prover's scratch work
                ├── structural_verification.md # Phases 1-5 report
                ├── detailed_verification.md   # Phase 6 report
                └── regulator_decision.md      # REVISE_PROOF / REVISE_PLAN / REWRITE
```

The hierarchy reflects the three retry levels: `attempt_N` (REWRITE) → `revision_N` (REVISE_PLAN) → `proof_N` (REVISE_PROOF).

The code itself is mapped in [FORK_NOTES, section 14](../FORK_NOTES.md#14--code-layout).
