# Running proofs

How a run proceeds, how to steer it, and what it writes. Installation and
configuration are in [Setup and configuration](setup.md). The
[architecture guide](architecture.html) ([Spanish](architecture.es.html)) has
the diagrams, and [FORK_NOTES](../FORK_NOTES.md) explains each design choice.

## Following work in progress

On the Board, **In progress** marks a voluntary public update from a running investigation. Older messages stay visible as earlier updates. These are provisional and can change. In the Research Map, use **People** or **Exploration** to see who is working on a shared obstacle and inspect related discussions. See [how colleagues exchange work](research-network.md#work-in-progress).

## Editing agent instructions

The [prompt index](../prompts/README.md) maps every agent to its files. It also
shows how QED adds the theorem, Brief, saved work and assignment directory.

**Settings → Research and quota → Prover Residency** is on by default for Key,
Detail and Single Provers in all modes. Turn it off to request a narrower
focus from the next assignment onward. Provers retain tools, review requests
and proof obligations. This is separate from authorizing an additional Loose
Researcher. The saved setting is `decomposition.research.prover_residency`.

## One research workspace, three ways to lead

All modes use the same dispatcher, Board, notebooks, family Knowledge Bank, call queue, HITL inbox and Teacher closeout. The choice of mode determines who decides what happens next.

| Mode | Who leads | What happens after a failed check |
| --- | --- | --- |
| Tight | The saved pipeline runs survey, strategy selection, decomposition, proving and verification. | The Regulator decides which step needs repair. |
| Hybrid | The Attention Allocator coordinates open investigations and can call the pipeline. | The Attention Allocator receives the saved check and chooses how to proceed. |
| Loose | One Key Prover runs a continuing session with tools and optional consultations. | The independent referee gives feedback to the same lead for revision. |

A switch while stopped preserves the research history. Unfinished work from another mode stays parked until you return. Older parallel Loose runs resume the main session or the first branch (b1). Other drafts stay on disk. Parallel strategy slots apply to Tight work. The family call limit applies to all modes.

### Provider conversations

Tight, Hybrid and Loose reuse a recurring agent’s provider conversation across successful turns and ordinary Continue. An idle agent holds no model call. A new question reaches the saved conversation with current instructions and the current mailbox. On a compatible Hybrid turn, unchanged orientation and exchanges already in the conversation can stay out of the prompt.

- Hybrid identifies a colleague by project and address. Different Key Provers have separate conversations.
- Tight keeps the same prover through revisions of an attempt. Other branches, attempts and panel seats have their own histories. Loose keeps the lead’s session through revisions and referee feedback.
- Standalone Board replies and restricted consultations have separate histories from work with project tools. A Seminar speaker can continue their own discussion through the rounds. A guest belongs to their home project.
- Independent proof, lemma and adversarial checks, Strategy Judge assessments and isolated planning readings receive fresh contexts. A checker never resumes the prover’s conversation.

A model or provider change, a different tool boundary, a manual rewind, a fork or a changed theorem starts a fresh conversation. If the CLI rejects a saved session, QED retries with the full current prompt and saved work. Provider retention and context limits still apply. The project files, Board and notebooks remain the durable record. A quota error follows the normal brake and retry policy.

**Board → New thread** opens a discussion in either theme. Choose a recipient, add any other colleagues with @mentions, write the opening question and select **Open thread**. Directors can do this without joining the research team. Joined researchers can choose **Contribute** or **Direct**. A stopped project saves the discussion and delivers invitations on Start or Continue. Expand **Discussion** under a message to see the replies.

## Shared research network

[Map and migration guide](research-network.md) · [Network diagram](network-map.svg)

In Overview, expand Research Map to explore the six lenses or preview a family upgrade. In Hybrid the proof so far is drawn under the Proof Readiness Brief: as a tree, with the theorem on top and what implies it below. Each arrow into the theorem is a route of its own: a track's target, or a whole proof. Lines that meet in a point are needed together. A hollow point is not proved yet and its line is dashed; an amber arrow means that the bridge to the theorem is not verified. What each track still misses is a point in the tree and a line in the list under it, in the words of the track's plan. Lemmas that nothing uses are only counted. Click a point to read it.
The Research and quota settings control independent openings and separate communication
slots. Apply profile replaces saved model choices for every role and current panel seat.
The optional Messenger accepts a Board question addressed to `@network`.

## Hybrid mode

[Architecture](hybrid.html) · [Flowchart](hybrid-map.svg) · [Design notebook](hybrid-institution.md) · [Editable prompts](../prompts/hybrid)

Hybrid names its agents after organs: the **Attention Allocator** leads (`@allocator`; `@orchestrator` still works), **Explorers** research (`@researcher_j…` or `@explorer_j…`), the **Field Synthesizer** keeps the shared account (`@synthesizer`), **Blind Referees** verify and the **Immune System** looks for faults (`@immune`). Tight and Loose keep Orchestrator, Strategist, Researcher and Teacher. Saved settings and files use the same ids in every mode.

Choose Hybrid before starting or while stopped. The original theorem and Brief open the Board. The local Attention Allocator chooses how to begin. A colleague can invite another, revisit an old discussion, start an investigation, open a Seminar or start a subproject in any supported mode. In Auto the action waits only for applicable runtime conditions and capacity. Hybrid has no internal grants or per-investigation budgets.

### Human decisions and contributions

Select **Research** in the project header. The badge counts decisions, pending approvals and invitations. The research strip on Overview opens the same view. Research has five sections.

- **Work** shows each question, who is pursuing it, and which replies or child projects it is waiting for. Expand a row for the reason, conditions, linked discussion and a shortcut to the colleague’s Board address. The family meter counts reported provider calls across linked projects. A waiting question can stay open without occupying a call.
- **Inbox** separates director decisions, research invitations and proposed actions. Each proposal identifies its initiator and revision.
- **People** lists colleagues, their current questions, Board addresses and shared notebook pages. In HITL you can also join or leave the team here.
- **Memory** opens the family Knowledge Bank, Teacher’s account, and the final research report when available. Filter by verification reports to see the scope and verdict.
- **History** lists completed, declined, withdrawn and failed work. Search by question, colleague or execution ID.

In **Inbox**, review the proposal before approving it. Approve a selection, withdraw or reject a proposal, or revise its text before approving. Unrelated research remains eligible. Switching to Auto releases pending work and preserves explicit rejections. Provider brakes and stop controls still apply.

In HITL you begin as director. **Join as researcher** adds your interests and current work to the roster. Use **Contribute** on the Board for an ordinary mathematical discussion and **Direct** for explicit steering. Research replies cannot approve spending or establish a theorem. You can keep notes, volunteer, answer an invitation or set yourself away. Human availability never uses a model slot.

### Work, waiting and recovery

A family shares provider slots. Waiting for an answer, approval or a child frees capacity. Independent projects keep their own goals. The Family Attention Allocator can prioritize competing investigations, request a checkpoint or park and resume work. Ordinary Explorers can park their own work. Voluntary side interests yield to requested work. A pause announces why progress stopped and saves an interim report.

The Board keeps persistent questions. The Field Synthesizer digests changes, looks for transfers and maps directed dependencies. A private reading sees admissible mathematics. Its verdict applies only to the reviewed scope. The full theorem requires structural and detailed verification, applicable escalation and configured confirmations.

Execution records are under `research/hybrid/`. Jobs, delivery receipts, versions, waiting conversations, notes and approvals survive Continue. An older run's numbered journal is kept. On the first Continue, a proof accepted under it still ends the run, and an unfinished old action is retired with a note; the Attention Allocator can ask for it again. Verified work closes with a Field Synthesizer report in `research/final-report.md`. Reuse the accepted proof as evidence when starting a generalization.

A joined researcher can reply to an invitation on the Board. A request to wait takes effect at the next checkpoint of that conversation. Answer, release the wait or go away to free it. A Seminar can invite `@human` to share a presentation, question or Coffee contribution on the Board. Each later turn sees the contributions available at that point. The Seminar never waits for an optional speaker.

After a verified closeout, use **Research → Memory → Generalize the theorem** to create a separate stopped project. Its Brief carries the original hypotheses and accepted proof. The new theorem still needs verification.

### Upgrading an old family

For a stopped project, `python code/migrate_hybrid.py "path/to/project"` previews the linked family and unfinished work without launching models. Add `--apply` to record the migration boundary. Add `--retrospective` together with `--apply` to queue historical evidence for review on Continue. This can use substantial provider quota on large families. Keep the project stopped while applying a migration.

### Commands and modes

A Hybrid turn can contain several `qed` fences. `help` lists capabilities, `who` shows the roster and `board thread M41` recovers a discussion. `ask @teacher --wait` releases the caller until a reply arrives. `start investigation --with @key_prover` and `start project --mode hybrid` take a question and supporting context. `thread open seminar` takes an agenda. `strategize --independent` requests a fresh reading. `verify` checks a supplied statement and proof or an existing Bank entry. Independent acceptance remains separate from a Board reply.

Tight retains its structured workflow and Loose its continuous prover. In a Hybrid project the Attention Allocator can enter Tight for the original problem. Any Explorer can use `prove` for a distinct Tight child. A child reports evidence or a scoped result to the parent. The human controls consequential decisions in HITL.

### Standalone Loose research

The Loose lead can work independently, give an investigation to a specialist or
request a Tight stage through `qed-tight`. Available stages include literature survey,
strategy map, decomposition, proof, verification and Regulator advice. A full pass
maps routes, takes the leading route through a plan, proof attempt and verification,
and returns the findings to the same Loose round. The lead decides what to pursue
next. The Loose referee still checks the final manuscript independently.

Each branch stores requests and results in `loose/<branch>/tight/`. HITL asks
before dispatch and respects map and plan approval settings. Continue reuses
completed stages. The Board identifies the branch and record. See the
[request format](../prompts/loose/research.md) for the fields agents supply.

### Board communication

A role brief waits for that role to work. A brief addressed to a specific
assignment is saved on the Board and included when the literal address is used,
including retries. The assignment directory includes the route, revision and step
titles or Hybrid question when available. A future address is not reserved.
If Orchestrator action 7 changes purpose, a message to `@key_prover_j7` still reaches
the Key Prover on action 7. If that action never calls a Key Prover, the message
remains unused. Include conditions in advance briefs and put guidance for a
specific new action directly in its question.

Use **Send message** on the Board or type an @mention in the main prompt. Typed
mentions take precedence over the **To** picker. A role such as @key_prover reaches
every active Key Prover in this project. An exact address reaches just that assignment.
If the whole role is idle, one agent replies. An idle named agent answers as that
assignment even if another member of the role is busy. A follow-up goes to the
inbox of the agent already answering. No extra proof work starts from a ping.

Each recipient can post a **live reply** directly on the Board. Look for
**re #** and the number of your message. A role message can receive several
answers. An agent can answer before finishing its work and continue the same
assignment. Reply to that answer to address the same agent.

The confirmation counts inboxes updated. Agents check for messages between steps
and before returning, so a long computation can delay reading. Private calls and
older runners without an inbox keep the message on the Board. Stopped projects
deliver queued requests at Start or Continue, before new proof work. Use **Brief
for Run** for future guidance without prompting anyone.

The **To** picker lists Roles, Agents (with route, step and task) and Groups. **Select on map** opens the strategy map from Discuss: click a route, then the agent
to message. You can also start your message with an exact address. For example, `@key_prover_a8_r3_p1` means attempt 8, revision 3, proof 1.
`@key_prover_j12` is the Key Prover the Orchestrator called in action 12 (`_b2` adds branch 2). A ping uses the role’s configured model. A standalone Board reply can resume earlier Board replies at that address. It cannot inherit a private verification session.

The Orchestrator can invite specific contributors, whole roles or the full family
roster to a Seminar. In HITL you see the participants and estimated call count before
approval. Anyone left out keeps their work available for a later Seminar.

**Routes → Discuss** starts an Interview, a Pollinate round or a Seminar. Choose who takes part,
write the question (optional for Pollinate), and press **Start**. To add an agent, type `@` and part
of its name or route, or press **Select on map**: the routes ring the theorem, and clicking one fans
out the agents that worked on it, grouped as Plan, Prove, Check and Judge. Click an agent to add or
remove it; the numbers give the speaking order. A Seminar's map shows the seats with new work,
including dashed routes of child projects. **About STn** names the selected route at the start of the
question. If the project is stopped, the discussion waits for Continue. You can also type the
commands on the Board and use **Ask**:

| Example | What happens |
| --- | --- |
| `/interview @key_prover_a8_r3_p1 @teacher Which implication is still missing?` | The Orchestrator asks each named contributor, in order. Later speakers see earlier answers. |
| `/pollinate` | Three random contributors share leads from their work. Add a count to change the group size. |
| `/pollinate @teacher @decomposer` | The named agents exchange ideas in this order, then the first speaker responds to the group. |
| `/pollinate 3 Can these two obstructions be tested together?` | Supply an optional topic after the count or list of names. |
| `/seminar @key_prover @teacher Which findings could break this impasse?` | Only the chosen participants present their work, ask selective questions and share one Coffee discussion. The Orchestrator summarizes. A role such as `@key_prover` brings every seat of that role; Discuss also lists single seats, such as one route's Key Prover in a child project. Without names, everyone with new work speaks. |

INTERVIEW takes one call per respondent. POLLINATE uses one call per participant plus one.
A SEMINAR takes three calls per speaker plus the summary. Only agents with new work since the
last seminar can speak; the work of agents left out stays unheard until a later seminar. The Board and Knowledge Bank
keep the replies as provisional evidence. The existing route exchange and SEMINAR are separate.

### Before an autonomous pause

A failed test ends that test. On a route transition the Orchestrator can move to
an untried strategy. If a pause is proposed, the Harness seeks new evidence from
the Teacher and Key Prover, then from a random pollination group. Hybrid can also
commission independent branches. If the impasse persists, an enabled seminar with
at least two contributors gets a chance to find a connection. The Orchestrator
reconsiders after each result. A new test ends this escalation. HITL gates automatic
assignments. A manual seminar request authorizes the full session, which costs
three turns per contributor plus one summary.

A pause appears in the regular Board feed. **Proof → Interim research report**
shows the rationale, recent findings, unresolved gaps and conditions for resuming.
Reports are Markdown files under `research/interim/`, independent of the final
proof summary. A user stop, quota brake or loss of authorization never requires
additional consultations.

### Review architecture changes

**Flow** in **Activity** opens on live Harness activity. Select the whole family, just the current
project, or one linked subproject. Double hexagons represent projects. Click a node to inspect it.
Drag to pan and use the wheel after clicking the canvas to zoom. **Full screen** keeps the stage bar
available. Use **Review** to pause the view, scrub, change speed or replay from the beginning.
**LIVE** catches up with arrivals. Reviewing never pauses the Harness. Long gaps are compressed.

- **Chat** searches Board messages and calls by text, tool or speaker. **Timeline** shows when each agent worked.
- **Files** shows recorded artifacts. Select an address to inspect its authors and the available
  Board message, bank entry or file preview. File previews use the current project contents.
- **Usage** shows provider receipts through the selected point. Input and output tokens accumulate across calls.
  Missing prices stay unknown. A receipt without a matching agent still contributes to the total.
- **Export** saves the selected scope as a Flow JSONL event log. It may contain private Board text,
  assignments and artifact names. **Open JSONL** replays the file locally. Choose a session in the
  selector if the log contains several. In browsers with a local file picker API, **Watch JSONL**
  follows appended lines until you stop watching or leave the view. Imported logs cannot open project files.

The view is based on [Agent Flow](https://github.com/patoles/agent-flow) by Simon Patole.

The rail beside **Activity** lists the Orchestrator's decisions, newest first, under the one it is making now.
Click a decision for its reasoning, research handoff, linked notes and completed assignment. A saved decision can precede execution when
the project reaches a checkpoint. The Orchestrator can leave an observation while deciding
its next action. It has no Harness action for source inspection or Git changes.

The **Methodologist** card below it is available in every research mode. **Read review** opens
the latest review, its agent observations and proposed Harness changes. When the project
family is idle, **Run review** spends model quota on a retrospective. The Methodologist
uses the Architect category by default. Pick a different model or reasoning effort in
the per-agent settings. It gets a project-local sample of recent calls, usage, Board
messages, Knowledge Bank entries, judgments and agent observations. It receives no
authority to steer, close, start or stop research. Reports cite the records used,
distinguish mathematical gaps from process failures and include trade-offs and a test plan.

- **Automatic Methodologist reviews** is off by default. Enable it before the next launch
  to request a review after a conclusion or Safe Stop, or when five new observations
  have accumulated by an idle checkpoint. A single review covers overlapping triggers.
  The backend checks for eligible launches even after a restart. A failure requires
  a fresh request or new trigger. HITL always requires **Run review**.
- Each review uses one call with a supplied snapshot. The Methodologist can recommend simpler working practices. Its output is advisory.

Observations and dated reports are in the project’s `methodology/` directory.
They stay separate from the Knowledge Bank and proof verdicts.

## How the regular pipeline works

QED takes a LaTeX problem statement, orchestrates multiple LLMs to search for a proof, verifies the proof through multi-phase checking, and iterates until the proof passes or retry limits are exhausted. The final output is a rigorous natural-language proof with citations and a summary of the entire proof effort.

The pipeline runs in three stages: literature survey (Stage 0), the decomposition prover (Stage 1), and the proof-effort summary (Stage 2).

The literature survey, decomposer, and prover share the mathematical guidance in [`prompts/shared/mathematics.md`](../prompts/shared/mathematics.md).

**Easy short-circuit.** During Stage 0, the survey agent classifies the problem as Easy / Medium / Hard. If the classification is **Easy**, the survey agent writes `proof.md` directly and the pipeline exits — Stages 1 and 2 are skipped, so `proof_effort_summary.md`, `summary_log/`, and `decomposition/` are not produced. Medium / Hard problems run all three stages.

## Research controls

The Orchestrator decides how much work to spend on each strategy in every mapped Tight
project, including saved projects. Counts of plans, edits and retries record history.
In **Settings → Research and quota**, set a weekly reserve for each model you want
to monitor. Reaching one configured reserve requests Safe Stop Now across the project
family. An empty reserve leaves that model without a weekly threshold.

In **Settings → Agent models**, Teacher and Connector follow Librarian.
Cartographer, Lemma Verifier and Adversarial Reviewer follow Architect.
Evidence Extractor follows Worker. Loose Researcher follows Strategist.
Override each model and its effort separately. SEMINAR uses each speaker's assignment.

The root project's **Family Orchestrator** reviews spending for all descendants after judged
attempts and during long repairs. Local Orchestrators choose proof routes. A funding pause
holds the parent slot for review on Continue. A release lets the parent move on with
the delegated claim unresolved. See [Spending decisions](research-design.md#spending-decisions).
The **Teacher** answers questions across attached projects. Agents can consult
the Teacher and run Python and SQL as often as needed within an assignment.
When a child closes, look in **Routes → Knowledge Bank** or the parent Board
for the Teacher's briefing to the Family Orchestrator. It covers the strongest findings,
failed tests, effects on other routes and when to revisit the problem.
The **Cartographer** identifies shared assumptions.
On the Overview graph, choose a Cartographer map (one per attempt) or **Proof only**.
Only links between two proof steps are drawn: a short labelled arc, as in “STEP5
sufficient → GOAL”, thicker for higher confidence and red for a contradiction. A
dotted ring marks a step the Cartographer has other notes about. **Notes** opens
every link as a sentence on the right of the map, with its evidence and the
suggested test; hover a note to light the steps it is about. Even a high-confidence
link requires a separate proof check. Each project shows its own maps to keep step
numbers local.

Open **Overview → Notes → Plan repairs** to compare revisions. The Cartographer reports
the prior obligation, what remains, the strongest reusable result, and the new implication
or missing argument. The local Board and the Family Orchestrator receive the report.
The Orchestrator sees the latest comparison for each project and strategy on its next
review. A label of **appears resolved** still needs independent verification.

**SEMINAR** and **Adversarial** are on by default under **Settings → Research and quota**.
At a stall or a random opportunity (10% per regular review), the Orchestrator can invite
contributors across linked projects. Provers from unsuccessful branches present first.
Each participant gives a brief talk (aim for 100–150 words). Then everyone reads all
talks privately and can ask questions, contribute or pass. One global Coffee discussion
follows. The Orchestrator summarizes the lessons. With eight people, allow up to 25 calls.
See [Family seminar](research-design.md#family-seminar) for details.

To allow one specific Loose test in a Tight slot, enable **Loose subprojects in Tight mode**.
With multiple strategy slots also enable **Parallel Loose subprojects**. Both controls
start off. See [Research decisions](research-design.md) for approval and stop behavior.

## The proof cycle

In Tight Mode a strategist panel maps the routes to a proof, a decomposer plans
the chosen route as a graph of claims, key and detail provers write the proof,
cheap screens and full verifiers check it, and a regulator decides what to do
on failure. Loose Mode gives one warm frontier session the same tools and an
independent referee. Each stage is described in the
[architecture guide](architecture.html).

**Connector** is on by default. Family comparisons also cover research assignments,
failed checks, partial results, seminars and linked children at research checkpoints.
These leads are advisory. Only the Orchestrator can fund a follow-up.
The Teacher summarizes evidence, uncertainty, refutations, untouched results and ownership.
The following example describes the additional live alerts in Tight Mode. Use **Settings → Research and quota → Connector**
to turn alerts off for the current project or in the defaults for new projects.
Orchestrator checkpoints and saved work remain available with alerts off.
Suppose ST1 stalled on a parity argument. ST3 later computes something relevant.
A private monitor compares the saved work with the gap on ST1. The worker on ST3
receives no prompt to look for a connection. The Orchestrator immediately reviews a
concrete match and can dismiss it, bookmark it, request a check or return to ST1.
An active ST1 receives a private lead. Otherwise switching waits for a safe
boundary and, in HITL, approval. ST3 appears under **Routes → Paused**.
After the detour, the Orchestrator considers ST3 before assigning that branch another
strategy. It can resume the saved step without spending a fresh plan, or explain
why to defer and consider ST3 again later. Other branches keep working.
An explicit operator instruction to abandon a route still retires it.

Before either REFRAME or EXPAND adds routes, the Orchestrator reviews gaps and bookmarks.
A return needs a new mechanism and a first test. An explicit operator request still convenes the panel.
**Cross-pollinate strategies** separately enables broader exchange on later plans
when both routes have a judged result and gap. It defaults to off.

### On-demand planning

Any agent can pause its assignment for private advice. Send one block as the entire
intermediate response. Put the exact assumptions in the question or context. A private
`resume` note helps the caller pick up the thread.

````text
@decompose
```qed-decompose
{"question":"Does proving B for minimal counterexamples suffice for A?","context":"A, B and the proposed reduction…","resume":"Check which quantifier is missing."}
```
````

The Decomposer returns dependencies, a gap, a proposed revision and a test.

````text
@strategize
```qed-strategize
{"question":"How could we bypass the assumption of uniqueness?","context":"Exact statement and failed attacks…","seat":2}
```
````

Omit `seat` to ask all configured strategists independently. Each seat costs a separate
call on a cache miss. One numbered seat (starting at 1) is enough for a single perspective.
Each proposes a mechanism, rationale, test and reason to abandon it. The original agent
resumes with the replies. These requests grant no proof credit and cannot edit a plan,
publish a route or launch a branch. A Board mention is a separate conversation.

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
Only a separate Orchestrator assignment requires human approval in HITL. Neither private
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
If a Hybrid mailbox verification reaches a checkpoint during Safe Stop, QED
queues it separately so the researcher can finish without polling for the
answer. The queued check runs after Continue or after the stop is cancelled.
The result arrives on the Board without resubmission.
If Safe Stop defers a Hybrid mailbox verification, Continue runs the saved
request with its original proof and dependencies. The requester receives
the result on the Board even if their turn has ended. A queued receipt
means the check is pending and needs no manual resubmission. Workspace
drafts and guided pipeline checks follow their own review paths.
Private reviewers cannot request further reviews themselves.

For a tagged plan or proof, conclusive results can enter the route’s bank.
A panelist gets a private reply without creating a proof attempt. When a
whole proof fails, including at a cheap screen, QED also tries to verify
proposals with exact supporting passages. Missing evidence, unsupported
dependencies and circular arguments leave claims open. The full theorem
still needs its own verification.

**Repair decisions.** The Regulator chooses a mathematical repair. The Orchestrator reviews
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

Use the Brief to tell the Orchestrator which constraints matter to which agents. For example,
`@teacher Track which reductions assume planarity.` The Orchestrator can also relay guidance on the Board.
Recipients read it on their next scheduled turn. On **Activity**, each role square counts that role's agents.
Click a square to see its agents working now, including Loose research and the three SEMINAR blocks.
In the Bank, filter by **Research questions** or **Questions without a linked test**.
Use **Questions with unfinished tests or open premises** for work worth revisiting.
Expand a question for the evidence, why it matters and any linked investigations. Copy the qualified
ID to refer to it in a message. A volunteer can be the eventual tester or advise someone else.
See [how to record a finding](research-design.md#residency) and [how to commission a test](hybrid.html#questions).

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

### Asking the Orchestrator to change the run

In tight mode, message `@strategist` on the Board and say what you want. When you ask, the Orchestrator can:

- **Gather the panel**: run a REFRAME (question the assumptions the failed routes share) or EXPAND (add routes) round now, whatever the stagnation count or the caps. For example: *Gather the strategists one last time and rethink the plan.*
- **Move a branch to another step**: revise the current plan, start a new plan, write a new proof of the current plan, or verify the current proof again from scratch. The branch first finishes the agent call it is in.
- **Change a setting** such as branch count, panel size, Auto or HITL approval, or the stagnation review interval.

The Orchestrator acts only on your request, never on its own; the pipeline's own Orchestrator calls do not offer these controls. The Harness checks every action against the same bounds as the settings screen and posts what it applied, or why not, on the Board. If the project is stopped, rounds and step changes wait for Continue. To switch a branch to another strategy, ask the same way; that uses the existing strategy change.

### Delegating a blocked theorem in tight mode

For this specific blocked-step path, only the **Orchestrator** (`@strategist`, the Orchestrator) can authorize a blocked-step delegation. Panelists, decomposers and provers should record the exact missing statement, failed repairs and counterexamples. The strategy judge must mark the latest attempt **BLOCKED**. An untried, active, refuted or simply exhausted route is ineligible.

**When a child is worth the cost.** The judge must identify a theorem-strength gap at level 5 and explain why one saved step carries almost all the remaining difficulty. Assuming that step, the rest of the route should follow by concrete deductions and routine checks. The Harness checks that the plan connects the step to GOAL. The Orchestrator then independently explains the reduction, the work left and why cheaper repairs failed. These reasons appear in the handoff before approval. If the step is incidental, other major gaps remain or the reduction is unclear, the branch moves on. Its judgment records what could justify a later revisit. A workspace failure, routine calculation or restatement of the main problem is ineligible.

To disable this feature, set `decomposition.subprojects.enabled` to `false` in the project configuration. Loose mode and standalone terminal runs do not initiate automatic reviews.

**Board messages while stopped.** QED queues direct questions, @mentions, replies and
Board posts for the addressed project. You can cancel a pending item on the Board.
Messages do not start a run. On the next launch, including automatic quota recovery,
QED delivers them in order before provider checks, proof calls or new delegations.
Direct questions wait for a reply. Board-only posts go into the recipients’ inboxes
without buying a reply. If delivery fails, startup stops and the pending item stays
available for retry. A child’s queue waits for the child’s own launch.

**Revisit a historical blocker.** In **Routes**, open the blocked route and choose **Ask the Orchestrator** next to its blocked step. QED sends the request to the Orchestrator, or queues it for Continue while the project is stopped. To add your own reasoning, address `@orchestrator` on the Board instead, for example,

```text
/subproject ST1 STEP8
Revisit the forced pairing case. Include the 46-vertex counterexample to the
shortest-splice shortcut and isolate the remaining selection lemma.
```

Replace both IDs with those from your project. QED reads the blocked strategy's own last attempt and revision. The same evidence is required for a Board request or a HITL approval. Older judgments without a recorded reduction cannot start a new child. Already running children can still return their results. In Auto an explicit request such as “Return to ST1 and spawn a subproject for STEP8” follows the same checks as the command. The command never restarts the parent or replaces a newer assignment.

**Approval and cost.** Each review uses the Orchestrator model. Each child is a separate run using your quota. HITL always shows the proposed theorem and handoff for **Approve & start** (or **Approve for Continue** while stopped) or **Decline**, even when map or plan approvals are disabled. Switching to Auto leaves pending decisions pending. Auto asks first for repeat work, a concurrent child, a delayed request, a quota warning, an external project, or after three automatic launches. Discussion alone cannot authorize a launch. QED rechecks the saved handoff and current mode on Continue. Time deliberately spent waiting for Continue does not count as a launch delay.

**Concurrent strategies.** A delegated theorem uses its originating branch’s strategy slot, including when you revisit an earlier blocker. With **1 strat**, a child proving ST1 STEP8 and the parent working on ST2 take turns. An active parent call finishes before the child starts. The parent keeps ST2 assigned and waits before its next strategy call until the child returns a result, stops directly, or is released. With more slots, unrelated branches continue. Nested delegations pass the same slot down the tree. An attached child runs one branch. Finish or release a delegation before removing its slot. This limit applies to strategy work. Board replies and final writeups can still use quota independently.

**While the child works**, the parent holds its branch slot and waits without using
a model call. Each child needs a live parent, a reserved branch and the original
delegation at every level of the tree. A paused child can continue from its own
entry only while those conditions hold. When an ancestor exits unexpectedly, QED
stops the affected subtree. Completed results remain on disk for the parent to check.
**Release child** archives an inactive handoff and frees the slot.

**Where the family shows.** A live delegation is one row above every view: the parent's row for each child it is waiting on, and a child's row for its parent. **Details** opens a side panel with the chain, the reasoning, the reports, the statement and the actions left to you: Approve or Decline a pending request, Cancel a queued one, Release a child, Resume a stopped one, and Open the other project. Once a child closes, it moves to its route in **Routes**, marked by a **child** badge on the route card. Budgets and retries belong to the Orchestrator and the Family Orchestrator. To ask for more plans or another route for a child, ask `@orchestrator` on the child's Board.

**When a child runs out of strategies**, open the report under the parent’s subproject entry to see partial results and gaps. The parent Orchestrator gets a Board notice. In Auto, a child paused by an older cap can resume from its checkpoint to try the remaining routes without a new grant. Once the child has no eligible route in Auto, the branch resumes with the step **unproved**. No refutation is inferred. If either project uses HITL, the branch waits for you to continue or stop the child.

**Waiting and Stopped.** A live parent shows **Waiting** when children occupy every configured strategy slot and no parent proof calls are active. It resumes automatically as slots are released. Stop remains available. A stopped parent still requires Continue. A branch waits for the child it delegated to. If the branch has since moved to another route, a returned proof appears on its route in Routes, where **Revisit ST1** puts that route first for the next free assignment.

**When a child finds a refutation.** A child agent can send a `board-post` to `@orchestrator` with `type: info` and `refs: parent-refutation`. Include a reproducible contradiction or counterexample, the hypothesis checks and the precise dependency on the parent route. The child Orchestrator independently checks it with the configured Orchestrator model. That review uses model quota. A failed example or a hard proof does not justify stopping.

If the Orchestrator confirms the finding, QED requests Safe Stop for that child and its attached descendants and alerts the immediate parent Orchestrator. After the stop, QED rechecks the delegation, retires only the original blocked attempt’s strategy and saves the reasoning in `subprojects/<request>-refutation.md`. Other strategies keep their assignments. A stopped parent stays stopped. A nested finding goes up one level. Each further escalation requires its own evidence and review.

**Handoff and return.** Each child inherits the parent’s full strategist panel, including each seat’s model and effort, the Orchestrator and the approval settings. The panel proposes and critiques ideas in parallel before the Orchestrator synthesizes the map. A Tight child pursues one strategy at a time. A size change during a panel takes effect between phases. QED keeps completed proposals and refreshes critiques if the peer group changes. The Orchestrator's statement becomes its problem. Its brief links to `human_help/brief_files/parent-context.md` with the parent theorem, constraints, original plan, judgment and excerpts of prior proof work. The parent stores request records and evidence in `subprojects/`. Only a matching verified child result returns a proof there. The waiting branch retries the same strategy with a fresh attempt and must check the proof and hypotheses. For an older strategy whose branch has moved on, choose **Revisit ST1** after the proof returns to prioritize it for the next free assignment. Existing assignments and overall budget stay intact. The parent still needs its own verification.

### Nested subprojects and stopping a branch

A child can have its own blocked theorem. Its Orchestrator can delegate that theorem to a grandchild under the same rules. The parent branch waits for the child, and the child branch waits for the grandchild. Each proof returns one level at a time. QED checks for repeated ancestor statements and asks for approval beyond three generations of automatic delegation. There is no hard depth limit. HITL applies at every level.

- **Stop a subproject directly** to return the unresolved step to the waiting branch. The dialog names the parent strategy and explains the effect. When the stop takes effect, QED tells the parent Orchestrator on the Board and resumes the same strategy from its saved attempt in a new attempt slot. The branch gets no proof credit. If the parent itself is stopped, the branch resumes when you continue it. If the original branch has moved on, use **Revisit** to prioritize the historical strategy.
- **Stop a parent** to apply your choice to its attached descendants, including grandchildren. Immediate Stop interrupts active calls. Safe Stop allows active calls to checkpoint, and fails before issuing any stops if a live runner cannot accept it. Only the initiating project can abort the group, and only until one member commits. If a parent requests Safe Stop while a child’s stop is pending, the parent takes control. The child’s old Abort button can no longer cancel the stop. A stop inherited from a parent preserves the dependency. Use **Continue** on the parent to resume the attached projects that took part in the same Safe Stop. The button shows the number of children that will resume. Projects stopped separately, completed projects and approval or quota waits keep their own state.
- On new Hybrid and Tight launches, the runner keeps stop requests outside the project in per-user QED control storage. During ordinary Safe Stop the Orchestrator finishes its current call without a stop prompt or pending marker in its workspace. Standalone Loose Provers retain the explicit save-and-stop protocol.
- **Safe Stop entire project tree** in a child’s Stop dialog pauses the family together. Continue from the top parent.
- **Restore a stopped child** from the parent’s Subprojects section. Choose **Queue … for Continue** if the parent is off, then **Continue**. With the parent running choose **Resume**. QED checks the original evidence and reserves the original slot before the saved child resumes. Other attempts keep their files. If the strategy has already been retried, the Orchestrator must assess the newer attempt.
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

### Following investigations

Open **Routes → Knowledge Bank**. Filter **Open investigations** for current questions or **All investigations** for the history. Each question shows the owner, authority, routes, proposed test, expected consequences, stop condition and reports. Expand **Family dependencies** to search the Cartographer's links across attempts and revisions. A completed assignment can still leave a mathematical claim open.

Use the Board to ask the Orchestrator to investigate a Q ID, pause it or reassign it to an exact address. A message provides guidance. The next Orchestrator decision authorizes work. See [Research ownership](research-design.md#research-ownership) for the approval and recovery rules.

### Methodologist follow-ups

The Methodologist can attach a one-time listener to its advice or PASS. For example, `listen settled 12 17 --wake` with a question on the next line requests another review once both investigations have ended. `current`, alone or beside numbers, selects the numbered unfinished investigations at registration. Pauses and restarts preserve the selection. Adding `--unless-peer` skips the review if the selected work initiated a direct peer request, invitation or investigation. A listener schedules advice only. It cannot assign work or change the research plan.

### Three ways to stop

- **Safe Stop** waits for active calls and saves their work. Ordinary Tight and Hybrid calls receive no stop message. Loose keeps its existing progress-saving protocol.
- **Safe Stop Now** also broadcasts a wrap-up request to all active projects in the selected tree, including the Orchestrator. A tool-enabled call is asked to check its own temporary message file between substantial steps. A provider turn cannot be forced to read it. Isolated reviews and calls without tool access may run to completion. No process is killed. The pending operator stop can be withdrawn by the initiating project until the first commit. Cancelling posts a follow-up on each affected Board and replaces the wrap-up request with **CONTINUE** for calls that received it. Agents are asked to check again before returning early. A call that has already finished stays finished.
- **Immediate Stop** terminates the selected processes and can lose unsaved work.

A configured weekly brake requests **Safe Stop Now** across the family. The automatic brake takes precedence over a pending manual stop and cannot be withdrawn while it is stopping the family. Change the reserve or wait for reset before resuming. Calls in flight may consume further quota. A crash still invokes ordinary Safe Stop for surviving workers.

## Independent Hybrid investigations

Opening Explorers sets the starting population. To be considered later, an idle colleague can declare an interest with `specialize` and a topic on the next line. The Field Synthesizer can recommend colleagues. The scheduler uses [open questions](research-network.md#open-questions) to fill available capacity, creating an Explorer only if there is no eligible match. An investigation listing several questions is one invitation to choose a line of inquiry. Its recipient may decline. HITL asks for approval first.
