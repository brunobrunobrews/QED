# Research decisions in QED

[Flowchart, chapter 11](architecture-map.svg#part11) · [Running proofs](guide.md)

The Orchestrator asks how to prove the theorem first. Its second question is which observation
would teach us enough to change our next move. The same questions apply to subprojects.

## Who knows what

In [Hybrid mode](guide.md#hybrid-mode) the root Orchestrator owns the agenda.
The Harness persists the selected action before dispatch. HITL gates spending actions, and
the existing Safe Stop, quota and proof checks stay in effect. Conversations save the draw
and each answer so an interrupted panel can resume with the same participants.

During an assignment an agent can return a fenced `qed-ping` block with
`{"to":"teacher","question":"Which assumption failed?"}` or a `qed-pollinate` block with
`{"n":3}`. Add a `question` if a particular topic would help. An Orchestrator can use `qed-interview` with
`{"agents":["decomposer","key_prover_a8_r3_p1"],"question":"What remains open?"}`.
The caller resumes with provisional replies. A fenced `board-post` can brief a future
address without calling it. Independent private checks keep their evidence isolated.

| Role | Trigger | Authority |
| --- | --- | --- |
| Cartographer | Before strategy work, after independent proposals in a panel, and after a new or revised decomposition | Record dependencies and suggest a discriminating test. |
| Teacher | After an attempt judgment, when a child closes, or on a `qed-teacher` request | Explain findings, hypotheses, failures and conflicts, citing the source project. |
| Connector | A saved finding matches a concrete gap on another route | Send a private lead to the Orchestrator. The saved switch remains `parallel.lightbulb`. |
| Local Orchestrator | A lead, a paused route, a proposed panel round or an essential blocker | Choose the mathematical route, investigate a lead or propose a delegation. |
| Family Orchestrator | Judged transitions, periodic repair reviews, delegations and separately funded research | Allocate effort across the entire tree against the original theorem. HITL retains its approval gates. |
| Verifier | A proof or an explicit lemma check | Assess mathematical evidence under the stated hypotheses. |

The Cartographer distinguishes necessity, sufficiency, equivalence, generalization,
weakening, contradiction, alternatives and suggestions. Low, medium and high confidence
describe the proposed relationship. Even a high-confidence arrow needs mathematical
justification. For example, if three strategies depend on a coloring claim, check
whether each needs the full claim before funding a child to prove it.

During the same mapping call, a revised plan includes its previous decomposition and available
proof evidence. A fresh attempt can use the prior attempt on the same strategy when proof evidence
exists. The Cartographer compares quantified obligations across step renumbering. It labels a change
as strengthening, weakening, an apparent resolution, a reformulation, incomparable or unclear.
It explains the evidence, surviving result and missing inference. QED checks both step IDs and
retains revision history in the attempt map. A directed Board post goes to the local project and,
for an actively linked child, the family root. The latest comparison per project and route is included
in the Orchestrator’s next review even after other Board traffic. Replaying the same report is
idempotent. No extra Orchestrator call, proof verdict or scheduling change follows from a label.

The Teacher and **Routes → Knowledge Bank** use the same family view. QED assembles it on demand. It reads the local lemma stores,
judgments, dependencies, debriefs and experimental results of reciprocally linked
projects, including nested children. It ranks matching records by shared terms and
qualified IDs. Releasing the link removes access through that link on future searches.
Reports already sent remain in history. Independent projects have no shared Professor.

When a child returns a proof, reports a refutation, stops independently or finishes
without a proof, the parent Teacher reviews the child's work across attempts. It
records what survived, what failed, applications to other routes and a test that
would justify revisiting the problem. The briefing appears in the Knowledge Bank
and goes to both the immediate parent and the Family Orchestrator on their Boards.
Family spending reviews include the three most recent briefings. Older ones remain
searchable while the link is intact. Large reviews list omitted source IDs.
A family Safe Stop preserves the delegation. The Teacher runs on the parent's
released branch, so a stopped parent waits for Continue. A finished briefing
survives interruptions and delivery resumes without a second model call.

Agents may repeat Teacher, Python and SQL requests as needed. Each request
uses one fenced block and returns control to the agent for another model turn.
Quota brakes, Safe Stop and the individual computation safeguards still apply.

```qed-teacher
Which hypotheses did the failed parity argument use? Is there a counterexample?
```

Local lemma numbers can repeat. A source ID includes its project. Check assumptions
and establish the result locally before citing it. Teacher advice, graph edges and
Loose findings cannot promote a lemma. Use the On-Demand Verifier for a proof check.

## Residency

Every working agent can pursue a useful detour within its assignment. An obstruction,
failed test, conditional result or narrower theorem is a legitimate research outcome.
The agent should say what it could not establish and still return the artifact or
failure report required by its role. Independent reviewers remain isolated.

Append a note outside the normal output to preserve it without another model call.

```qed-finding
{"claim":"Parity holds on this subfamily","conditions":"Even cycles","evidence":"Pair opposite vertices","next":"Test the odd case"}
```

The Harness attaches the caller and available attempt information, deduplicates
identical notes and keeps them provisional. The Teacher can retrieve them across
attached projects. **Routes → Knowledge Bank** searches the full family view. Filter by verified
status, research and judgments, or the current project. A note cannot approve a proof or redirect work.
Residency itself starts no additional agent. A separately commissioned Loose revisit
of a saved attempt requires the permissions below.

## Spending decisions

The top project's Orchestrator is also the **Family Orchestrator**. Each attached project keeps
its own Orchestrator for proof tactics and route selection. A grandchild consults the same
Family Orchestrator as its parent. Each consultation uses the root's configured Orchestrator
model and effort. The requesting project supplies the execution slot and records the
usage. The root stores review receipts under `research/allocations/` and shows
descendant decisions on its Board. One family spending review runs at a time.

Reviewers see the original theorem and brief, the chain of reductions, relevant
Teacher debriefs and Cartographer dependencies, current commitments, recent decisions
and outstanding mathematical questions. A top-level delegation uses the existing root Orchestrator call. A
deeper delegation needs a separate authorization with a stopping condition.
The same authority commissions SEMINAR and bounded Loose research and decides
whether a follow-up is justified. Routine proof edits stay within the current assignment.

* **Pause** saves the child's checkpoint and holds its parent's slot. Continuing a
  funding pause asks for a new test and stopping condition before resuming proof work.
  An ordinary cooperative Safe Stop preserves the existing authorization.
* **Release** ends a delegation once the child has safely stopped. The parent can
  move on with the claim unresolved. A proof or confirmed refutation has its own
  return protocol. A manual child stop still follows the operator stop rules.
* If either the root or the requesting project uses HITL, an experiment, nested
  delegation or release requires operator approval in the requesting project.

All mapped Tight projects use Orchestrator reviews, including older saved projects.
The Harness derives this policy from the proof mode and strategy map.
Plans, edits and proof retries are actions recorded in history. Their
counts cannot end an Orchestrator-managed run or force a rewrite. The Regulator diagnoses
which repair fits the mathematical failure. The Orchestrator decides whether further
spending makes sense. Approval gates, concurrency, stop requests and a lack of eligible routes still
apply. A verified theorem counterexample remains a reason to end the search.

Set weekly model reserves under **Research and quota**. A hit triggers Safe Stop Now across the
attached tree. Active calls may finish past a reserve. Without a configured brake or
a usable provider reading there is no guaranteed weekly reserve. The UI watchdog
keeps meter readings on the operator side. The Orchestrator weighs progress and duplication
without a quota feed. The Harness still stops the family when a configured threshold is reached.

**Weekly quota remaining** is the percentage left in the provider’s seven-day
window. The Harness shows the reset time when available. Codex models share the
account percentage from the latest valid local usage event. Other providers
require a per-model entry in `~/.qed/weekly_quota.json` with `remaining` (percent)
and `reset` (Unix time in seconds). A 40% brake triggers at 40% left or less.
This includes usage outside the project.
Running without the watchdog does not provide live weekly enforcement.

The Orchestrator reviews a transition after a judged attempt and every `review_every`
unsuccessful proof checks in an attempt (default 3). A pending route switch or an
accepted return to paused work takes precedence. The review includes family usage,
missing readings, active commitments, the last test and relevant mathematical evidence.
Token totals and reported costs are observations. A missing reading is never free work.

To continue, the Orchestrator must identify what changed, the cheapest useful test, the
stopping condition and why the cost is justified. It can continue a viable route,
allow rotation, request a specific route change,
commission an allowed experiment or pause this run. A malformed answer or an unchanged
repeat of the previous test on the same line pauses for operator review. Continuing
acknowledges that checkpoint. Completed decisions are stored under `research/` so a
restart does not automatically purchase the same review again.

## Focused research

The following two switches default on. Ordinary exploration stays with the
strategists and provers. No extra agent is scheduled just to generate more ideas.

**Adversarial** lets any working agent [request a private counterexample
search](guide.md#on-demand-counterexample-search) in either harness mode. This
is available independently of lemma verification. The Orchestrator can also commission
an adversarial test at a review. A failed search leaves the claim open.

**SEMINAR** is available to the Orchestrator on a stall or with a 10% chance at each
other review. The existing stagnation window defaults to three judged attempts
without improvement. The same gap on two consecutive judgments of a route or the
same failure report on successive proofs of a revision also signals a stall.
These checks happen at the existing review points. The draw is stored before
the Orchestrator call. Continue cannot reroll it. Set `decomposition.research.seminar_chance`
to a percentage from 0 to 100. Zero keeps stall opportunities only.

For either Orchestrator assignment the Orchestrator must explain what ordinary work would miss
and name a deliverable, a decision it affects and a stopping condition. Auto permits
one assignment in the current branch slot. HITL asks first.

### Family seminar

The Harness freezes the roster and shows the cost before approval. Agents with
new work since the previous family seminar attend, including each numbered
strategist. Provers from unsuccessfully closed routes or branches speak first.
A prover’s identity includes project, branch and strategy so a shared model need
not collapse different failed approaches into a single report. When available,
the prover gets the saved argument and judgment. These are fresh calls with
saved evidence. They do not reopen old provider conversations or restart a branch.

1. **Presentations.** Each speaker chooses a result, an obstacle and a question.
   Aim for 100–150 words. Prepare independently before seeing any other talk.
2. **Q&A.** Each peer privately reviews every presentation in one call. Responses
   identify a specific talk. Questions, corrections and contributions are optional.
   A silent pass counts for resumption and never appears in the public transcript.
3. **Coffee.** One shared conversation follows. Everyone sees the talks, public
   replies and previous Coffee remarks, and gets one turn to connect ideas or respond.

The Orchestrator closes with an advisory summary and a concrete next test. The cost is
up to **3N + 1 calls** for N contributors, including the private reviews. A family
can hold one seminar at a time. The host saves progress after each turn and
checks membership, authorization, steering and stops. The branch receives the
summary. The Knowledge Bank retains the provisional public transcript. A seminar
cannot authorize a switch or confer verified status.

Disable a mode to withdraw an active Orchestrator assignment.

## Bounded Loose work

Both switches start off, including in newly created children. The operator can
revoke them during a run. In one slot, **Bounded Loose research** allows a focused revisit of saved work. With multiple
slots, **Competing Loose research** must also be enabled. A competing test occupies
the requesting branch's slot while other Tight branches can continue.

The Orchestrator supplies a question, deliverable, decision it could change and stop condition.
Auto permits the Orchestrator to authorize it. HITL waits for approval. The Loose Prover model
receives an isolated assignment with selected evidence. It can request one small
calculation per response. It cannot edit project files or delegate. Work ends on
revocation, reassignment, no useful result or a supervision timeout (90 seconds per
call by default, including queue time). A concrete unfinished test can earn one more
call after a positive Orchestrator review. Results remain provisional.

Each specialist inherits its role's model and reasoning effort unless the user
overrides it in **Settings → Agent models**. SEMINAR honors those assignments.
The Orchestrator uses its configured strategist model.

## Research ownership

[Flowchart, chapter 13](architecture-map.svg#part13) · [Editable prompts](../prompts/investigations.md)

### One Knowledge Bank, two ways to follow work

The mathematical graph follows statements, assumptions and relationships across revisions. The ownership tree follows who commissioned a test, who owes an answer and whose decision depends on it. A single statement can support several routes. Several investigators can test the statement in different ways. The graph can include contradictory or speculative links. A task has one accountable owner at a time.

The Cartographer keeps the existing eight relations and confidence levels. On new mapping passes QED archives superseded maps in `research/maps/`. Exact statement and assumption text determine a C identifier. If no independent assumptions are supplied, the step inherits the project, attempt and revision as scope. Reusing a STEP number therefore cannot merge unrelated claims. The family projection combines exact matches from reciprocally linked projects. A proposed equivalence is an advisory edge. It never merges proofs. Legacy maps remain readable. An old map that was already overwritten cannot be reconstructed by the index.

The Teacher retrieves these claims, investigation reports, dependencies and existing lemma evidence from the same Bank. The Connector still looks for a concrete bridge to a stalled route. The Family Orchestrator decides what deserves investment. The Methodologist can inspect decision histories for repeated work and failures to integrate results.

### From a question to an accountable assignment

In Hybrid, the Orchestrator follows useful insights for as long as needed.
The handoff cue is a distinct mathematical question with an owner and a decision
it could change. A researcher can request that handoff in Activity. The Harness
records explicit acknowledgements and counts its own tool calls. The Methodologist
can use this history to identify repeated work. Elapsed time never triggers a handoff.

In standalone Loose, the lead can commission an investigation using the same
orders. It can also use a single Tight stage or a Tight pass as an input to
its own round. See [Standalone Loose research](guide.md#standalone-loose-research).

1. During mapped work, a contributor may add a `qed-question` block. Private reviewers have an optional JSON proposal field. Include a quantified claim, assumptions, the test, why it matters, the consequences of success and failure, and an observable stopping condition. This creates a proposed investigation. It spends nothing by itself.
2. A Hybrid Orchestrator can choose **investigate** or send existing investigations to **branches**. At a Tight repair or route checkpoint the Family Orchestrator can attach orders to **continue**. HITL reviews the order before execution. A scope and reason are required. The discoverer owns the question by default when it is an eligible specialist. A new owner may be a role or an exact agent address.
3. **Direct** owners work personally. **Delegated** owners may recruit bounded helpers. **Autonomous** owners may also split work among other specialists. A supporting job inherits the same purpose and routes. It must reference its parent, repeat the scope, explain the dependency, and explicitly exclude speculative expansion. The parent must explain what it has learned before splitting. A child may organize further work if granted autonomy. At the configured review interval, inherited authority narrows to delegated. Further expansion can be commissioned in a new decision.
4. The Harness assigns approved jobs by priority, using the existing specialist models, workspace and Board. A free worker can start another authorized question while unrelated siblings are still busy. Once a team's reports arrive, its owner integrates them. The parent receives the full results. The Orchestrator sees the report at its next decision. A branch can investigate an example, an obstruction or a missing implication without creating a strategy.
5. An investigation can be proposed, authorized, active, waiting for supporting tasks, under review, blocked, paused, resolved or obsolete. **Resolved** means the investigation ended. Only the independent checking paths can verify a lemma or a proof. An owner may report a conditional reduction, a scoped counterexample or an inconclusive test. Each is useful when it changes a decision.
6. The Orchestrator may pause, reassign, resolve or retire an investigation. A repeated investment needs an explanation of what changed. Retiring the last explicitly supporting route pauses the work and inherited tasks on reconciliation. A surviving route preserves the shared objective. Claims and evidence remain available. Relevance and the strength of a mathematical implication require judgment. The Harness checks structure and authority.

### Storage, limits and recovery

Each project stores its local decisions, test IDs, owners, scope, reports and execution receipts in `research/investigations.json` under a file lock. The queue is a view of authorized tests. It has no independent service. Exact repeated tests collapse within their scope. Related questions in other projects retain separate ownership and are visible in the family view. Review the family history before commissioning overlapping work.

A waiting owner uses no provider slot. Active Harness provider calls compete for the family root's `max_concurrent_agents` slots, separately from strategy and subproject reservations. The OS releases a slot on process exit. A launch-scoped claim prevents stale results from taking control. Interrupted batches reuse completed reports, including identical completed helpers for that mandate. In mapped Tight and Hybrid runs every helper request must name a distinct test, its purpose, the decision under each outcome and a stopping condition. Ordinary ad hoc assignments retain their configured helper limits. The Knowledge Bank labels reports with outstanding premises as conditional evidence. Owned work can request further rounds with a distinct test and explicit integration of previous evidence. Direct owners and owner integration turns cannot recruit helpers.

Promotion uses the existing Orchestrator subproject request with an optional `investigation` ID. It requires the same stalled claim and route. Its owner, reports and assumptions accompany the parent packet. All previous tests of centrality, branch availability, duplicate delegation, family funding and HITL remain. The child keeps its own local Orchestrator. The existing branch hold and return protocol still applies.

### Example

For ST4, separate the existence of a successful edge from the conditional deduction that such an edge suffices. An owner may ask for a witness or a counterexample to a particular selection rule. Failure of one rule is not a refutation of the existential statement. Make the next decision from the precise returned evidence.
