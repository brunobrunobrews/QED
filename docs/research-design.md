# Research decisions in QED

[Flowchart, chapter 11](architecture-map.svg#part11) · [Running proofs](guide.md)

The Chair asks how to prove the theorem first. Its second question is which observation
would teach us enough to change our next move. The same questions apply to subprojects.

## Who knows what

| Role | Trigger | Authority |
| --- | --- | --- |
| Cartographer | Before strategy work, after independent proposals in a panel, and after a new or revised decomposition | Record dependencies and suggest a discriminating test. |
| Teacher | After an attempt judgment, when a child closes, or on a `qed-teacher` request | Explain findings, hypotheses, failures and conflicts, citing the source project. |
| Connector | A saved finding matches a concrete gap on another route | Send a private lead to the Chair. The saved switch remains `parallel.lightbulb`. |
| Local Chair | A lead, a paused route, a proposed panel round or an essential blocker | Choose the mathematical route, investigate a lead or propose a delegation. |
| Family Chair | Judged transitions, periodic repair reviews, delegations and separately funded research | Allocate effort across the entire tree against the original theorem. HITL retains its approval gates. |
| Verifier | A proof or an explicit lemma check | Assess mathematical evidence under the stated hypotheses. |

The Cartographer distinguishes necessity, sufficiency, equivalence, generalization,
weakening, contradiction, alternatives and suggestions. Low, medium and high confidence
describe the proposed relationship. Even a high-confidence arrow needs mathematical
justification. For example, if three strategies depend on a coloring claim, check
whether each needs the full claim before funding a child to prove it.

The Teacher and **Routes → Knowledge Bank** use the same family view. QED assembles it on demand. It reads the local lemma stores,
judgments, dependencies, debriefs and experimental results of reciprocally linked
projects, including nested children. It ranks matching records by shared terms and
qualified IDs. Releasing the link removes access through that link on future searches.
Reports already sent remain in history. Independent projects have no shared Professor.

When a child returns a proof, reports a refutation, stops independently or finishes
without a proof, the parent Teacher reviews the child's work across attempts. It
records what survived, what failed, applications to other routes and a test that
would justify revisiting the problem. The briefing appears in the Knowledge Bank
and goes to both the immediate parent and the Family Chair on their Boards.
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

The top project's Chair is also the **Family Chair**. Each attached project keeps
its own Chair for proof tactics and route selection. A grandchild consults the same
Family Chair as its parent. Each consultation uses the root's configured strategist
model and effort. The requesting project supplies the execution slot and records the
usage. The root stores review receipts under `research/allocations/` and shows
descendant decisions on its Board. One family spending review runs at a time.

Reviewers see the original theorem and brief, the chain of reductions, relevant
Teacher debriefs and Cartographer dependencies, current commitments, recent decisions
and quota readings. A top-level delegation uses the existing root Chair call. A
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

All mapped Tight projects use Chair reviews, including older saved projects.
The Harness derives this policy from the proof mode and strategy map.
Plans, edits and proof retries are actions recorded in history. Their
counts cannot end a Chair-managed run or force a rewrite. The Regulator diagnoses
which repair fits the mathematical failure. The Chair decides whether further
spending makes sense. Approval gates, concurrency, stop requests and a lack of eligible routes still
apply. A verified theorem counterexample remains a reason to end the search.

Set weekly model reserves under **Research and quota**. A hit triggers Safe Stop across the
attached tree. Active calls may finish past a reserve. Without a configured brake or
a usable provider reading there is no guaranteed weekly reserve. The UI watchdog
shares monitored percentages with the runner. A snapshot older than three minutes
counts as unknown to the Chair. The underlying provider sample can be older.

**Weekly quota remaining** is the percentage left in the provider’s seven-day
window. The Harness shows the reset time when available. Codex models share the
account percentage from the latest valid local usage event. Other providers
require a per-model entry in `~/.qed/weekly_quota.json` with `remaining` (percent)
and `reset` (Unix time in seconds). A 40% brake triggers at 40% left or less.
This includes usage outside the project.
Running without the watchdog does not provide live weekly enforcement.

The Chair reviews a transition after a judged attempt and every `review_every`
unsuccessful proof checks in an attempt (default 3). A pending route switch or an
accepted return to paused work takes precedence. The review includes family usage,
missing readings, active commitments, the last test and relevant mathematical evidence.
Token totals and reported costs are observations. A missing reading is never free work.

To continue, the Chair must identify what changed, the cheapest useful test, the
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
is available independently of lemma verification. The Chair can also commission
an adversarial test at a review. A failed search leaves the claim open.

**SEMINAR** is available to the Chair on a stall or with a 10% chance at each
other review. The existing stagnation window defaults to three judged attempts
without improvement. The same gap on two consecutive judgments of a route or the
same failure report on successive proofs of a revision also signals a stall.
These checks happen at the existing review points. The draw is stored before
the Chair call. Continue cannot reroll it. Set `decomposition.research.seminar_chance`
to a percentage from 0 to 100. Zero keeps stall opportunities only.

For either Chair assignment the Chair must explain what ordinary work would miss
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

The Chair closes with an advisory summary and a concrete next test. The cost is
up to **3N + 1 calls** for N contributors, including the private reviews. A family
can hold one seminar at a time. The host saves progress after each turn and
checks membership, authorization, steering and stops. The branch receives the
summary. The Knowledge Bank retains the provisional public transcript. A seminar
cannot authorize a switch or confer verified status.

Disable a mode to withdraw an active Chair assignment.

## Bounded Loose work

Both switches start off, including in newly created children. The operator can
revoke them during a run. In one slot, **Bounded Loose research** allows a focused revisit of saved work. With multiple
slots, **Competing Loose research** must also be enabled. A competing test occupies
the requesting branch's slot while other Tight branches can continue.

The Chair supplies a question, deliverable, decision it could change and stop condition.
Auto permits the Chair to authorize it. HITL waits for approval. The Loose Prover model
receives an isolated assignment with selected evidence. It can request one small
calculation per response. It cannot edit project files or delegate. Work ends on
revocation, reassignment, no useful result or a supervision timeout (90 seconds per
call by default, including queue time). A concrete unfinished test can earn one more
call after a positive Chair review. Results remain provisional.

Each specialist inherits its role's model and reasoning effort unless the user
overrides it in **Settings → Agent models**. SEMINAR honors those assignments.
The Chair uses its configured strategist model.
