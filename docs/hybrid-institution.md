# QED as a research network

**Next experiment** · [Differentiation, regeneration and the Grötzsch prediction](#17-differentiation-and-regeneration).
Design under discussion. The prediction is for evaluation only and stays out of agent prompts.

**Before implementation** · [Agreed design and expected behaviors](#18-discovery-and-recruitment)
and [the legacy audit](#19-audit-of-the-transition-to-hybrid) distinguish decisions
from what the current Harness actually does. These sections take precedence over
older proposals about listeners, specialist identities and dormant work.

**Names.** This record keeps the names of its day. In Hybrid today the Orchestrator is the
Attention Allocator, Strategists are Opening Readers, Researchers are Explorers, and the
Teacher, Cartographer, Connector and Extractor are one Field Synthesizer.

**Reading the historical sections.** Earlier entries describe the releases
and proposals of their day. In particular, the fixed track budgets below,
separate Watcher names and meeting commands are historical. See the
[audit](#19-audit-of-the-transition-to-hybrid) for the current handoffs.

**Architecture & Anti-Fixation Update · 20 December 2026.**
The codebase has been reorganized into **3 CLI entrypoints** (`code/pipeline.py`,
`code/launch_guard.py`, `code/smoke_test.py`) and **6 packages** enforcing an acyclic
architecture DAG (`code/store/` ← `code/kernel/` ← `code/hybrid/` ← `ui/routes/`,
verified by `code/tests/test_architecture_dag.py`), with Tight/Loose under
`code/modes/{tight,loose}/`, cross-mode infrastructure in `code/shared/`, all 38 test
suites in `code/tests/`, and prompts consolidated into 5 folders (`prompts/README.md`).
All 32 legacy top-level compatibility shims have been removed. Four shipped capabilities
extend or supersede the baseline below:
1. **Unified Question Queue + Living `STATE.md` (`code/store/questions.py`)** and
   **Track Contracts & Anti-Fixation Gates (`code/store/tracks.py`, [ADR 0005](adr/0005-track-contracts-and-anti-fixation.md))**
   — `probe`/`deepen`/`frozen`/`retired` phases, explicit `A ⇒ Main Theorem` bridges,
   checkpoint budgets (`probe=3`, `deepen=8`), `stall_count` cap (`2`), Track-filtered
   peer sampling (`code/hybrid/initiative.py`), and a Retired Tracks Graveyard rendered
   in `STATE.md` and the Editorial Brief Research Map (`ui/web/`).
2. **Kernel Execution Profiles & Demand-Driven Curation (`code/kernel/runtime.py`, `code/hybrid/wakes.py`)**
   — tool-free Coordinator profile (`strategist`, `teacher`, `methodologist`), isolated
   Referee lane, question-scoped worker sessions with turn-cap rotation, demand-driven
   Teacher `STATE.md` curation via `curation_delta()` (eliminating blind watcher push
   cascades), and auto-deactivating repeat-wake listeners (`MAX_REPEAT_WAKES`).
3. **Direct Worker Paper Reader + Specialized Deep `literature_survey` (`code/hybrid/paper_reader.py`)**
   — workers get Claude `WebFetch` and read-only `paper` (arXiv/Semantic Scholar search +
   cached HTML/LaTeX/PDF extraction with SSRF guards) for quick lookups, while isolated
   `literature` focuses on deep multi-paper obstruction and verbatim-hypothesis audits.
4. **Executable Python Witness Checks inside `verify` (`code/hybrid/review.py`, `code/shared/agent_workspace.py`)**
   — optional `check:` scripts run deterministically in the isolated `Monty` sandbox
   before blind Referee grading.

Historical flat module names (`hybrid_engine.py`, `hybrid_dispatch.py`, `hybrid_store.py`,
`hybrid_commands.py`, `migrate_hybrid.py`) have been replaced by `code/hybrid/*`,
`code/store/*`, `code/kernel/*`, `code/shared/*`, and `code/modes/*` (see [Section 9](#9-where-each-part-lives)).

**Implementation notebook and design review · 17 December 2026.**
[Section 12](#12-design-for-an-adaptable-research-network) records the proposed
kernel boundary, organic adaptation, biological analogies and future changes
across all three modes. It separates design decisions from shipped behaviour.
The [network design](#13-communities-listeners-and-the-research-map) supersedes
the old organizational vocabulary. The filename and earlier implementation
references remain stable for existing links.
See also [event boundaries](#14-keeping-research-adaptable-without-recursive-self-improvement)
and [network answering](#15-network-answering-and-conditional-completion).
The [pre-implementation review](#16-pre-implementation-review) records
the decisions governing the rewrite.

**Baseline · 16 December 2026.** The earlier notebook describes what the
Hybrid engine does and why. Section 2 lists what changed from the old decision loop;
section 9 maps each part to its module. See the [operator guide](guide.md#hybrid-mode)
and [architecture](hybrid.html) for usage. The linked ADRs record the reasons for
the four main decisions.

Colleagues ask questions on the Board. They can answer, pursue an idea,
ask for help or leave a question open. Several questions can matter at once.
In Auto, any colleague can initiate research, including a Seminar or a
subproject. The Family Orchestrator sets shared priorities and resolves
competition for capacity. The Teacher explains what the family has learned
and brings relevant earlier discussions back into view.

## 1. Principles

**P1 · Agents decide and the Harness checks.** In Hybrid, no research decision is made
by program code. The Harness keeps four powers over research decisions.

1. A claim or proof earns acceptance only through verification.
2. The Harness enforces human approval requirements.
3. Hard spending limits and Safe Stop take precedence over research.
4. Verifiers and independent readers receive the mathematical material without
   authorship, the team's reasons for believing it or the hoped-for verdict.

*Reason.* Every place where code chose for an agent (the pause ladder, the
pre-decision schedule, the one-action turn) produced behaviour no agent asked for
and nobody could argue with. The four powers are kept because they protect what
agents cannot protect for themselves: the meaning of "verified", the human's
authority, the human's spending limits and the independence of a check. A verifier told the team's
reasons is primed to agree, and the verdict loses its value. See
[ADR 0001](adr/0001-harness-powers.md).

Scheduling available calls, routing replies, preserving records, detecting wait
cycles and recovering from crashes are execution duties. They give the Harness
no authority to rank a question, choose a proof method or declare a route
unpromising. Agents choose how to prove; no proposition counts as established
without verification (section 6).

**P2 · Trust and cooperation.** Agents are reminded, not commanded, that they work in
a network of specialists who trust each other's work within its remit.

*Reason.* Commands produced compliance without judgment. Cooperation has to be
something an agent chooses because it knows the network and its colleagues.

**P3 · Prompts ask questions.** A role's standing Question describes its
specialty. A Board post, a human brief or the evidence in front of an agent
can raise a specific question. An agent can also formulate its own.

*Reason.* Prompts that open with a question and continue with orders invite agents
to do everything themselves. The Orchestrator's prompt says "How can we prove the
theorem?" and "check an example yourself", and in the four-colour run it did:
decisions 15 to 17 record the Orchestrator writing `tmp/chair15.js` and
"independently reconstructing all 48 orientations" instead of asking a specialist.
A question with a deliverable and a stopping point ends where another role's work
begins. See [ADR 0004](adr/0004-prompts-ask-questions.md).

**P4 · The network is discoverable.** Each agent can find out where it is,
what is known, who is available, what it can do, what happened to its earlier
work and how to get help. Within the limits of its role, it can pick up a
line of inquiry after a break and collaborate while it works.

*Reason.* A question is easy to ask only if the agent can find the right
colleague, understand what asking costs and continue its own work. One question guides changes to
the [agent experience](#agent-experience-ax).

> Could a mathematician joining QED today begin useful research without first
> reading the architecture documentation?

## 2. What changed from the old decision loop

| Change | Reason |
|---|---|
| The numbered decision loop (one JSON action per Orchestrator turn, formerly in `hybrid_chair.run`) is removed. `code/hybrid/loop.py` runs sittings: every colleague, the Orchestrator included, works in turns of `qed` commands, and every Hybrid call goes through `hybrid.loop.ask`. | Two loops for one mode meant two sets of rules for the same work. The engine already did everything the loop did. |
| A Board message to a colleague gets one delivery receipt per recipient, with one rule for its states (`code/store/jobs.py` / `code/hybrid/wakes.py`: `receipt`, `advance`). | Cancel, acknowledge and resume each moved receipts by their own rules, so a late delivery could undo a cancellation. |
| The Harness no longer replaces a Hybrid pause with interview, pollination, branches and seminar. The Orchestrator's prompt lists the other actions, and a pause reason says for each why it failed or cannot change the evidence. | The ladder was a program decision. It also restarted after any self-chosen action, so it could repeat forever and spend an interview, a pollination and two branches each time. See [ADR 0002](adr/0002-no-pause-ladder.md). |
| `submit` is accepted on Tight's terms: a structural pass, the referee as the detailed pass, one re-run at the escalation tier for steps a verifier marks `CANNOT FOLLOW:`, and any configured extra confirmation passes. | `submit` used to close the theorem after a single referee call, weaker than the Tight cascade. Two routes to the same verdict must mean the same thing. |
| A child's `report` carries `conditions` and `evidence`, and the parent receives a local copy that `verify_memory` can check. | The parent could only verify its own records, so a child's result could never be checked without the Orchestrator restating it by hand. |
| Ad hoc branches pass the investigation checks: a test already covered by an active investigation is refused; an answered question needs `change` (new evidence) to be asked again; named routes must include a live one. | The same work was guarded in one form of handoff and unguarded in another. |

## 3. Roles

Roles are grouped by what they do. Model size is a separate setting per role.

*Reason.* The old grouping (Architect, Worker) described model tiers, so
it could not say who watches, who works and who checks.

| Group | Roles | How they take part |
|---|---|---|
| Coordination | Orchestrator | Sets priorities, coordinates commitments and opens and closes its own sittings. Also a watcher. |
| Human in HITL | Director by default, optionally a research colleague as well | Retains final authority. Can join the roster as `@human` and collaborate across the family (section 5). |
| Strategists | Strategist panel | Consult on demand, notice opportunities to reconsider the programme and participate in reframing. An independent reading uses a separate, isolated session. |
| Watchers | Teacher, Connector, Cartographer, Evidence extractor | Woken by the changes their Question is about (section 8). |
| Workers | Key Prover, Detail Prover, Decomposer, Single Prover, Researcher, Literature | Read and contribute to Board discussions, pursue promising ideas and report findings. |
| Checkers | Structural Verifier, Detailed Verifier, Adversarial reviewer | Never see the reasons behind what they check (P1). |
| Others | Regulator, Strategy judge, Proof writeup, Proof summary, Methodologist | Unchanged. |

### Role questions

Each prompt opens with the role's Question. A worker asked on the Board answers the
asker's question. Its role Question describes its specialty.

| Role | Question | Reason for change |
|---|---|---|
| Orchestrator | Given everything we now know, which question, answered by whom, would most change what we pursue next? | The deliverable is a decision about priorities, colleagues and evidence. |
| Strategist | Which distinct proof mechanism is promising, and what could we learn even if it fails? | Kept. |
| Teacher | How has our understanding changed? What do we know, how reliably, and what remains open? | Answers requests and volunteers material changes to the family. |
| Connector | What discovery elsewhere could change this unresolved question, and under which conditions? | Kept. |
| Cartographer | Which relationships between our claims are we getting wrong, and how sure is each? | Shorter, and about our own claims. |
| Literature | What relevant result or precedent can be supported by a reliable source? | Kept; now answered on request (section 6). |
| Key Prover | Can you prove this key step under its exact hypotheses, and if not, exactly where and why does it break? | The old question never asked it to prove anything. |
| Detail Prover | Can you complete these routine steps and boundary cases in full, and which one resists? | The old question read as an attack, not a proving task. |
| Decomposer | Into which smaller claims can this theorem be split so that proving all of them proves it, and which one is the hardest? | The old question read like a verifier's. |
| Single Prover | How do we turn the plan into a complete argument? | Kept. |
| Structural Verifier | Do the claims and dependencies cover the original goal without gaps or circularity? | Kept. |
| Detailed Verifier | Is each deduction valid under the available hypotheses? | Kept, and now also checks single claims (below). |
| Adversarial reviewer | Can the claim be falsified under its stated hypotheses? | Kept. |
| Evidence extractor | What reusable knowledge does this work establish, suggest, rule out or leave unresolved? What evidence supports each conclusion? | Retains useful failures and partial results alongside proofs. |
| Researcher | Which attainable observation could change our understanding of this question or what we investigate next? | Formerly Loose Researcher. Loose describes a project mode. |
| Regulator | What should change after this failure, and why? | Kept. |
| Strategy judge | What survived the investigation? What prevented further progress? What discovery would make returning worthwhile? | Kept. |
| Proof writeup | How can we present the established argument faithfully and clearly? | Kept. |
| Proof summary | What was learned, what remains open, and where is the supporting evidence? | Kept. |
| Methodologist | What work can we safely stop doing, and what would we risk losing? | Proposed efficiency remit in section 12.9. |

### When to reconsider the programme

In 4CT, decisions 15–17 each used a verifier, a Key Prover, a researcher and an
adversarial reviewer. The Orchestrator was delegating, yet the same agent kept
developing the mathematical programme the others were asked to pursue. Counting
delegations would have missed the problem.

Two further questions belong in the Orchestrator's prompt.

> What assumption about our research programme are we collectively taking for granted?
>
> What promising question would nobody here currently think to investigate?

When consulted about the programme as a whole, Strategists consider a further question.

> If we had never pursued our current approach, but had access to everything we
> have learned, what would we investigate?

**Strategists can speak first.** A counterexample, a failed prediction, a
dependency common to several routes or a revision of the Teacher's account
can prompt a Strategist to ask this question without waiting for an invitation.

> Given what we just learned, is there a substantially different way to
> understand or approach the original problem?

An observation can be as small as a reply to an old Board post. The Strategist
can ask for help, suggest an experiment or start a new investigation. It can
also find no reason to speak. One observation neither convenes the panel nor
redirects existing work. The Orchestrator can still consult the panel directly.
Reconsidering the programme is part of the Strategist's role. Pursuing an
unrelated personal lead follows the volunteering rules in section 5.

**Independent Strategist.** Anyone with consultation access can request a fresh
reading of the problem. A separate session receives only the mathematical
question and admissible facts. It cannot inherit the observing Strategist's
notebook, discussion, earlier answers or shared interpretation. The
caller can bring the resulting idea into the public discussion afterwards.

### Teacher and shared memory

The Teacher's prompt includes this question when reviewing the family's work.

> Which lines of inquiry, if any, did someone raise on the Board that we
> never resolved? What did we learn before moving on, and has anything
> changed that makes one worth revisiting now?

A branch can be an idea mentioned in passing, even if nobody opened a formal
research branch. The Teacher checks later replies, reports and Bank evidence
before calling it unresolved. If the available record is incomplete, the
Teacher says what it could not determine. When a lead matters again, a short
reply linking the original post, the remaining gap and the new evidence gives
the Orchestrator enough context to decide whether to return. This is part of
ordinary synthesis and requires no additional review round.

The Teacher maintains a **family account** in the existing Knowledge Bank.
Since 24 December 2026 every project has its own account, tracks and Immune memory,
because a subproject's theorem is not its parent's. Records are still shared. It has two readers. A specialist
needs a precise answer about one question. The Orchestrator needs to see what
has changed across the programme. Both answers draw on the same cited records.

| Watcher | Contribution to the same question |
|---|---|
| Evidence extractor | Preserves exactly what a source establishes, attempts or leaves open. |
| Cartographer | Maps which claims depend on which assumptions and how certain each relationship is. |
| Connector | Identifies a result elsewhere that could help, including the conditions needed to transfer it. |
| Teacher | Explains how those records change the family's understanding and what remains in dispute. |

**What the Teacher keeps.** A short family overview links to the original
Board discussions and Bank evidence. The Teacher updates it when understanding changes. For each issue it explains the current conclusion and scope, supporting and
conflicting sources with revisions, open gaps, recurring obstructions, promising
mechanisms, superseded beliefs and what would change the conclusion. A previous
interpretation remains readable with its reason for revision. Original reports,
proofs and verification decisions remain authoritative for their respective claims.

**How it changes.** On a relevant report, debrief, correction or dependency
change, the Teacher retrieves the affected entries and their sources, compares
them with the previous account and revises only the affected passages. A new
source that merely corroborates the account can be attached without a briefing.
A changed source makes dependent passages visibly stale until reconciled.
If a source changes during synthesis, the affected passage waits for another
comparison. The Teacher cannot award verification or silently resolve conflicting
verdicts.

**When it speaks.** A direct question receives a focused reply with citations,
confidence and the remaining uncertainty. The Teacher can also volunteer a
briefing when a conclusion changes, a shared obstruction becomes apparent,
a disagreement affects a live decision or a parked question becomes relevant.
The briefing states what changed, which questions and decisions it affects,
what evidence supports it and what remains uncertain. It goes to the Family
Orchestrator and affected colleagues, once for that change. The Orchestrator
decides whether to reallocate effort. Direct Bank lookup remains available.
There is no mandatory briefing before each decision.

**Example.** A child supplies a counterexample to a sufficient condition used
by two routes. The extractor records the example and its exact hypotheses.
The Cartographer distinguishes a route that requires the condition from a route
that merely used it as a shortcut. The Connector checks whether the surviving
route offers an alternative. The Teacher can now explain why the old family
summary was too broad, which work is exposed and which conclusion still stands.

**Living `STATE.md` & demand-driven curation (20 December 2026).** In the current
implementation (`code/store/questions.py`, `code/hybrid/wakes.py`), the Teacher's
family account is rendered into a living `research/hybrid/STATE.md` briefing
(including Active Proof Tracks and the Retired Graveyard) and updated on demand
when `curation_delta()` crosses threshold rather than via cascading watcher chains.
Routine `STATE.md` updates do not wake the Orchestrator; an explicit `DECISION_NEEDED`
signal or an urgent prerequisite refutation does.

**A lasting account (24 December 2026).** The brief has two parts. A reply is only a note on what
is new. The account above it stays as written until the Synthesizer replaces it with a `state`
block. Notes it has not folded in yet are shown to it every turn.

### Evidence extraction and verification

The extractor watches reports, substantive Board posts and saved handoffs.
It files the smallest useful record with the source project, question, passage
or artifact, revision, hypotheses, scope and dependencies. It can preserve a
partial proof, a failed approach, a counterexample, an observation, a conjecture
or an unresolved question. Duplicate reports link back to the same evidence.
A failed proof establishes a gap in that attempt. A counterexample must meet
the stated hypotheses to refute the claim. A computational check retains its
range and assumptions.

The Detailed Verifier absorbs the lemma verifier's work. The same role checks
a single claim or a whole proof in separate, private reviews. The four existing
uses share one verification operation. It accepts a Bank reference or supplied
evidence, including material salvaged after rejection and Connector leads.

| Claim verdict | Consequence |
|---|---|
| Verified | The argument establishes this exact statement under these hypotheses and admissible dependencies. |
| Refuted | Evidence establishes that the statement is false under those hypotheses. The Bank flags dependent results for reconsideration. |
| Unresolved | The evidence is insufficient, a step is unclear or a dependency is missing. The question can remain open. |

A claim verdict applies only to its reviewed version. The Harness rechecks
dependencies before recording it. A whole proof still needs structural coverage
of the original goal, detailed correctness, applicable escalations and all
configured confirmations under section 2. An accepted auxiliary claim cannot
close the theorem. An adversarial lead is evidence for review.

**Every completed verification enriches the Bank.** The Harness saves the
verdict before resuming the caller, even if the caller never returns. The
record includes the exact claim and hypotheses, reviewed evidence and revision,
dependencies, scope of the check, outcome and supporting explanation. This
includes negative and inconclusive reviews. Each stage of a whole-proof review
records its own scope. A structural pass alone establishes no mathematical claim.
Retries reuse the review receipt. A changed prerequisite leaves the verdict
attached to the historical version and prevents current reliance on it.

Only the admissible mathematical record travels to the Bank. The caller's
motivation, private exchange and referee scratch work stay isolated. Future
independent readers cannot look up earlier verdicts. The extractor can link
other reports to the same evidence without filing the verdict twice.

**Executable witness checks & role separation (20 December 2026).** When a
`verify` request includes a `check:` Python script, `code/hybrid/review.py`
executes it deterministically in the isolated `Monty` sandbox (`code/shared/agent_workspace.py`)
and attaches concrete outputs or counterexamples to the blind Referee brief before
grading. Under the Coordinator kernel profile (`code/kernel/runtime.py`), researchers
verify individual claims with `verify`, while the tool-free Orchestrator coordinates
and submits complete proofs via `submit`.

**Corrections across projects.** A local copy retains its source project,
record ID and revision. Citations resolve to a specific revision even when a
short local name is used. A correction marks affected copies and conclusions
that rely on them stale throughout the family, including the Teacher's account.
A confirmed refutation also sends an urgent notice to affected live work.
Reconsideration follows actual prerequisites, including transitive ones. A
suggested analogy alone cannot invalidate a proof. Independent support remains
available. A closed child's records can be corrected without resuming the child.

## 4. Prompts

Each initial prompt has three parts.

1. **The Question.**
2. **What answers it and when to stop.**
3. **A reference section** with fields, tools and Harness rules stated as facts
   ("A pause lasts until Continue").

The shared handbook (`prompts/hybrid/handbook.md`) gives a
one-page introduction to colleagues, modes, records, acceptance rules,
approvals, stops and common terms. The reference in part 3 shows the
capabilities available in this call, the syntax for frequent actions and
how to look up the rest. Exact commands and examples remain available on
demand. Routine lookups read existing records. The Teacher can interpret
those records when the mathematical implications are unclear.

The shared reminder explains when to involve a colleague.

> You work with colleagues who bring different specialties to the same
> problem. What have they already found? The Board holds their questions
> and replies. The Teacher can point to earlier attempts and the Bank holds
> the evidence. Which discussion could benefit from your observation?
> Who could answer the part that lies outside your specialty?
> A growing pile of scripts, cases or side lemmas is usually a sign that
> someone else should take part of it.
>
> In Auto you can invite colleagues, start an investigation, run the Tight
> pipeline, convene a Seminar or open a linked project. Who is already looking
> into this? What would your contribution add? Work can wait for a free slot.
> The Orchestrator can help if priorities compete. HITL retains human approval
> for the actions shown in help. Acceptance depends on the relevant verification
> checks, whoever developed the argument.

When the human has opted into research, the handbook also asks

> What is @human working on? Could your findings help them, or might they
> see something the rest of us have missed?

It shows only the interests, availability and work the human chose to share.

In **Hybrid**, a project runs as a research network
like this one. **Tight** splits the theorem into lemmas proved and verified in
order. **Loose** gives one prover a long working session.

*Reason.* A colleague can see an opportunity to help without an explicit
invitation. An agent with a growing pile of side lemmas can ask for help
without first planning how another specialist should approach them. The
sentence about the growing pile names the cue of a solo run. Solo runs are
discouraged by this discreet reminder, not by counters or interventions.

### Agent experience (AX)

#### Arriving and returning

The assembler builds a short orientation from existing records. Part 1
contains the immediate question or discovery, its source, relevant changes
since the agent last worked here and pointers to evidence. Part 3 contains
the agent's address, available tools, workspace and ways to reach colleagues.
A new arrival sees where to begin. A returning agent sees what changed. This
fits the three existing prompt parts and costs no extra model call.

For example, a returning Key Prover in 4CT might see this orientation.

> **Four Color Theorem · Key Prover · QB extension**
>
> Your last report, M277, describes hand arguments for 95 of 394 normalized
> direct failures. The other 299 were open when you stopped. Section 5 of
> `QB.md` records the proposed continuation.
>
> The related MD discussion is in M278. The researcher distinguishes a
> 33-case argument from a provisional extension. Which, if any, of those
> arguments carries over to QB?
>
> **Available material** · Your notebook, the original discussion, the
> normalization script and the cited proof passages.

The orientation distinguishes reported progress from verified conclusions.
When the last visit is unknown it identifies the latest available source
without guessing what the agent has seen. On a compatible Hybrid session,
the opening reference and unchanged theorem and Brief can be omitted.
The agent still sees the current question, work state and mailbox. Ordinary
Continue preserves conversations. Changed models, permission boundaries,
manual rewinds and unavailable sessions require a fresh orientation.
Project tools, standalone Board replies and restricted discussion have
separate conversation histories. The referee view below governs every route to information, including
lookups, notebooks, feedback, tools and resumed sessions.

#### Finding people, evidence and help

A short capability list tells an agent what it can do here. It can ask for
one worked example or inspect a specific record without paging through the
whole handbook. These names illustrate queries available through the same
interface. They are proposals for the vocabulary, independent of whether a
provider offers shell access.

| Query | What the agent can learn |
|---|---|
| `who` | Active and returning colleagues, stable identities, current addresses, relevant past contributions, questions and projects. |
| `board`, `board search`, `board thread` | Recent discussions, relevant older posts and the full exchange behind a message ID, including posts already read. |
| `knowledge search`, `knowledge history` | Evidence, hypotheses, status changes and earlier versions of a claim, with sources. |
| `graph` | Which results depend on the claim, the relation involved and how certain the link is. |
| `projects` | What linked projects are investigating, their state and where to find their reports. |
| `history` | One view of this colleague's notebook, earlier contributions, checkpoints and recorded uses of its work, distinguishing authored notes from recorded events. |
| `questions` | Open, claimed and resolved items in the unified Question Queue (`research/hybrid/questions/`). |
| `tracks` | Active Proof Tracks (`T1`…), phases (`probe`/`deepen`/`frozen`), bridge status, cycle budgets, and the Retired Graveyard. |
| `paper search`, `paper arxiv:ID [--find\|--offset]`, `paper https://URL` | Direct read-only literature search (arXiv / Semantic Scholar) and cached SSRF-safe HTML/LaTeX/PDF extraction (`code/hybrid/paper_reader.py`). |
| `network`, `what-if`, `without`, `requires`, `affects`, `alternatives`, `compare`, `gaps`, `why`, `changed` | Revision-aware dependency queries and conditional scenarios over the family graph (`code/store/map.py`). |
| `status` | Delivery, replies, execution state, wait reasons, human gates and recorded outcomes by ID. |
| `help`, `help verify`, `help track`, `help seminar` | Available capabilities, exact syntax, examples, consequences and recovery options for a particular action. |

These queries read authorized data directly. They neither wake colleagues
nor advance delivery acknowledgements. A search for switching arguments
returns the relevant passages. “Why have these arguments repeatedly failed?”
is a question for the Teacher. An agent with no shell can use the same reads
through the Harness. A private reader can inspect only its admissible packet
and tools. Even a search result, file name or suggested recipient can reveal
information the reader should never see.

#### A personal notebook and a usable workspace

Each recurring researcher has one family identity and a persistent notebook
with project-scoped pages (§16).
Its stable identity connects visits across model changes, retries and Continue.
Two Key Provers can retain different notebooks and contribute to the same
discussion. The notebook confers no ownership of the question.

An agent can organize its own notes, drafts, small examples, references,
programs and reproducible experiments. A single page may suffice. The handbook
offers a question for checkpoints and ordinary handoffs.

> If you returned to this problem tomorrow, what would you wish you had
> written down today?

The agent chooses what to record. A notebook can link a conjecture to a
counterexample or a script to its inputs, output and known limitations.
Colleagues can consult shared material within their access rights. A notebook
entry has no verification authority. Saving notes neither publishes them to the
Board nor wakes the watchers. Board posts communicate discoveries,
the Bank preserves reusable evidence and the Teacher maintains the family's
understanding. Referee scratch work stays isolated from personal notebooks.

**Watchers can consult notebooks.** Each session checkpoint automatically
indexes entries changed since the previous checkpoint, with stable links to
their revisions. A report or post can also cite a particular passage. Authorized
watchers can inspect relevant pages, code and artifacts on demand. The index
lets them discover unpublished leads without sending every draft to every
watcher. An interrupted session can leave an incomplete index for recovery.
Later edits preserve cited versions. Drafts remain provisional.

> Your colleagues can consult your research notes. Which observation would
> be easiest for them to use if you explained it on the Board?

**Inviting a colleague.** A project roster refers to a stable family identity
such as `key_prover#1`. A call address such as `key_prover_a8_r3_p1` identifies one
conversation with that colleague. Replies stay with the original conversation.
An invitation can name the colleague even after the conversation has ended.
Retries, model switches and Continue preserve identity. A resumed investigation
recalls its previous colleague by default. For a new question, a researcher can
invite that same colleague for their experience or ask someone fresh.

Two Key Provers have separate notebooks even if they share a model or use the
same execution slot in succession. A replacement on the same investigation
receives its handoff and relevant cited notes. The Teacher helps transfer
understanding between colleagues. Nobody silently inherits another's notebook.
One colleague has at most one active writer. Independent sessions stay isolated.

The workspace reference identifies the current directory, writable and
persistent locations, who can see each, and the actual ways to run code.
It points to relevant examples, datasets, scripts and reproduction instructions
when available. It names installed tools such as Python or SQLite only when
usable and explains any available Harness alternative. Experimentation remains
at the agent's discretion.

> Is there a small example, experiment or calculation that could make this
> question substantially easier to understand?

#### Collaboration during research

Where the provider supports tools during a turn, an agent can send a Board
question, receive a message ID immediately and keep working. The reply appears
in its inbox linked to that ID. The agent can read it when useful, subject to
the urgent events in section 8. For example, a prover can ask whether a
parametrization has been tried, then check a boundary case while the Teacher
looks it up.

Providers that exchange only complete turns use the equivalent fenced block
and durable continuation. The next turn includes the result and saved context.
A caller that chooses to wait releases its slot. With one family slot, a
nonblocking request can remain queued until capacity becomes available.
The receipt distinguishes pending, delivered, acknowledged and answered requests.

Help for an action explains who can see it, what persists, whether it may
start another model call, whether the caller waits, what approval applies
and which effects can still be cancelled.

| Action | Visibility and record | Additional calls and timing |
|---|---|---|
| Read the Board or search the Bank | Results go to the caller. Source records are unchanged. | Lookup is local. A turn-only provider may need a further turn to consume the result. |
| Post an observation | The post persists on the Board. | The sender continues. A watcher may later respond. |
| Ask the Teacher | A Board question and linked reply persist. | The Teacher may need a call. Waiting is optional. |
| Request VERIFY | Isolated review, private reply and a durable mathematical verdict in the Bank. | A review uses model capacity. The caller resumes with the result. |
| Pollinate | Invited peers contribute to a thread. | Multiple replies may consume capacity. |
| Open a Seminar | One thread records the agenda, invitees and proceedings. | In Auto, invitations can proceed immediately. Participants share the family slots. |
| Open a subproject | The Board links the originating question, child and parent branch. | In Auto, the child becomes eligible immediately. Its calls wait for family capacity. |

For actions subject to HITL approval, help identifies the human decision
before any invitation or launch. A capacity wait and a human gate appear
separately in `status`.

#### Recovering from mistakes

A malformed command should never cost a colleague its mathematical answer.
The Harness preserves the text and successful actions, identifies the invalid
field and asks only for the missing correction. A known alias can resolve
unambiguously. Optional fields use documented defaults. An ambiguous recipient
returns candidate addresses with a short description of each colleague's work.
A missing Bank ID returns possible matches with their status.

The Harness never guesses when the choice could spend resources, disclose
private material or change project state. Help explains why an operation is
unavailable and offers permitted alternatives. Each action retains its ID.
A retry after a crash retrieves the existing receipt and reports
which effects still need reconciliation.

#### Learning from contributions and friction

When a colleague returns, its orientation can include a short account of
where its work went. A citation may show that a Strategist reused an example,
a verifier checked a lemma or a counterexample changed a conclusion. These
updates come from existing references and verdicts. They require neither a
new call nor a notification for every citation. A citation alone carries no
implication of endorsement.

The handbook offers agents one optional question about their experience.

> Was there anything about this network that made useful research
> unnecessarily difficult?

An agent can use `observe` to report a concrete incident, such as losing
an experiment on resume, missing an earlier proof in search, receiving
contradictory instructions or abandoning a consultation to avoid interruption.
The Methodologist compares incidents across calls and identifies avoidable
work and the risks of removing it. No survey, extra call or mandatory response is
needed.

### Commands in the handbook

The following reference is available through help for each permitted command.
A reply can contain several independent posts and requests. Each receives its
own ID. A waiting request ends the turn after the other requests have been
recorded. A private reviewer cannot use public commands.

*Reason.* Today the commands are spread across about fifteen prompt files in five
formats (`board-post` lines, `qed-*` JSON blocks, Orchestrator JSON actions, a
shell command for the Bank, `[[bank:…]]` citations). Each role sees only the few
its own prompt mentions, so workers cannot ask the way the Orchestrator does,
and three blocks do the same thing (`qed-ping`, `qed-consult`, `qed-teacher`).

**One grammar.** Every command, lookups included, is written the way the
[AX queries](#finding-people-evidence-and-help) are: a verb, its arguments and
`--options` on the first line, then an optional body. In a reply, each command
sits in its own `qed` fence. An agent with a shell can type the same line after
`qed` (`qed who`, `qed ask @teacher …`). Long fields go at the start of the body
as labelled lines (`proof:`), each running until the next label; the rest of the
body is the command's text.

```qed
ask @teacher --refs L7
Which hypotheses does Lemma L7 need, and which cases does that leave open?
```

*Reason.* Astra's lookup syntax reads naturally and needs no JSON escaping. One
grammar for reading and acting means an agent learns one form, and `help <verb>`
explains any command in that same form.

**Board.**

| Command | Effect |
| --- | --- |
| `post [@to] [--refs …]` | Share information or brief a colleague. No reply required. |
| `ask @to [--refs …] [--wait]` | A question. Without `--wait` the caller continues; with it, the caller is suspended until the reply (section 5). |
| `reply M41 [--progress]` | A linked reply acknowledges M41. A progress update leaves the wait for an answer intact. |
| `wait --any M41 M42` / `wait --all M41 M42` | Resume on the first answer or after both. Recipients of a broadcast are fixed at send time. |
| `cancel M41 [--wait-only]` | Withdraw one's own pending request or release only the wait. Already delivered messages and completed work remain in history. A running colleague receives a withdrawal notice. |
| `escalate @to` / `cannot-follow @to` | A step is false or cannot be followed; the body carries the evidence. |
| `ack M41 M42 M45 [--note …]` | Record that delivered messages were considered (section 8, step 5). It answers nothing and accepts nothing. |

An addressee can be a role, a returning colleague, an exact conversation address,
`@human`, `@orchestrator` or a thread such as `#T12`. A role question waits for
the first answer by default. `post` without an addressee is an open post. A message
left unacknowledged stays delivered and remains eligible for redelivery under
section 8.

**Threads.**

```qed
thread open pollination --n 2
topic: Why does the reducibility count stall at ring size 14?
```

An ordinary question, interview and pollination share one conversation mechanism.
`thread open` takes `discussion`, `interview`, `pollination` or `seminar`.
Named invitations use `--with @decomposer @key_prover`. A random sample uses
`--n 2`. Pollination can start without a topic. A follow-up can reopen a closed
exchange with `thread reopen #T12`, preserving its history. The opener can
summarize and close it with `thread close #T12`.

`thread open seminar` with an `agenda:` opens one Seminar. In Auto the opener
chooses the participants and initiates invitations directly. In HITL the same
thread awaits human approval before invitations. A decline preserves the
discussion. Recovery and reopening never repeat invitations or launch a second
Seminar.

**Private requests.** These always wait, and the reply returns to the caller
privately. Each can carry a `resume:` note for the caller. The note and the
caller's motivations stay outside a checker's evidence. Planning and literature
requests can include working context. Independent reading remains a distinct
private operation.

```qed
verify --depends L2,L5
statement: exact claim with all hypotheses
proof:
self-contained argument or test
```

| Command | Body | Answered by |
| --- | --- | --- |
| `verify [--depends …]` or `verify L5` | Supplied `statement:`, `proof:`, optional executable Python `check:` witness (run in `Monty` before Referee grading), and verified dependencies, or a specific Bank revision | Detailed Verifier (researchers only; Orchestrator uses `submit`) |
| `adversarial` | `statement:`, optional `focus:` | Adversarial reviewer |
| `decompose` | `question:`, `context:` | Decomposer |
| `strategize [--seat 2]` | `question:`, `context:` | Strategist panel, or one seat |
| `strategize --independent` | `question:`, admissible `facts:` only. No shared `context:` | A fresh, isolated Strategist |
| `literature` | `question:`, `context:` | Deep isolated multi-paper obstruction & verbatim-hypothesis audit (use `paper` or `WebFetch` for routine lookups) |

A proof offered in a Board reply is a proposed argument until it passes `verify`.

**Proof construction.** `prove [--depends …] [--thread M41]` supplies a
`statement:`, optional `sketch:` and `why:` for the Tight cascade. Starting
the pipeline is a sustained commitment under section 6. Its checkers receive
only admissible mathematical material. The caller can await the result.

**Starting research.** An explicit start command records the originating
discussion and returns an execution ID such as `I12`. A suggestion in ordinary
Board prose remains a suggestion. Section 6 explains how work proceeds.

```qed
start investigation --with @detail_prover --thread M41
question: exact question with all hypotheses
why: what the answer could change
success: what would answer it
stop_if: when to give up
```

An investigation can end after one report or continue through several.
`start project --mode hybrid|tight|loose --thread M41` opens a linked
subproject with its own team and files. The initiator chooses the mode.
The optional `--with` invites a colleague. Others remain free to contribute.
In Auto either command schedules the work directly. In HITL the applicable
human approval is bound to the exact action revision and consumed once,
including after recovery.

**Records.** These accompany the final answer without suspending the caller.
A finding and a checkpoint share one evidence record. A checkpoint adds what
another session needs to continue. It can link earlier findings by ID.

| Command | Records |
| --- | --- |
| `finding` | a result or a negative result: `claim:`, `conditions:`, `evidence:`, `next:`, with relevant Board references |
| `checkpoint` | findings or references, `obstruction:`, `next:`, `artifacts:`, `resume_when:` and the automatic index of changed notebook entries |
| `observe` | a concrete difficulty with QED, including a single incident the Methodologist can compare with other reports |

Cite a local verified result as `[[bank:L3]]`. Across projects use a project
and revision, e.g. `[[bank:STEP8/L3@2]]` or `4CT/M277@1` for a Board source.
The Harness resolves local citations when recording them. The extractor files
evidence from reports and posts. Reviews file their own verdicts (section 3).
The `bank add` command is retired in Hybrid.

**Calculations.** `python` (isolated Python, standard library and `math`; the
body is the code) and `sql` (one statement on the shared project database) both
wait. An agent with a shell uses Python and `sqlite3` directly.

**Coordination.** These commands act on conversations or executions. A
researcher can invite colleagues, record progress, park its own work and
resume it within current human and Orchestrator decisions.

| Command | Effect |
|---|---|
| `invite @colleague --thread M41` | Invite a contribution. The recipient can decline. |
| `checkpoint` | Save one's own work using the record above. |
| `park I12` | Save a continuation and suspend new calls for this work. An optional resumption condition can identify a relevant event. |
| `resume I12` | Restore eligible work from the checkpoint and wait for capacity. |
| `prioritize I12` | The Orchestrator gives this work precedence for the next suitable slot. |
| `checkpoint I12` | The Orchestrator asks the active colleague to save progress and yield at the next safe opportunity. |
| `redirect I12` | The Orchestrator communicates a changed priority and its reasons to affected colleagues. |

The Orchestrator can also park and resume work across the family. A colleague
cannot undo a higher-level hold by resuming or relaunching the same work.
Section 7 distinguishes a yield from a park and a project pause.

**Question Queue, Track Contracts, listeners and summoning (shipped 17–20 December 2026).**

| Command | Effect |
|---|---|
| `propose [--kind …] [--track T1]` | Enqueue an open hypothesis, lemma, counterexample or method into the unified Question Queue (`code/store/questions.py`). |
| `disposition Q… <open\|answered\|duplicate\|obsolete>` | Curate and resolve a Question Queue item (Teacher / Orchestrator) without losing history. |
| `assume --track T1` | Record a precise statement the work needs and nobody has proved, so that plans, questions and results share one Bank entry (`code/store/assumptions.py`). `verify --theorem` checks the whole proof around it, one `case:` at a time, and `WHOLE_PROOF.md` keeps the text. `start project L7` gives the statement a subproject whose answer comes back as a check of L7. |
| `track open` | Orchestrator opens a Track Contract (`T1`…) with `title:`, `target:`, `bridge:` (`A ⇒ Main Theorem`), and `kill:` condition in `probe` phase (`code/store/tracks.py`, [ADR 0005](adr/0005-track-contracts-and-anti-fixation.md)). |
| `track bridge T1 <untested\|plausible\|verified\|refuted> [REF…]` | Record or update the bridge verdict connecting the track's target to the main theorem; required before deepening. |
| `track verdict T1 <promote\|refine\|pivot\|retire> [REF…]` | Orchestrator checkpoint decision: promote `probe → deepen`, refine scope, pivot to a replacement track, or retire to the Retired Graveyard with a concrete obstruction. |
| `track assign Q… T1` (either order) | Bind a question or work item to an active Track Contract. |
| `summon [preset]` / `refer` | Create a fresh colleague with its own notebook and clean context, or refer an existing colleague to an open question. |
| `listen` / `unlisten` | Register or cancel a passive personal listener (`code/hybrid/events.py`); `--repeat --wake` caps and auto-deactivates at `MAX_REPEAT_WAKES`. |
| `revise` / `withdraw` / `anomaly-stop` | Revise or withdraw a record, or trigger a safe anomaly stop. |

**Orchestrator only.** A sitting supports `track open`, `track verdict`, `submit` (a whole proof for acceptance),
`report` (a child's result to its parent), `pause` (with its reason for each
action) and `end-sitting [--await <event>]`. At idle with no outstanding wait
or gate, the Orchestrator must name an event or pause (section 7).

**Compatibility.** Existing runs retain aliases. Legacy `verify_memory` and
`verify-memory` resolve to `verify` with a Bank reference. The old independent
action maps to `strategize --independent`. Old research requests and seminar
proposals retain their original receipts under the unified forms. The earlier fenced blocks
(`board-post`, `qed-ping`, `qed-consult`, `qed-teacher`, `qed-pollinate`,
`qed-interview`, `qed-verify`, `qed-finding` and the rest) are read as the
matching command. Earlier requests for helpers and proposals retain their
original questions, context and approvals when read from the journal. New
prompts use only the `qed` grammar.

### Nothing outside the three parts

The assembler puts all initial material into the same three parts.

1. **The Question** with the relevant claim, Board discussion, human Brief or
   evidence from prior work.
2. **What answers it and when to stop.**
3. **The reference** includes a short introduction, the role’s own fields and
   available tools. The full handbook and programme records are available on demand.

One assembler builds these parts for Hybrid: `prompt` and `assemble` in
`code/hybrid/commands.py`. Every Hybrid call goes through `code/hybrid/loop.py` (`ask`), which
sends the assembled prompt with no other instructions. Private reviews call the
runner directly in `code/shared/private_review.py` (`ask`) with only their packet.

**Referee view.** The material for a checker contains the exact statement,
definitions, hypotheses, mathematical argument, admissible dependencies,
necessary artifacts, any deterministic `Monty` witness output from `check:`, and relevant verification standards. A standalone
independent Strategist receives the question and admissible facts. Neither
receives authorship, the Board, previous judgments, strategic preferences,
a desired outcome or a Teacher interpretation. Escalation may identify the
unclear mathematical step. A private request alone does not make a reviewer
independent.

**What else reaches the provider.** Four things, each mechanical:

| Where | What it adds |
| --- | --- |
| `code/hybrid/mailbox.py` (`call`) | While a turn runs, the mailbox path `inbox.json` and the `live` (or `guided`) section of the help. The agent writes `qed` commands to `requests/NAME.qed` and reads each answer under `answers.NAME` during the same turn; `new` lists every message since the turn began with its receipt. Every working call in every mode has one, and no second (operator) inbox. |
| `code/shared/model_runner.py` & `code/kernel/runtime.py` | Removes budget and quota meters from every prompt (ADR 0003) and enforces the Coordinator (tool-free) / Worker / Referee execution profiles. |
| `code/shared/model_runner.py` | After a model switch, "Read problem.tex and the saved proof before continuing" and the model-switch reference. |
| `code/kernel/providers/{codex,gemini}.py` | For Codex and Gemini, moves the same three parts into the provider's format. |

*Reason.* Before the rewrite, about fifteen places along the Tight call path
appended their own text (orders, command syntax for some tools, notices the
agent did not ask for). Agents received several copies of overlapping rules in
different formats, which defeated the three-part prompt and P3. Tight and Loose
keep that assembly (`code/shared/agent_runner.py` adds the Brief and unread directed Board
messages); bringing them into the network is outside this notebook (section 11).

## 5. Research questions and the Board

### Persistent questions

A role's standing Question travels with every prompt. A particular research
question persists in the original Board discussion, even when everyone has read
it and the investigation has ended. Its answers, qualifications and new leads
can accumulate across sessions. A delivery acknowledgement, a closed thread
or an answered consultation says nothing about whether the mathematics is settled.

The Teacher looks back through those discussions during ordinary synthesis
(section 3). Its family account links the unresolved points worth remembering
and explains what evidence could change them. A colleague can revisit any
discussion even if the Teacher missed it. Several questions can stay live in
the network's memory while nobody is spending quota on them.

The same post can be read today, answered in part tomorrow and revisited
after a discovery next month. Its existing project and message ID are enough
to cite it. A follow-up uses `reply_to`. Related discussions can cross-reference
one another.

**What is missing today?** The Board preserves history in `board/board.jsonl`
and renders it in `board/BOARD.md`. Agents with workspace access can read that
history. A Hybrid turn carries its own question. The temporary live inbox
contains the latest 30 messages to the seat or role. Its `older` lookup
retrieves the previous page by message ID, also available through a `qed`
fence. Earlier pages are fetched on request. In Tight and Loose,
`agent_runner.call` supplies directed unread messages.
A read message can still contain an unsolved problem. A recent excerpt can
omit the most useful earlier discussion.

The [lookup reference](#finding-people-evidence-and-help) explains how to revisit a discussion.
Agents without workspace access can retrieve the same permitted posts through
the Harness and ask the Teacher to interpret them. When a new finding bears on earlier work, the Teacher or Connector
can reply to the old post with a link to the evidence. The original discussion
then becomes visible again in context. Private checks retain their separate
evidence rules.

### Several important questions can coexist

Suppose colleagues are discussing QB, MD and a possible alternative to the
entire reduction. A prover working on QB can notice a useful connection to
MD and reply there. A Strategist can challenge the reduction. Either can
ask a colleague for help. Nobody has to claim a question, accept a task or
maintain a list of questions before doing mathematics.

In 4CT, the Key Prover reported partial coverage of QB in M277. The researcher
reported partial progress on MD in M278. Both messages reached the Orchestrator.
If a new normalization explains some of the remaining QB cases, a reply to
M277 can say exactly which ones and cite the calculation. The Teacher can
explain whether it also changes what the family believes about MD.

When resources are scarce, the Orchestrator can explain on the Board why
one line deserves more effort now, why two can proceed together or what
evidence would make a parked line worth revisiting. Specialists decide how
to contribute within the available resources. A question can remain open
without consuming a slot or repeatedly waking agents.

**Design boundary (updated 20 December 2026).** Board posts hold the conversation,
the Knowledge Bank holds reusable evidence, and the journal records execution receipts,
coordination decisions and checkpoints. The original 16 December baseline added no
separate question or track store; on 20 December 2026 this boundary was refined with two
lightweight, inspectable stores in `research/hybrid/`: the **Unified Question Queue**
(`code/store/questions.py`, `propose`/`questions`/`disposition`) paired with the living
`STATE.md` briefing, and **Track Contracts** (`code/store/tracks.py`, `track open|bridge|verdict|assign`,
[ADR 0005](adr/0005-track-contracts-and-anti-fixation.md)). Questions remain unowned and
only executable work competes for slots, while Track Contracts enforce bridge-first
probing and anti-fixation checkpoints.

### Volunteering when idle

A colleague can leave a thought on the Board for another day. A useful
optional question at a handoff is

> What future discovery, if any, would make you want to return to this question?

For example, a Key Prover might write, “If anyone reconciles the two counting
conventions, I'd like to revisit the remaining cases.” The Teacher or Connector
can later link the reconciliation to that post and invite the prover back.
The prover can also volunteer on seeing a connection to someone else's work.
Several colleagues can offer different contributions to the same discussion.

An interesting lead can wait. A busy colleague can record it and continue
the current investigation. A personal interest alone never wakes a colleague,
starts a periodic search or justifies an interruption. An invitation about
that interest waits for a free moment. No researcher needs to cultivate one.

An idle colleague can follow up when the family has spare capacity and no
ready work would be displaced. If a requested reply, resumed investigation
or other commitment needs the slot, the volunteer saves progress at the next
safe checkpoint and yields. A concrete discovery can lead to an ordinary
investigation under section 6. Idle capacity alone never starts side work.
Volunteers cannot keep the programme from reaching its idle decision (section 7).

### The human as a colleague in HITL

**Director** is the default. The human steers the programme, gives guidance,
decides approvals and controls the run. Researchers can still seek a necessary
human decision. The human receives no unsolicited research invitations and
is excluded from random peer selection.

**Join as researcher** adds the human to the family's roster as `@human`
while preserving every director control. The human can join or leave during
a run. The Board and Activity show their chosen availability and an optional
“I'm working on…” announcement linked to a discussion. A short note about
interests or useful experience helps colleagues know when to invite them.
An announcement leaves others free to investigate the same question.

The human can participate from the UI in ordinary language. The same Board
threads, citations and delivery records serve both human and model colleagues.

- Invite a researcher, ask a question, volunteer on an investigation, request
  a review or bring a colleague into an existing discussion.
- Receive direct invitations, join interviews and pollinations, convene a
  Seminar, give a talk, ask questions or join Coffee. Participation is optional.
- Keep research notes, share an artifact, report an obstruction, post a
  finding or hand off unfinished work. Only deliberately shared material
  enters the network's records. The Teacher and Connector can later bring
  relevant findings back to the human.

**Delegation is an invitation.** The Orchestrator can direct a concrete
question to the human with a reason, the relevant evidence and what an
answer would change. The human can accept, clarify, decline, suggest someone
else or hand the question back. For example,

> **Orchestrator** · @human, you mentioned checking the normalization.
> Could you compare the conventions in M277 and M278? If they count different
> objects, the team needs to know before combining the results.
>
> **Human** · I'll compare the definitions. @detail_prover, could you find
> the smallest example where the two counts differ?

The human can report partial progress and return later. An invitation or
acceptance alone never blocks a branch. If the human explicitly asks colleagues
to wait for their answer, only the affected conversation waits. Other work
continues. The UI shows what is waiting and offers a way to release it.

**Two meanings of a human message.** In the researcher view, a Board reply
is an ordinary contribution. A proposed proof receives the same independent
checks as anyone else's. An explicit director action carries authority.
The composer distinguishes **Contribute** from **Direct**, and approvals
use the existing decision controls. “Yes, I'll investigate” cannot approve
a project, authorize a Seminar, redirect the family or certify a result.
An agent quoting the human cannot issue a director action.

**Availability.** Going away stops new research invitations. Returning to
Director or switching to Auto removes the human from research selection.
In either case, affected colleagues receive the handoff, optional waits
are released and a Seminar can proceed without the human. Published work
and threads survive. Required HITL decisions follow the existing mode rules
and can never be satisfied by silence. Human participation uses no model
slot. Calls invited by the human use normal family capacity and HITL rules.

### Public conversations

The Board carries briefs, direct questions, interviews, pollination and seminars.
A private independent reading stays outside the Board. The sender can choose
among three delivery patterns.

| Pattern | What happens |
|---|---|
| Post | Share information or brief a future colleague. No reply is required. |
| Ask | Request a reply and continue. The reply is an event linked to the request. |
| Wait | Save the continuation, release the execution slot and resume when the specified replies arrive. |

An Orchestrator can ask the Teacher about prior work, the Cartographer about
dependencies and a Strategist about alternatives in the same turn. It can
continue unrelated work while the replies arrive. A private challenge can
proceed alongside those exchanges with a separately prepared evidence packet.

Anyone with Board access may ask a colleague directly. An
exact address reaches one colleague. A role broadcast reaches existing
recipients without spawning an entire new roster. An idle recipient can
be prompted for a reply. A brief for a future colleague waits until that
address becomes active. A recipient can answer, decline, ask for clarification
or explain what a sustained investigation would require.

**A wait suspends one conversation.** The colleague remains available for
other questions. Suppose the Teacher asks the Cartographer whether
two routes need the same lemma. While the map is being checked, a prover asks
the Teacher where the old proof is. The first conversation can stay parked
while the Teacher answers the second. The later answer from the Cartographer
resumes the original conversation with its saved context. Only one public call
for that colleague runs at a time. The wait never admits public mail into a
private reading.

**Threads.** A pollination invites a sample of peers to contribute leads.
An interview gathers replies from named colleagues. A seminar convenes a
group with brief talks, a questions and critique round with optional
participation, and one shared Coffee. The opener closes a thread with its
summary. A suspended opener can resume that responsibility. Closing a
discussion leaves the linked research question available.

## 6. How research grows

### Opening a project

The first sitting begins with the original theorem and human Brief on the
Board, including any queued guidance. The local Orchestrator chooses how to
begin. It may consult the Strategists, request a survey, run Tight or pursue
another question. No compulsory panel or survey precedes that choice. Continue
uses the journal and does not repeat the opening.

A Board discussion can lead to a quick answer, a series of experiments or
a sustained investigation. If the inquiry needs its own team and files, the
participants can open a linked project in Hybrid, Tight or Loose mode.
The original discussion, Bank evidence and checkpoints travel with it. A
useful answer can arrive at any point, including after an investigation
has been parked. No intermediate promotion steps are required.

**Proof construction.** Agents decide how to prove a proposition. A short
argument can be written directly. A hard one can go to DECOMPOSE, a sustained
investigation or the Tight cascade through `prove`. Verification is the
part nobody can skip. No proposition counts as established, can be cited as a
fact or can support another result until the Detailed Verifier has passed it
(section 3), and a whole theorem still needs the full acceptance cascade of
section 2. A proof offered in a Board reply or a notebook remains a proposed
argument until then.

*Reason.* A three-line argument may need no decomposition. Its verification
still has to establish the same claim under the same hypotheses.

**Direct paper lookup vs. deep literature survey (updated 20 December 2026).**
For quick lookups, any researcher can use read-only `paper search`, `paper arxiv:ID`,
or `paper https://URL` (`code/hybrid/paper_reader.py`, cached and SSRF-guarded) as well
as Claude `WebFetch`. Isolated `literature` (`literature_survey`) is reserved for deep
multi-paper obstruction and verbatim-hypothesis audits when a line of attack needs
context-isolated synthesis. Existing citations can always be retrieved from the Bank.

### Autonomous research and shared capacity

**Hybrid has no internal funding system.** In Auto every agent can initiate
research. This includes experiments, consultations, interviews, pollination,
independent readings, sustained investigations, Tight pipelines, Seminars
and subprojects in any supported mode. There are no individual allowances, grants,
or internal spending receipts, and no question is exclusive. To prevent ungrounded
over-fixation on dead-end sub-lemmas, **Track Contracts** ([ADR 0005](adr/0005-track-contracts-and-anti-fixation.md))
add deterministic checkpoint budgets per track (`probe=3` cycles before proving the
bridge to the main theorem, `deepen=8` cycles, `stall_count` cap = 2) that wake the
Orchestrator for an explicit `promote | refine | pivot | retire` verdict rather than
cutting off work silently.

The decision to start belongs to the initiator. The dispatcher makes the work
ready and reports any wait. The Orchestrator can intervene when priorities
compete. Only the Orchestrator or a human can displace another colleague's
ongoing research. A full family needs no new permission to start queued work
when a slot becomes free.

**Boundaries.** HITL retains existing human decisions, including gates for
new investigations, pipelines where applicable, Seminars, subprojects and proof
submissions. Automatic initiation preserves private reviewer isolation,
verification standards, live parent links, branch state, stops and hard limits.
A colleague in an isolated reading can contribute publicly only in a separate
eligible session. A newly created child shares the family's execution slots
and quota brakes. Opening another project never creates capacity.

**Visibility before action.** An initiator can see related work, recent
outcomes, likely participants, waiting work and available family slots. For
example, a Seminar could bring together fifteen colleagues for short talks,
optional discussion and one Coffee while three investigations are waiting
for four occupied slots. The opener can narrow the audience, consult one
person or go ahead. The Orchestrator receives notice of substantial starts,
including Seminars, pipelines and child projects. Delivery of that notice
never gates the start.

**Learning across rounds.** A long investigation can be worthwhile even
when its original proof fails. At natural checkpoints the colleague can ask

> What have I learned since I last reconsidered this investigation?
> How has that changed the prospects of answering the original question?
> Would another approach, colleague or future discovery make progress easier?
> Is this a good point to share what I learned and leave the question open?

These questions belong in ordinary handoffs. They trigger no extra review
call, timer or compulsory change of direction.

**Example.** Two slots are occupied by a QB prover and a verifier, one by an
MD researcher and one by a Strategist exploring another reduction. A Decomposer
starts an investigation of a different QB factorization. It is ready immediately
and waits for a slot. If it can unlock the other lines, the Orchestrator can
prioritize it, invite collaboration or ask a current researcher to checkpoint
and yield. Otherwise it can let ordinary scheduling proceed.

## 7. Orchestrator sittings

### Family and local decisions

Each Hybrid child has a local Orchestrator for its mathematical programme.
The root coordinates competition for family capacity and can intervene across
projects. A common Teacher and Connector follow the family. Each Cartographer
maintains local relationships visible across the family. The human can
intervene at any level. Tight and Loose children keep their own engines.

### Closing and reopening

Acceptance of the original goal freezes new research in that project and
its descendants. The Board announces the proof. Active researchers checkpoint
and report unfinished discoveries. The Teacher consolidates the final account
and the closeout preserves the proof, research report and remaining questions.
Recovery continues a partial closeout without reissuing completed work.
A child closes locally and reports back to the parent, which can reconsider
the affected investigation. A human can reopen research on a generalization
with the accepted proof and its precise scope preserved as prior evidence.

A sitting opens when an event needs the Orchestrator's judgment. It can ask
several questions, read replies, inspect evidence, coordinate work and update its
decisions before closing the sitting. Each action gets a journal entry before
execution and a result afterwards. The next turn can use the change since
the last decision without rebuilding the entire project summary.

The Orchestrator can continue a productive direction. A useful account of
that decision identifies what the latest round established, which assumption
still matters and what the next effort could resolve. The programme questions
in section 3 help it notice when a different approach is worth considering.

### When to intervene

The Orchestrator's ordinary sittings include the following questions.

> Which investigations are changing our understanding of the problem?
> Who is waiting, and what might their contribution unlock?
> Are colleagues unknowingly investigating the same difficulty?
> Are we concentrating too much attention on one approach?
> Which work would benefit from another colleague, and which from being left alone?
> If we start this now, what else has to wait?
> What would my intervention improve that the colleagues cannot resolve themselves?

Priority affects the next available slot. A requested checkpoint yields a
slot while leaving the work eligible to return. Parking keeps it suspended
until an authorized resume or its recorded condition is satisfied. A redirect
explains a priority change and leaves the mathematical method to the recipient.
None of these actions requires a programme-wide pause. The Orchestrator
can close a sitting and let productive work continue unchanged.

| Decision | Effect |
|---|---|
| End the sitting | Ongoing work continues. Replies and relevant events can open another sitting. |
| Await a named event | Persist the condition and release the slot. The matching event, director intervention or an urgent invalidation can wake the Orchestrator. |
| Pause research | Explain why the available alternatives cannot change the evidence, announce the pause on the Board and write an interim report. Research remains paused until Continue. |

For this decision the programme is idle when no ordinary research is running
or ready. Volunteer activity and waits solely for side interests do not
postpone that decision. Volunteers yield at a safe checkpoint if needed for
the sitting. A pause also suspends voluntary work.

If the programme is idle and there is no outstanding ordinary wait, gate or pause,
the transition to idle wakes the Orchestrator once. It can initiate research,
reconsider the programme, await an external change or pause. In this state,
`end-sitting` must
name an event to await or be a pause with its reasons. A plain `end-sitting`
is refused with that explanation, and the Orchestrator chooses again. The
Harness checks that a wait names an identifiable source capable of producing
the event. Examples include a pending review, a linked child's report, provider
recovery or a required human decision. An optional invitation to the human
is insufficient grounds to wait for the whole programme. “Await a new discovery” with no
research in progress has no such source. If the source disappears, the wait
returns the reason and the Orchestrator can decide again. The UI shows what
is awaited and highlights when only the human can move the project forward.
Elapsed time alone never starts another deliberation. See
[ADR 0002](adr/0002-no-pause-ladder.md).

### What the Orchestrator sees

The family overview groups activity by investigation, including its origin,
participants, latest finding, outstanding difficulty, dependent work and what
it is waiting for. It distinguishes executing calls, ready work, suspended
conversations, parked investigations and volunteers. It shows occupied and
free slots, available colleagues and unavailable providers. The Orchestrator
can follow an invitation back to its source and see all the investigations
it generated, including descendants in other projects.

An illustrative on-demand overview might contain this summary.

```text
4CT family · 4 of 4 slots occupied
QB normalization · Key Prover #3 and Detailed Verifier
  New case argument under review. Overlapping classes remain unresolved.
MD reduction · Researcher #2
  Counting discrepancy may affect QB.
Alternative reduction · Strategist #1
  Could a different approach avoid STEP8?
Ready · Decomposer #2, alternative factorization of QB
Parked · Three investigations with recorded conditions for returning
Volunteering · Key Prover #1, MD counting discrepancy
```

Ordinary sittings receive consequential changes since the last decision.
Details are available on demand. No separate allocation review runs after each
call. Actual usage belongs in the human UI. Agents receive no quota percentages,
running meters, speculative token estimates or internal budget summaries.
Provider readings drive configured brakes and Safe Stop Now. This supersedes
the optional budget summary in [ADR 0003](adr/0003-budget-as-words.md) for Hybrid.

## 8. The dispatcher

### Approval inbox

Each HITL action has its own durable gate and revision. The inbox identifies
the requester and investigation and supports approval, rejection, revision
and approval of a selected group. An edit replaces the pending revision.
Obsolete actions are withdrawn. Unrelated work keeps running. Switching to
Auto releases eligible pending actions and preserves explicit rejections.
Switching back checks the current mode before each new launch. A stale
decision cannot approve changed work.

### Methodologist

Existing execution records support review of repeated investigations,
waits despite spare capacity, later uses of discoveries, unproductive
consultations, recursive growth, rediscovery of earlier results, reversals of
interventions and unsolicited contributions that changed the programme.
These are leads for reading the underlying evidence. They confer no score,
quota, automatic sanction or incentive to produce more events.

One supervised dispatcher runs beside each project's heartbeat. It replaces
the fixed schedule of the old decision loop, which has been removed. The family root coordinates
capacity and family-wide Teacher and Connector work. A child dispatcher handles
its local conversations and calls and forwards relevant changes to the root. Delivery
continues to respect reciprocal links, parent branch state and project stops.

### Sharing execution slots

Concurrency limits simultaneous model calls. A family can retain twenty-five
investigations, eight linked projects and twelve suspended conversations
with four execution slots. The family counts each running call once across
the whole tree, including watchers, helpers, reviewers and the Orchestrator.
No colleague or project reserves a permanent slot. Waiting for a reply, a
child, a Seminar phase or human approval consumes none.

When a suitable slot becomes free, the dispatcher selects eligible calls in
this order. Stops and hard limits apply before any new call.

1. Director interventions, urgent invalidations and any necessary stop handling.
2. Replies and checks that actually unblock waiting work.
3. Work explicitly prioritized by the Family Orchestrator.
4. Other ready research, sharing turns fairly across projects and colleagues.
5. Voluntary side interests with a concrete reason to return.

Urgent notices and stop signals can be delivered without a model slot.
Scheduling priority alone never interrupts a running provider. An Orchestrator
intervention uses the safe checkpoint rules below. The dispatcher records why
a call is waiting, including occupied slots, unavailable providers, an unresolved
dependency, a human gate or a parked parent branch.

**Avoiding monopolies.** A consultation inherits its originating investigation
for scheduling. Nested requests, child projects and Seminar invitations retain
that lineage. Ten recipients do not give one investigation ten independent
places ahead of a waiting peer. Only an actual dependency gets unblocking
priority. Progress updates and optional follow-ups return to ordinary scheduling.
Rotate among competing lines and give long-waiting eligible work a turn even
during a stream of follow-ups. Human stops and urgent corrections always take
precedence. A burst of descendants is visible to the Orchestrator, which can
coordinate overlapping work without imposing an arbitrary cap on delegation.

**One-slot example.** A prover awaiting a verifier saves its continuation
and releases its slot. If the verifier needs clarification, it also releases
the slot. The prover can answer in a separate conversation. The verifier
resumes with only admissible clarification, records the verdict and releases
the slot for the original conversation. A parent waiting on a child and a
Seminar opener waiting on speakers follow the same rule.

### What wakes whom

The dispatcher can see a source type, revision, explicit links, addressees
and changes recorded by colleagues. It routes on those facts. Deciding that a
pattern matters mathematically belongs to the recipient. A candidate event
can be batched with others. It creates no obligation to post or open more work.

| Observable event | Initial delivery |
|---|---|
| Direct question, invitation, reply, decision or intervention | The addressed colleague or waiting conversation. |
| Research post, finding, report, handoff or checkpoint index | Evidence extractor. It can follow the source links and decide what to preserve. |
| New or revised evidence, question link or claim status | Cartographer and Connector. One examines dependencies, the other possible transfers. A provisional connection retains its uncertainty. |
| Correction, changed dependency, reported disagreement, debrief or evidence linked to the family account | Teacher. It decides what changes the account and whom to brief. |
| Reported counterexample, failed prediction, shared prerequisite flagged by the Cartographer or substantive revision flagged by the Teacher | Observing Strategists. Each can challenge the framing without convening a panel. |
| Substantial start, contention raised by a colleague, completed work, child return, briefing, changed prerequisite, awaited event or transition to idle | Orchestrator, subject to section 7. Routine notices can be batched. |
| Refutation of a recorded prerequisite | Immediate notice to the Orchestrator and affected work, plus correction of linked records. |

These are entry points. A colleague can alert another directly, revisit an old
source or raise a question that nobody anticipated. No recipient needs to wait
for a chain of watcher reports. An independent Strategist receives none of
these deliveries during the reading.

A watcher's own posts cannot wake it. Each derived entry carries its underlying
source IDs and revisions. A summary, quotation or cross-post of unchanged
evidence cannot cause a new cycle of extraction and synthesis. A genuinely
new deduction or relationship cites those sources and records what changed.
Direct questions retain their own IDs even if they refer to familiar evidence.

**Demand-driven curation (20 December 2026).** To prevent watcher push cascades
and quota leaks (`code/hybrid/wakes.py`, verified by `code/tests/test_quota_leaks_and_conformance.py`),
Cartographer and Extractor outputs no longer automatically chain-wake the Teacher or
Orchestrator. Teacher updates `STATE.md` on demand when `curation_delta()` crosses
threshold, and only wakes the Orchestrator on an explicit `DECISION_NEEDED` signal or
an urgent prerequisite refutation. Voluntary peer completions do not wake the
Orchestrator, and `--repeat --wake` personal listeners cap and auto-deactivate after
`MAX_REPEAT_WAKES`.

### Delivery and recovery

1. **Notice.** Board, Bank and report writes signal the dispatcher.
   It also rereads the durable files every three seconds to catch writes from
   other processes and changes missed during a restart.
2. **Match.** Per-recipient cursors track what has been scanned. A durable
   delivery record identifies the project, recipient, event ID and revision.
   The dispatcher records matching work before advancing the scan cursor.
   Existing Board read positions alone cannot establish acknowledgement.
3. **Batch.** Ordinary changes accumulate until about five quiet seconds or
   sixty seconds overall. Large batches split into groups of about forty,
   oldest first, with their position and total count. Urgent messages bypass
   this delay.
4. **Deliver.** A listening agent receives the batch in its live inbox.
   Otherwise it becomes the next eligible turn. A private reviewer never
   acquires a public inbox. Only one call for a watcher runs at a time.
5. **Acknowledge.** The recipient confirms which messages it considered.
   Confirmation can accompany a reply. An unanswered question remains
   visible independently of the scan cursor and the lifetime of the call.
6. **Resume.** Each waiting conversation saves its message or private request
   IDs, reply condition, evidence and continuation, then releases its slot.
   The colleague can answer other questions while it waits. A matching reply
   makes only that conversation ready. If the colleague is busy, it resumes
   when available. A reply that arrived before suspension is already available.
   Ready conversations take precedence over voluntary side work.

| Delivery state | Durable meaning |
|---|---|
| Pending | A particular recipient is owed this event revision. |
| Delivered | The event reached a prompt or inbox. The recipient may still be working on earlier material. |
| Acknowledged | The recipient considered the event. Informational delivery ends here. |
| Answered | A substantive reply, decline, clarification request or proposal returns control to the caller. A progress update only acknowledges receipt. |
| Cancelled | An outstanding request was withdrawn. Releasing just the wait leaves the request active. |

A decline or failed call returns control to the requester. A reply can resolve a wait
while the mathematics remains open. On recovery,
unacknowledged items are eligible for redelivery with their original IDs.
Recorded replies, posts, launches, human decisions and completed work are reused.
A new grouping of the same events cannot authorize duplicate effects.

### Urgent events and interruption

Explicit director interventions, a refuted prerequisite, a child disproving a necessary
parent assumption, withdrawn human approval and stop requests bypass ordinary
batching. Immediate delivery means the event is recorded and routed promptly.
A busy provider may only read it at its next opportunity.
Ordinary contributions by the human follow the same routing as peer research.

For a mathematical change, the Orchestrator receives the affected question,
exact dependency and revision, evidence, active calls and checkpoint
options. It decides what can continue, what needs a warning and where a
checkpoint is warranted. Before applying a decision the Harness rechecks the
active call, current branch and park state, dependency version and applicable human
approval. A similar claim or an unrelated branch is insufficient grounds to
interrupt work.

For a scheduling intervention, the Orchestrator names the work, the current
reason and what should wait or proceed. The dispatcher rechecks the target
and any claimed contention before requesting a yield. A stale request cannot interrupt
a replacement call. Parking a branch prevents new descendant calls and
checkpoints active descendants safely. A late reply is saved for resumption.
Releasing one hold preserves any others, including a parent stop.

Withdrawn human approval blocks new calls on the affected work. Human stops
and hard limits take precedence over deliberation. A normal Safe Stop remains
quiet. Safe Stop Now requests a wrap-up. A stopped project queues messages
for delivery before new research on Continue.

### Edge cases

| Case | Handling |
|---|---|
| Dispatcher failure | Record health in the heartbeat. Restart once. A second failure initiates Safe Stop, a Board notice and an interim report. |
| Crash during a call | Reconcile the journal and individual delivery receipts before retrying. An uncertain external effect needs reconciliation before another attempt. |
| One family slot | A waiting prover releases its slot so a verifier can answer. The waiting prover retains its checkpoint and reply address. |
| Circular wait | Detect cycles in outstanding waits, accounting for any-reply alternatives. Return the blocked chain to the participants and Orchestrator so they can revise the requests. |
| Missing or detached recipient | Resolve the wait with the reason and preserve partial results. A detached child cannot start new work on the parent's authority. |
| Busy private reviewer | Hold public messages for a later public conversation. Never append them to the review or reuse its private session for public dialogue. |
| Human approval pending | Hold the affected action. Conversations and unrelated eligible work can continue within capacity. A gate is not an idle transition. |
| Event flood | Keep urgent delivery available and avoid starving ongoing investigations. All model calls count against family capacity and pass a stop checkpoint before starting. |
| Family changes | Route by stable project and recipient identity. Recheck the live parent chain before starting child work or acting on a late return. |
| No work remains | Apply the single idle transition in section 7. An unresolved mathematical question alone does not create a retry loop. |

## 9. Where each part lives

| Part | Module |
| --- | --- |
| Sittings, jobs, every Hybrid agent call (`ask`), closeout, upgrade of older runs | `code/hybrid/loop.py` |
| Opening panel (Literature Survey → independent Strategists → Orchestrator + researchers), family roster, `summon`, `recall` | `code/hybrid/opening.py` |
| Board routing, delivery receipts, wake events, demand-driven evidence scanning, watcher effort policy | `code/hybrid/wakes.py` |
| Durable records in `research/hybrid/`, job store, approval gates, overview | `code/store/jobs.py`, `code/store/records.py` |
| Unified Question Queue, living `STATE.md`, `curation_delta()`, process telemetry | `code/store/questions.py` |
| Track Contracts (`T1`…), bridge-first gates, cycle budgets, Retired Graveyard | `code/store/tracks.py` |
| Revision-aware dependency graph & `what-if`/`without`/`gaps` query engine | `code/store/map.py` |
| The `qed` grammar, three-part prompt assembly, lookups and seat mail | `code/hybrid/commands.py` |
| Command effects, authority checks, replayable receipts | `code/hybrid/actions.py` |
| The live mailbox during a turn (`inbox.json`) | `code/hybrid/mailbox.py` |
| `@network` Messenger translation & forwarding | `code/hybrid/mail.py` |
| Personal listeners (`listen`/`unlisten`) & capped repeat wakes | `code/hybrid/events.py` |
| Track-filtered idle peer sampling & fair draw | `code/hybrid/initiative.py` |
| Isolated Referee review + `Monty` Python `check:` witness runner & proof acceptance | `code/hybrid/review.py`, `code/shared/agent_workspace.py` |
| Direct cached SSRF-safe arXiv / HTML / LaTeX / PDF reader (`paper`) | `code/hybrid/paper_reader.py` |
| Methodologist seat & process-telemetry watch | `code/hybrid/method_watch.py`, `code/shared/methodology.py` |
| Execution kernel, Coordinator/Worker/Referee profiles, quota brakes & provider CLIs | `code/kernel/{runtime,invoke,brakes,codex_usage}.py`, `code/kernel/providers/{claude,codex,gemini}.py` |
| Family authority, HITL review and shared slots | `code/shared/family_chair.py`, `code/shared/family_capacity.py` |
| Offline preview and migration of older records | `code/hybrid/migrate.py` |
| Prompts (5 clean folders) | `prompts/{hybrid,roles,tight,loose,shared}/` |
| Web API & React 19 UI (Editorial Brief Research Map, Slack-style Board, Flow, skeletons) | `ui/server.py`, `ui/routes/*`, `ui/web/src/` |
| Architecture DAG & conformance test suites | `code/tests/test_architecture_dag.py`, `code/tests/test_quota_leaks_and_conformance.py`, `code/tests/test_tracks.py`, `code/tests/test_paper_and_verify_check.py` |

## 10. Migrating existing runs

Migration has two parts. **Record migration** preserves execution state.
**Retrospective consolidation** queues earlier evidence for the watchers.
Neither resumes a stopped run, replays completed research or turns a historical
suggestion into a launch.

### Preserve execution state

- `python code/hybrid/migrate.py <project>` (or `PYTHONPATH=code python -m hybrid.migrate <project>`)
  previews the linked family without starting a model: per project, the Board boundary,
  the number of sources and the unfinished journal rows.
- `--apply` writes a receipt to `research/hybrid/migration.json`: the Board
  message boundary, the last journal number, a revision for each source (Board
  messages, finished journal rows, notes, checkpoints, Teacher, graph and finding
  records, Bank entries) and the unfinished rows. It retires an unfinished legacy
  `rescue` action with a journal note and replays the family's knowledge records
  locally (`modes.tight.institution.consolidate`, no model calls). A second pass keeps the
  first boundary. Journal numbering is never changed.
- Without migration, the first Continue upgrades the run itself. When there is no
  `sitting` record, `code/hybrid/loop.py` (`run`) ends the run if a proof was accepted under
  the old journal, after the original consistency checks. It retires every other
  unfinished old action with a journal note instead of resuming it; the
  Orchestrator can ask for that work again.
- Branch receipts, `goal.json`, checkpoints, approval gates, child links and stop
  state are read as they are.

### Recover what the family learned

`--retrospective` together with `--apply` queues every source revision not yet
covered for the Evidence extractor, once per revision. On Continue the extractor
files records from them, and those records wake the Cartographer, Connector and
Teacher as any new evidence does (section 8). The Orchestrator then chooses what to
pursue. The passes use provider quota and follow the normal approval, capacity and
stop rules. Existing verification provenance survives, and no retrospective
record promotes a claim.

### 4CT as a worked example

At review on 16 December 2026 the parent had **17 completed journal decisions**
and **278 Board messages**. STEP8 had **294 Board messages**. The two local
lemma stores contained 45 records, all proposed or reported. These counts
describe those stores only. The family also has mathematical evidence in
reports, artifacts and decisions.

Decision 17 includes the final Board handoffs M277 and M278. The Orchestrator's
snapshot shows only recent decisions, so without the retrospective that evidence
would be invisible to the other watchers. These are the distinctions the family
needs to keep.

| Evidence | What the family needs to remember |
|---|---|
| QB, M277 | The Key Prover reports 95 of 394 normalized direct failures covered. The other 299 remain open. QB cannot be used as a complete exclusion. |
| MD, M278 | The reported 33-case argument, computational checks, provisional 38-case derivation and remaining open groups have different evidential status. Their counting conventions need reconciliation before combining totals. |
| Adversarial report | Preserve the reported 1,292-vertex structural counterexample separately, with the exact selection criterion it challenges. |
| Independent review | Link each pass to the precise arguments audited. A pass on earlier hand proofs does not settle the new QB or MD extensions. |

The migration preserves the earlier STEP8 closeout. A useful connection to
a child result does not reopen the child or start new work there.

## 11. Scope

- **Commands.** The verbs and options are those of the handbook and section 4;
  `help` lists them in each call.
- **Decision records.** ADR 0002 describes the single idle wake-up. Section 7
  specifies how volunteers yield for it and the Hybrid capacity view beyond ADR 0003.
- **Other modes.** The shared dispatcher also hosts Tight and Loose. Their
  native stage and referee protocols differ from Hybrid's decision loop.
  Section 12 describes the proposed common network capabilities.

## 12. Design for an adaptable research network

**17 December 2026 · design direction (implementation status updated 20 December 2026).**
Sections 1–11 preserve the baseline Hybrid design and its 20 December updates.
Most core capabilities proposed in Sections 12–16 have **now shipped**: the layered
execution kernel (`code/kernel/`), opening panel (`code/hybrid/opening.py`), family
identities & capped roles, `summon`/`refer`/`revise`/`withdraw`, personal listeners
(`code/hybrid/events.py`), revision-aware graph queries (`code/store/map.py`: `what-if`,
`without`, `requires`, `affects`, `alternatives`, `compare`, `gaps`, `why`, `changed`),
`@network` Messenger (`code/hybrid/mail.py`), Track Contracts & anti-fixation gates
(`code/store/tracks.py`, [ADR 0005](adr/0005-track-contracts-and-anti-fixation.md)),
and the Editorial Brief Research Map + Slack-style Board (`ui/web/`). Items still
remaining as future design notes (such as OS-level workspace sandboxing for shell
tools, a local semantic retrieval index, and interactive graph time-scrubbing UI) are
kept below for reference. The design applies to Tight, Hybrid and Loose.

The aim is a family of researchers that can improve how it works while pursuing
a theorem. A project can solve its problem without inventing a single convention.
Another can leave useful mathematics, methods and tools to its family even when
the theorem remains open.

### 12.1 Four activities, overlapping participants

| Activity | Central question | Example from one researcher's day |
|---|---|---|
| Research | What can we discover or establish? | Construct a boundary counterexample. |
| Coordination | Who could make use of this or work with me? | Invite two colleagues into the discussion. |
| Shared understanding | How does this change the family's understanding? | Notice three arguments rely on the same premise. |
| Adaptation | What could improve how we work? | Create a shared catalogue that records the premise for each example. |

A colleague may do all four. These levels describe the subject of the work.
They confer no rank. A Watcher is a researcher paying sustained attention to a
pattern. A Methodologist identifies avoidable work and opportunities to simplify.
Both can emerge from ordinary collaboration. QED supplies initial specialists
so a new family has useful perspectives before developing its own.

Influence runs both ways. A prover can contest the Teacher's interpretation.
A Methodologist can point out a redundant check. A group can retain its competing
practice and show why. The Orchestrator keeps the programme coherent, notices
neglected alternatives, resolves actual contention and preserves the human's
objective. Long periods of useful research without an Orchestrator call are healthy.

### 12.2 Where the kernel ends

**Boundary test.** Could a colleague make this change with the authority,
information and resources they already have? If so, it will often belong in
the editable network. A change to who may read, spend, stop, approve or
certify something requires a protected operation. Writing a record cannot
grant those powers.

| Kernel responsibility | Choices left to the network |
|---|---|
| Authenticate the actor and resolve family, project, session and evidence boundaries. | Develop expertise, invite colleagues, form groups and describe their interests. |
| Preserve original human instructions, approval mode, explicit rejections and protected settings. | Interpret research priorities, propose alternatives and choose methods. |
| Apply family capacity, provider permissions, quota brakes, safe interruption and parent lifecycle rules. | Decide what to pursue, where extra colleagues could help and what to park. |
| Keep attributable, durable revisions, validate references, recover interrupted operations and expose history to the human. | Organize knowledge, choose conventions and disagree about interpretations. |
| Protect independent evidence packets, verification receipts, invalidation and final acceptance. | Explore conditional claims, choose intermediate checks and create additional research practices. |
| Enforce tool isolation and the permitted effects of requests. | Build tools, share instructions and combine existing capabilities into new working arrangements. |

The kernel has no model deciding mathematical relevance, choosing successful
research practices or allocating grants. Its tests concern identity, authority,
evidence status and execution. Its behaviour should remain predictable even when
the network is wrong about the mathematics.

**A real boundary needs enforcement outside agent-writable files.** A schema
or a prompt cannot protect a stop marker, verification receipt or event log from
a shell with write access to it. The target design separates the supervisor's
protected state from research workspaces. Agents see filtered views and submit
requests through a channel bound to the active call. A research file is evidence
of work. It cannot double as a grant of authority. Until this isolation exists,
describe a workspace convention as a convention. Do not promise sandboxing.

### 12.3 Editable research arrangements

Start with the Board, threads, Bank, graph, notebooks and execution journal.
Keep a single authoritative home for each fact. A question lives in its thread,
a verification in its receipt, a working calculation in its artifact. The
network record describes how these pieces are used together. There is no
second task system. The experimental SQL workspace remains available for
whatever researchers find helpful.

**Proposed record shape.** A stable identifier, revision, scope, purpose,
attributed origin, links to evidence and prior revisions, and a small body
specific to the kind of change. Attribution carries no exclusive ownership.
Personal observations and one-off collaborations need no registration ceremony.
Here is an illustrative record for a recurring interest.

```yaml
id: interest/boundary-obstructions
revision: 3
scope: group/boundary
origin: researcher/17
purpose: Which new examples change the obstruction in STEP8?
sources: [board/M41, graph/L37]
body:
  interested_in: [boundary extensions, terminal pairings]
  events: [finding_added, dependency_revised]
  reader: researcher/17
  discussion: board/M41
  replaces: interest/boundary-obstructions@2
```

The interest describes what to notice. It cannot confer access to a private
discussion, create a provider session outside family capacity or run arbitrary
code when a record changes. A description of a tool can refer to a versioned
artifact. Execution still passes through the ordinary tool boundary.

**A change from suggestion to use**

1. A colleague describes a practice in an existing discussion. A personal copy
   or a group adoption links to the source revision. A suggestion alone has no
   execution effects.
2. The supervisor derives the actor from the call, checks scope and references,
   and compares the proposed base revision with the current one. A conflicting
   edit can become an alternative. Silent last-writer replacement loses dissent.
3. A valid change and its source are recorded durably before effects are
   dispatched. The originating request and revision identify retries. Replay
   after a crash cannot launch the same colleague or Seminar twice.
4. The applicable view is rebuilt for affected participants. A running call
   continues with its existing research context and can receive a change notice.
   Revoked access, stops and invalidated evidence take effect at the enforcement
   boundary immediately. Old conversation context cannot authorize a new action.
5. A correction or rollback points to an earlier revision in a new entry.
   Existing results retain the version they relied on. Undoing a convention
   cannot unspend quota, retract a delivered message or erase an experiment.
   A changed tool may require rechecking downstream claims.

**Scope and disagreement.** The family supplies shared resources. A project
can adopt, decline or derive local versions of practices. Groups can overlap
across projects. An investigation can choose between conflicting conventions.
A personal preference affects only that researcher. Visibility alone never
activates a practice. When two defaults conflict, the last unambiguous working
arrangement continues for affected work. Alternatives remain available locally.
The Orchestrator can resolve an immediate coordination conflict without deciding
which method is universally superior. Protected constraints apply in every scope.

**Forms of change**

- A personal technique can spread by example. No central approval or adoption
  counter is needed.
- A group can agree to use a shared catalogue, discussion convention or local
  Watcher. A reversible change to a shared default is visible with its rationale,
  affected participants and recovery path. The participants choose whether
  to adopt it. A project-wide default still permits local variation.
- A researcher can publish a tool with its purpose, inputs, outputs, assumptions,
  example, artifact revision and known limits. A colleague can inspect or fork
  it. Registration never executes it. Revisions cannot inherit expanded privileges.
- Researchers can propose new arrangements of existing operations, including
  when to seek independent readings, which colleagues to invite and how to
  organize records. A genuinely new kernel operation or QED source change
  remains a separate human-reviewable engineering proposal. Auto continues
  under the authority already granted.

### 12.4 One family, several overlapping structures

| Structure | What it represents | Consequence |
|---|---|---|
| Administrative tree | Parent project, originating branch and descendants | Stops, Continue, capacity and provenance follow the real family links. |
| Mathematical graph | Directed, typed links between claims, with confidence and hypotheses | Claims can cross projects. A conjectured link never certifies a result. |
| Collaboration network | Who works together around which questions | A colleague can belong to several groups without duplicating an identity. |
| Observation network | Which people care about which changes | An interest may cover one claim or several projects. |
| Methodological network | Which groups use which versions of a practice | A child can innovate locally and a parent can adopt that innovation later. |

A persistent discussion with participants, resources and a shared notebook
can function as a research group. Start there before adding a new entity.
A message exchanges information. A consultation seeks a perspective. An
invitation allows sustained collaboration. A subproject provides a distinct
question, environment and lifecycle. An Interview, Pollination or Seminar is
a form of thread. The Seminar retains brief talks, optional substantive Q&A
and one shared Coffee. No compulsory ceremony follows a stall or discovery.
Existing Tight recovery paths need separate reconciliation with this design.

**Inheritance.** Human authority, safety and execution boundaries follow the
administrative tree. Mathematical evidence travels with provenance and access
limits. Interpretations can differ. Methodological inheritance is selective and
versioned. Colleagues are discoverable and can be invited. Group membership
never reactivates a stopped child. Independent projects may later use explicitly
shared examples. Automatic transfer of private knowledge to unrelated families
remains outside scope.

### 12.5 Opening diversity and subsequent research

Tight, Hybrid and Loose are starting arrangements over a common runtime.
Tight has a prescribed sequence where stage order or completeness matters.
Hybrid starts with distributed initiative. Loose starts with one lead Key
Prover who can seek help. A group can adopt an alternative organization using
existing capabilities. A named mode's human-selected obligations, manuscript
authority and verification rules survive local experiments. A changed working
practice cannot silently switch the project's execution mode.

For a fresh Hybrid root, Literature Survey goes first and contributes provisional
source notes to the Knowledge Bank. The configured N Strategists then consult
the same frozen Bank evidence in independent first readings, subject to capacity.
For a Hybrid child the initiator chooses the opening (§16). Freeze the original
sources and each reader's permitted selection before proposals circulate.
Seat count and concurrent calls are separate. A delayed reader gets
its designated opening evidence even after other researchers have published. Isolation
includes workspace and provider history. Any permitted tools operate on the
opening material. A clean opening does not require hiding later public history
from the researcher forever.

Once all selected readings have a recorded outcome, the Orchestrator and
two ordinary researchers receive the available contributions together.
A failed reading is marked unavailable. The researchers choose their own
questions. Neither a Strategist nor the Orchestrator needs to recruit them.
The operator can change the number of researchers or disable them. No
prescribed map, minimum number of routes, critique or synthesis follows. An opening
contribution can be a counterexample, experiment, alternative formulation,
literature lead or question. The researcher remains available afterwards.
Continue resumes unfinished work without repeating completed openings.
Later independent readings remain available using a fresh, explicit packet.

Subsequent staffing follows the mathematics. Four available calls might explore
different routes, later concentrate on one shared obstruction, then disperse
to integration, boundary cases, generalization and independent assessment.
No route has a funding entitlement. No agent has a delegation quota. A long
solo calculation can be useful. The warning sign is one person originating
every hypothesis, interpreting every failure and deciding what alternatives
survive while colleagues only verify successive drafts.

**Researcher identity.** A persistent colleague retains an address and a
notebook across changes in interests. A Detail Prover can develop expertise in
enumeration, publish a tool and become a Watcher for related examples. A
colleague can create a novel specialization and invite someone to inhabit it.
`who` can show original specialization, self-described interests, current
questions and examples of actual contributions with links. The Teacher can
notice emerging expertise. A label never grants credentials or merges private
histories. Two people sharing a specialty have distinct notebooks. An authorized
handoff shares relevant work, with separate contexts for blind review.

### 12.6 The Board expresses mathematical demand

A persistent question is a view of evidence and discussion. Researchers can
raise it directly. An Extractor can identify it in an unsuccessful proof.
The Teacher can recover it from a thread. A conditional proof can expose it
as a missing premise. All these routes link back to the original material.
A read receipt, departing researcher or closed thread cannot settle mathematics.

```text
Open question · M41 · Can STEP8 be weakened enough for the reduction?
Raised by         Key Prover #2 · ST1
Relevant to       ST1, ST4 and ST7, with links explaining each connection
Would unlock      The remaining connectivity argument
Known obstruction A counterexample to the unrestricted formulation
Previously tried  Enumeration and structural induction
Related evidence  L12, L37, O44
Activity          One colleague investigating
Latest change     A weaker boundary condition was proposed
                  Discuss · Investigate · Invite · View dependencies
```

This is an illustration, not a finding about the live 4CT run. A contribution
can express a question, interest, obstruction, hypothesis, observation, finding,
invitation, practice or proposal. These are useful views of the same discussion.
The Board can expose open questions, related evidence and prior attempts on
demand. Idle colleagues can volunteer. A side interest need not interrupt
productive work. Nobody owns a question or has to complete a queue.

**Conditional research.** Suppose a child investigates STEP8. Its parent can
keep the dependent step waiting while another eligible line asks whether STEP8
would even suffice, which weaker result would do, or what else fails. The
original branch retains its checkpoint and child link. Conditional work does
not launch a second copy of the blocked step or bypass a manual park.

Record a conditional argument as “under H and STEP8, conclusion C follows,”
with separate references to the exact versions of both premises. An independent
check can establish that implication. C remains conditional until its actual
premises have been discharged and the necessary checks pass. Circular support
cannot discharge a premise. A refutation of STEP8 blocks this application.
It need not invalidate the implication or another derivation of C. A weaker
replacement needs a fresh check that it suffices. Preserve useful negative
results, flag affected descendants and notify actual dependants. Only the
final independent acceptance process can close the theorem.

### 12.7 Attention without a universal reviewer

The dispatcher routes evidence and leaves interpretation to researchers.
Existing event batching, source revisions, reply links and the Watcher queue
are starting points. A new note should not automatically commission every
specialist in succession.

| Signal | Possible response |
|---|---|
| New proof fragment, computation or abandoned attempt with reusable material | Extraction can recover an observation, missing premise or question. |
| Shared dependency, changed edge or alternative decomposition | The Cartographer can reconsider the structure. |
| A discovery resembles an obstruction or satisfies an expressed interest | The Connector can compare conditions against the original evidence. |
| Accumulated findings, corrected claims or conflicting accounts | The Teacher can update family understanding and preserve disagreement. |
| A route fails for a newly understood reason | An independent Strategist can supply another framing. |
| Recurring friction, duplication or a successful local innovation | A Methodologist can investigate the practice and its effects. |
| A refutation, explicit intervention or newly unblocked decision | Notify affected participants directly. Urgent invalidation bypasses routine batching. |

**Discovering unexpected connections.** Explicit IDs and graph traversal
recover known links. Researchers can call attention to surprises during normal
work. A persistent interest can include natural language, examples, scope,
counterexamples and references. A local semantic index over permitted Board
posts, questions, notebooks and findings can retrieve candidate passages using
different terminology. Search results identify sources for inspection. Similarity
cannot establish implication, equivalence or relevance. Check reversed directions,
negations and changed hypotheses against the originals. No regex-only match,
automatic verdict or additional model deciding who deserves attention.

The index is a rebuildable convenience. A Watcher can search beyond its returned
candidates and conduct occasional broad retrospective readings, including when
no interest matched. Permissions apply before retrieval and again before
delivery. A revision, deletion or withdrawal must invalidate stale index entries.
A novel observation can change what the Watcher chooses to follow next.

**Avoid self-generated activity.** Coalesce repeated notices about the same
source revision. A quotation or a Watcher's paraphrase alone creates no new
evidence. Retain the causal chain so a reply cannot summon its own ancestors
indefinitely. Distinct counterevidence and genuine changes in conditions reopen
the question. A dormant interest stores a possible future connection. It holds
no slot and creates no requirement to run. Watchers may pass, combine interests,
hand off, retire or resume ordinary mathematical research.

### 12.8 A pool of questions, used selectively

These questions guide initial specializations, help and voluntary reflection.
A turn needs only the question that matters to that researcher. There is no
checklist to complete.

**Researchers and independent Strategists**

- What have we stopped questioning because everyone here agrees?
- If the prevailing interpretation is mistaken, what observation would we expect to encounter?
- How might we prove the theorem? How can we maximize what we learn even if this fails?
- Which different representation, small experiment or contrary example could change our interpretation?
- Which assumption about difficulty deserves an early test? Knowing what we now know, what would we try if we had never chosen this approach?

**Orchestrator**

- What changed, who is waiting and which decision matters now? Where would an additional independent researcher make the greatest difference?
- What evidence shows a direction is unproductive? What establishes only that our present method is insufficient?
- Have later discoveries or the team's demonstrated capabilities changed earlier estimates of difficulty?
- Who is developing an alternative interpretation? Has independent checking become a substitute for independent inquiry?

A counterexample can defeat a statement. A missing hypothesis calls for
reformulation. A failed technique, a researcher's uncertainty, apparent scale
and an outstanding prerequisite each leave different possibilities open.
Preserve the reason for moving on and the evidence that could justify returning.

**Teacher**

- Which conclusions have become widely accepted through repetition rather than independent evidence?
- What has the family learned, with what confidence and under which assumptions?
- Which branch was raised and left unresolved? Whose interpretation or dissent is missing from the account?
- Which earlier pessimistic assessment, disputed source or neglected question deserves another look? Who has developed relevant expertise?

**Cartographer**

- Which apparently distinct problems share structure? Which dependencies are essential, alternatives, sufficient conditions or artifacts of our chosen decomposition?
- Which unresolved claims would unlock the most promising work? Which bottleneck disappears under another representation?
- Does the structure of an earlier solution elsewhere in the corpus suggest a new representation here? How certain is each relationship?

**Connector**

- Where else might this discovery matter? Does it meet the conditions of a parked question?
- Could a technique transfer even if the theorem cannot? Could two individually insufficient discoveries jointly remove an obstruction?

The Cartographer and Connector both search the corpus. One emphasizes
relationships and alternatives, the other concrete transfers to open problems.
Overlapping perspectives are welcome.

**Methodologists**

- Who originated the current hypotheses? Which alternatives disappeared without evidence? Is one person an indispensable intermediary?
- Which work was unintentionally duplicated? Which apparently duplicate attempt supplied genuine independence?
- Where did time go into waiting, avoidable handoffs or coordination? Where would an additional colleague have helped?
- Which discoveries went unused, which estimates of impossibility were overturned and which interventions actually changed the inquiry?
- What did this practice solve? What else changed at the same time? Could the researcher or problem explain the apparent gain? Where did the practice fail?
- Which conventions survive by popularity or dependency alone? What work would become possible if we removed one? Do we spend more effort documenting research than conducting it?
- Are our own observations and interventions worth their cost? What would change our minds, including evidence that we should become dormant?

### 12.9 Organic selection and multiple Methodologists

**What work can we safely stop doing, and what would we risk losing?**
N independent Methodologists can be available. No standing committee meets
by default. A concrete incident, a request or a pattern in ordinary records
can motivate a reading. Look for duplicate computation, attention drifting
from the hard step, unnecessary handoffs, repeated wake-ups and avoidable waits.
Preserve useful redundancy such as independent checks, competing hypotheses
and deliberate replication. A long investigation is not itself evidence of waste.

**Selection happens through use.** An individual invents a convention. Its
neighbours discover it. Some try it, adapt it or forget it. Others preserve
an incompatible alternative. A useful local practice may never spread. No
vote, fitness function, leaderboard, compulsory experiment, promotion threshold
or prescribed lifecycle decides what survives. Usage is evidence about adoption.
It says little by itself about mathematical value. A popular convention can
be harmful, and a seldom-used one can be indispensable.

For example, one group keeps an enumeration catalogue while another keeps
scripts and independent reproductions. Two colleagues reuse a table. A third
finds a wrong application caused by missing boundary assumptions. A Methodologist
can point to the missing condition and suggest reusing the existing evidence field.
Other groups can copy that revision, retain the old practice or develop a
different solution. Retire stale defaults without erasing evidence of past use.

**Stopping point.** A useful response links the incident, identifies the
avoidable cost, describes the smallest reversible simplification and names
what might break. Silence is appropriate when the evidence is weak. The role
has no authority to change the Harness, commission recurring reviews,
impose gates or rewrite its own mandate. A colleague can request a second
opinion on a concrete incident within the roster limits in §16. No specialty
can establish a standing programme to improve itself, its observers or the
Harness. Reports cannot trigger another review of themselves. Researchers retain ordinary
freedom to develop local practices. An engineering change stays with the human.

### 12.10 What reaches an agent

A first turn gives the objective and its reason, human Brief, current question,
relevant evidence, identity, nearby expertise and ways to discover capabilities.
The shared standing instruction for agents with a live inbox is deliberately short.

> Check your inbox regularly while working, before and after lengthy computations, and before responding.

The current path accompanies it every turn, including recovery. A single view
brings together authorized messages, colleague replies, tool results and
interventions. Reads, delivery, acknowledgement and answers remain distinct.
Earlier pages stay retrievable. A burst of 35 messages cannot bury an unread
correction. A model without live file access needs pending changes delivered at
its next turn. No busy polling. Independent reviewers see only permitted evidence.

Returning colleagues receive the current question and meaningful changes.
Keep identity, stable guidance, changing evidence and mailbox location separate
before rendering. Editing prose should never break resumption or silently drop
the inbox. Restore adequate orientation after context loss, a model change or
a fork. Use permitted notebook handoffs across restricted sessions and keep
independent readings clean. Tight and Loose retain required stage or manuscript
interfaces while avoiding repeated instructions on compatible sessions.

The Orchestrator can discover colleagues, tools, capacity, detailed procedures,
the Teacher's account, family work and Tight state on demand. A changed finding,
stale premise, blocked pipeline or returned result can arrive as an event.
No repeated availability label, full command list, Tight snapshot, slot meter,
quota percentage, synthetic countdown or internal funding summary belongs in
every turn. The detailed handbook remains available. The network describes
possibilities and what counts as evidence. Researchers choose their methods.

### 12.11 Human decisions and capacity

**Auto.** No research action waits for a human decision. An action outside
existing authority can leave a proposal for later consideration. Its requested
effect stays unapplied. Continue eligible research, seek an authorized alternative
or record the actual obstacle. No hidden director wait through a message,
descendant, Seminar, approval inbox or new convention. Auto cannot override a
prior human rejection, manufacture authority or release a stop.

**HITL.** A decision blocks only what depends on it. A director can optionally
join as a colleague, decline an invitation, leave or ask one discussion to wait.
A waiting agent relinquishes its slot. An independent line of inquiry remains
eligible, including for the same colleague where the session can safely resume.
A switch to Auto clears human participation waits, reconciles pending decisions
under current authority and preserves explicit denials. A family HITL rule
cannot be evaded by opening an Auto child. The UI distinguishes a waiting line
from an entirely idle family and identifies the actual blockers.

**Concurrency.** The current web setting is Family call limit in Execution Mode
& Architecture. The proposed label is Concurrent model calls. The root's
`decomposition.parallel.max_concurrent_agents` is the human ceiling, currently
four by default. It is separate from branch and Strategist counts. Make updates
live family-wide. Lowering the limit lets existing work finish and withholds new
calls until there is room. Increasing it allows eligible waiting work to start.
The Orchestrator can organize work within the ceiling. No internal currency,
per-agent budget or permanent reservation for any individual. The optional
communication capacity in §16 is separate from this research ceiling.

Distinguish a request to start immediately from an accepted continuation.
A new immediate start with no free slot returns a clear capacity error and an
option to leave it pending. No silent duplicate or lost request. Accepted
continuations queue fairly. A caller that needs a consultation can checkpoint
and yield before a specialist uses the only slot. A provider call still running
continues to count until it actually releases capacity. A queued dependency
cannot borrow a fictitious extra slot. Dormant agents consume none. Family
brakes, explicit stops and genuine safety interventions still take precedence.

### 12.12 Lessons from biology

Biology supplies design hypotheses. The family serves a human research
objective. Evolutionary survival is a poor proxy for that objective.

| Biological observation | Concrete QED experiment | Failure to guard against |
|---|---|---|
| Organisms change environments that later generations inherit. [Niche construction](https://pubmed.ncbi.nlm.nih.gov/23653966/) | Let a group leave a reproducible catalogue, shared tool or discussion convention. A child can inherit a specific version and modify it. | Inheriting invisible assumptions along with useful tools. |
| Cells can respond to a changed signal and adapt to a persistent background. [Chemotactic adaptation in E. coli](https://pmc.ncbi.nlm.nih.gov/articles/PMC3382544/) | Let a Watcher remember which evidence it has considered. A changed premise can wake it again. | Suppressing a still-unresolved danger. Preserve blocking invalidations until resolved. |
| Crowding reduced trail signalling in an ant study. [Negative feedback in ants](https://pmc.ncbi.nlm.nih.gov/articles/PMC3627113/) | A researcher considering an invitation can discover who is already investigating the same question and what approaches they are taking. | Popularity can conceal common assumptions. Preserve independent reproduction and dissent. |
| Some immune memory remains in tissues while other memory circulates. [Resident and circulating memory cells](https://pmc.ncbi.nlm.nih.gov/articles/PMC6459775/) | Keep detailed local notebooks and exact experimental conditions near the work. Share concise, attributed findings and unresolved questions through the Teacher and Board. | Summaries can lose conditions. Every shared finding needs a route back to permitted evidence. |

Three further analogies are useful as design prompts. **Differentiation** suggests
that repeated contributions can change how a colleague is discovered without
a formal promotion. **Metabolism** invites scrutiny of the calls spent sustaining
coordination, including the Methodologists' own calls. **Dormancy** allows a
group to stop consuming resources while preserving how and why it might return.
A quiet researcher retains an identity. An unused tool need not keep a Watcher
alive. None of these analogies supplies a reason to cull minority approaches,
reward reproduction or turn the family into an optimization contest.

### 12.13 How to inspect and challenge the design

The proposed Research Map would show current groups, interests, expertise,
practices, tools, unresolved questions and architectural revisions. From any
change the human can inspect the originating discussion, applicable scopes,
evidence, dissent, prior version and recovery path. Distinguish intended changes
from applied effects. Keep this history separate from the mathematical graph,
with links between them.

Before adopting the design, walk through these cases.

- Three independent opening perspectives share two slots. The last reader gets
  the original packet. Continue after a crash neither leaks a proposal nor
  repeats a completed reading.
- One slot serves a prover and an on-demand review. A simultaneous request for
  immediate work receives a capacity response. The consultation can finish.
- Two communities revise the same catalogue. Both alternatives survive.
  Rolling back one never silently changes the other's results or recertifies an
  invalidated claim.
- A new result uses entirely different terminology from an old obstruction.
  A Connector can recover the old question even without a direct reference.
  A paraphrase of the same result causes no self-sustaining loop.
- An agent registers a tool that requests additional permissions. Auto proceeds
  with other work and grants nothing. A HITL decision affects only its dependants.
- A child disproves a premise. The family distinguishes a conditional implication
  from its failed application, informs affected colleagues and preserves
  independent evidence and other viable routes.
- A retired group leaves behind useful tools and unresolved questions. A new
  colleague can recover them without reviving old calls or inheriting a private
  session.

**Implementation order for later consideration.** First establish protected
state, scoped requests and safe recovery. Next expose views over existing
discussions and records. Then allow local, reversible changes and selective
inheritance. Add broader adaptation only once the human can inspect, challenge
and reverse its effects. These are engineering dependencies. Researchers do
not follow this sequence when adopting a practice.

### 12.14 Continuity when a researcher loses a session

The network should survive the loss of any provider conversation. A provider
can expire a session, a human can switch models, and a crash can leave a draft
ahead of the last checkpoint. The kernel preserves the colleague's address,
authorized records and unfinished work. A replacement model receives a fresh
orientation to that evidence. It cannot recover unrecorded reasoning.

For example, Researcher #17 loses a session halfway through enumerating boundary
cases. An eligible return under that identity would recover the following.

| Question on return | Source |
|---|---|
| What was I trying to establish, and for whom? | Original question, current Brief, group and thread links |
| Where did I leave off? | Latest checkpoint, notebook, draft and experiment artifacts at their recorded revisions |
| What can I rely on? | Current verification status, changed dependencies and the scope of computational evidence |
| What changed during my absence? | Unread correspondence, interventions, relevant corrections and new findings |
| What can I still do? | Current permissions, parent state, available tools and active mode |

If the checkpoint says 40 cases and the output contains 43, both observations
survive. The returning colleague can inspect the discrepancy before deciding
where to resume. A completed operation with a receipt is never repeated just
because the conversation was lost. A missing result stays uncertain. The
handoff cannot confer an absent colleague's permissions on a different person,
reopen a stopped project or transfer the original author's notebook to a blind
reviewer. Activity should disclose whether the provider resumed the conversation
or the researcher reconstructed the work from records.

### 12.15 Development without a compulsory life cycle

The value of an arrangement changes with the problem. A young network may
need independent perspectives. A family with months of records may benefit
more from recovering a forgotten idea, reconciling two classifications or
concentrating on a shared obstruction. A late counterexample can reopen the
whole problem while other groups continue mature investigations. The same
family can have all these needs at once. No age threshold, automatic phase
transition or prescribed trajectory follows.

Explore three questions during ordinary methodological work.

- What can a new colleague do today that was impossible when this work began?
- Which activities sustain our ability to conduct research, and which primarily
  sustain the network itself?
- Which formerly useful arrangement has outlived the difficulty that prompted it?

An enumeration script may become a local tool, a shared catalogue, then an
optional historical resource after a general proof supersedes enumeration.
Retain the conditions of use, evidence, authorship and reasons for disuse.
Dormancy applies equally to people, groups, projects, investigations, tools,
practices, interests and Methodologists. A relevant discovery can invite
reconsideration under the current permissions. It cannot override an explicit
stop, withdrawal or denial.

### 12.16 Discovering the research network

An on-demand `network` lookup and a corresponding human **Research Map**
view would answer “What has this research community become?” Both draw on the
same permitted records. One is a concise entry point into the other. There is
no extra model call to maintain a second official narrative.

| View | What a participant can discover |
|---|---|
| Research | Current questions, active and dormant investigations, links to projects and open dependencies |
| Communities | Groups, overlapping membership, current work, invitations and disagreements |
| Expertise | Persistent identities, initial specializations, developed skills and example contributions |
| Capabilities | Available tools, catalogues, local practices, alternatives, assumptions and versions |
| Observation | Watchers, Methodologists, their expressed interests, scope and recent contributions |
| Change | What emerged, diverged, spread, became dormant or was reversed, with reasons and open methodological questions |

For example, a researcher can follow an enumeration tool to the group that
created it, see how a second group adapted it, inspect the example that exposed
a limitation and invite someone who has used both versions. The display keeps
reported expertise distinct from demonstrated contributions and adoption distinct
from mathematical validity. It preserves competing descriptions with their
sources. The human can inspect the family without making the entire family
visible to every agent. Independent readers retain their limited packets.

### 12.17 A small interface for a changing network

The kernel offers operations to discover, communicate, create, invoke, record,
subscribe, verify, suspend, resume and inspect. These describe the capabilities
behind the existing handbook. They need no additional set of synonymous commands.
An editable specialization can contain intellectual questions, examples,
suggested methods and optional guidance. Its text has no privileged status.
The supervisor applies current human instructions and protected constraints
even to a locally authored prompt.

A group can combine a new question, an existing notebook, an interest in
revised examples and a previously published tool to create a Counterexample
Curator. Another group can fork the practice, classify examples by a different
invariant and later combine both approaches if their assumptions agree.
These changes require no new Python role. A request for an operation outside
the interface remains an engineering proposal. The network can continue
using the capabilities it already has.

## 13. Communities, listeners and the Research Map

**Proposed design.** People, questions, evidence, activities and their
relationships form a research network. No new governing container is needed.
A family is the administrative boundary. A project carries an objective,
lifecycle and acceptance conditions. A community is a group of collaborators
with a purpose and shared resources. A thread can be enough to found one.
A listener is a saved request for a notification. Creating any of these records
alone costs no model call.

### 13.1 Autonomy and interoperability

An individual can found a community. Communities can overlap, form subgroups,
share tools and have different local arrangements. One can use a queue of
examples, another a coordinator, another independent readings followed by
discussion. A group can outlive a project. When its last authorized project
stops, its records survive but the group cannot run on its own. Membership
cycles are harmless. A cycle of blocking requests requires an escape such as
returning a pending result and releasing capacity.

A researcher belonging to two groups can share an authorized tool without
carrying private packets from one group to another. The kernel checks the
operation, resource revision, purpose and authority, including when delivering
notifications. Delegation can narrow access. Revocation prevents future use.
Search, graph previews and tool outputs must respect the same boundaries.

Publish discoverable combinations of permitted tools, collections, questions,
practices and willing colleagues. Describe inputs, outputs, assumptions,
limitations, access and version. A colleague can invoke, fork or combine
components without registering a new Python role. Forking a definition starts
no work. Before recombination, compare assumptions and representations.
The Teacher preserves the origin of shared capabilities and what they enable.

Local Bank views can disagree about the same evidence. Keep stable claim
identities, exact statement and artifact revisions, attributable assessments,
dependencies and withdrawal history. A digest identifies bytes. Mathematical
equivalence needs investigation. Withdrawing computational evidence need not
invalidate an independent proof. A changed draft never silently inherits a
verdict. Repetition of the same source does not create independent support.
No blockchain, currency, reputation score or vote is required.

Questions for crossing community boundaries:

- Teacher — Are we describing the same phenomenon in mutually unintelligible terms?
- Connector — Which group's technique could change what another can do?
- Cartographer — Under what hypotheses do local concepts translate, and where does the translation fail?
- Methodologist — Which boundaries preserve independence and which cause needless duplication?
- Orchestrator — What links each inquiry to the original objective? What would survive if its favoured premise failed?

### 13.2 Freedom to explore, continuity at the obstacle

The [founding QED paper, sections 3–4 and the ablations](https://arxiv.org/pdf/2604.24021)
describes a model repeatedly changing strategies at the hardest step.
A persistent conversation can remember every attempt and still avoid that step.
Recover the exact target and revision, current approach, last established result,
first unsupported implication, evidence for changing course and conditions for
returning from the existing question, checkpoint and graph. Show these on a
handoff, return, proposed pivot or changed premise. Leave unknowns open. No
new form or compulsory report per turn.

Suppose a new route claims to avoid STEP8. The Cartographer can flag an apparently
equivalent pairing claim. The author can contest that interpretation. A bad
inference may need a local repair, a missing condition may require revising part
of the decomposition and a counterexample can defeat an entire mechanism. No
compulsory retry count or permission to pivot. A parallel approach can develop
without losing the strongest partial argument.

Keep seven failure modes visible. Isolate proof from review, ground citations
in checked sources, expose the genuinely difficult step, preserve plans through
local failures, separate structural and detailed checks, compare against the
original quantifiers and permit independent perspectives from other models.
A useful weaker result stays a distinct claim.

The [Anthropic governance study](https://www.anthropic.com/research/multi-agent-governance)
adds five group risks. Enforce shared resource limits at execution. Let practices
fall out of use without a review committee. Give duplicate side effects one
execution receipt while preserving independent reasoning. Separate observations
from public interpretations to limit cascades. Keep unanswered requests visible
without assuming volunteers followed through. Independent readers can inspect
the source evidence before seeing the discussion. Corrections travel along
the same source links.

### 13.3 Personal listeners and alarms

The [delivery choices in §18](#delivery-choices) extend this design to
explicitly requested conceptual follow-ups and recruitment. The
[audit in §19](#19-audit-of-the-transition-to-hybrid) records present gaps.

Any researcher can register a passive listener for themselves within their
authorized scope. The dispatcher owns it. No model watches a clock, polls a
file in a loop or sleeps inside a paid turn. The researcher can keep working,
finish or take another question immediately.

| Trigger | Delivery |
|---|---|
| A premise changes status or revision | A notice with old and new evidence and the original reason for caring |
| A colleague replies or a computation finishes | Link to the result, merged with ordinary delivery |
| A future date arrives | One reminder with reason, time zone and linked question |
| A finding resembles an open interest | Candidate passages for inspection. Semantic similarity alone never commissions research. |

One-shot by default. An explicit continuing interest follows distinct changes.
List, revise or cancel by identity. Capture the source cursor at registration,
check for an already satisfied condition and deduplicate by listener revision
and event ID. Coalesce bursts and prevent self-triggered chains. Never schedule
periodic model calls merely to ask if anything has changed.

An active researcher sees the notice in the current inbox. For an idle
researcher, delivery defaults to mail. An explicit request can make a future
turn eligible once on a concrete event or deadline. The ordinary scheduler,
family brakes, permissions and privacy rules still apply. No alarm reserves
a slot, interrupts productive work or restarts a stopped project. Reconcile
overdue notices once before dispatch on Continue. Cancel obsolete notifications,
including on closure or lost authorization. Forks inherit no active alarms.
An outstanding reminder alone cannot prevent closure.

### 13.4 Research Map

**Shipped UI (20 December 2026).** In Hybrid mode, Overview renders the **Editorial
Brief Research Map** (`ui/web/src/lib/components/ResearchMap.tsx`), replacing the
legacy Tight Routes tab: it surfaces Active Proof Tracks (`T1`…) with phase badges
(`probe`/`deepen`/`frozen`), bridge verdicts, checkpoint cycle budgets, open questions,
Knowledge Bank entries, and the Retired Tracks Graveyard. The **Board** uses a
Slack-style channel workspace (`#general`, `#turn-logs` for completed turn digests,
and directed threads) with skeleton loading screens; **Flow** shows live execution.

**Broader multi-lens map design (future exploration).** Beyond the shipped Editorial
Brief Research Map, the long-term multi-lens constellation design below records how
richer graph views can extend the same underlying entities (`code/store/map.py`):

| Lens | Question | Visible relationships |
|---|---|---|
| Proof | What does the target still depend on? | Claims, conditional results, disputed links and evidence revisions |
| Exploration | Which route could reopen? | Alternatives, failed examples, open questions and return conditions |
| People | Who can help? | Researchers, overlapping groups, contributions and expertise |
| Attention | Who would hear of a change? | Listeners, pending alarms, Watchers and affected work |
| Methods | What enabled this result? | Tools, datasets, forks, versions and practices in use |

Borrow [Obsidian's local and global graph distinction](https://obsidian.md/help/plugins/graph).
Zoom from collapsed communities into a selected one- or two-hop neighbourhood.
Search, pin landmarks, filter relation types and save a view. Keep the camera
stable when evidence arrives. Provide a time scrubber and a change comparison.
Use directed arrows, relation patterns and confidence weights in both QED
themes. Show verification state separately with symbols. Proximity and citation
count confer no authority. Animate consequential changes briefly, respect reduced
motion and provide a keyboard-accessible outline. Enforce visibility even on
historical playback and aggregate counts.

Select STEP8, inspect its first unsupported implication, trace affected routes
and reveal alternatives that bypass it. Switch to People for the investigators
and Attention to set an alarm. Scrub back before a counterexample arrived.
The inspector identifies the original source, interpretations, notified
recipients and which conditional arguments remain usable.

## 14. Keeping research adaptable without recursive self-improvement

**Design only.** The reason to change a working environment is a concrete
research need. A prover can build a classification tool, invite colleagues
and leave a catalogue that helps other groups. Nobody inherits a standing
objective to optimize that catalogue, its community or the observers of its
community. The same principle applies to the Harness itself.

### 14.1 Separate recording, observation, subscription and activation

A group opening is worth recording even when it warrants no model call.
The Methodologist can inspect its purpose and overlap with other work later.
If several groups have been repeating boundary computations, a Methodologist
can explicitly subscribe to the next relevant group opening. That event now
has a specific reason to bring the colleague back.

| Operation | Effect |
|---|---|
| Record | Preserve source, actor, affected objects, revision and causal parents in the journal. |
| Observe | Make authorized records discoverable through existing views. |
| Subscribe | Remember a question, scope and trigger for the interested colleague. |
| Activate | Deliver a relevant event or schedule an explicitly requested turn under the ordinary family rules. |

A mathematical finding, refutation, changed prerequisite or answered question
can call for a new reading. A group opening, tool publication, membership
change, practice revision or listener registration does not by itself commission
a review. Explicit invitations and requested notifications still work. A single
post can contain both a tool announcement and a counterexample. Route the
new evidence even if the organizational part is routine.

Keep a causal link from each resulting effect to the request and evidence
that produced it. If a Methodologist flags duplication, a group creates a
catalogue in response and its publication matches that Methodologist's
listener, record the match without commissioning another review of the same
incident. Follow the original source through intermediaries and paraphrases.
A separate experiment exposing omitted cases is new evidence and can reopen
the issue. No arbitrary chain-depth limit. Where novelty is ambiguous, preserve
the material for inspection without silently spawning a series of reviews.
The dispatcher can recognize repeated source revisions. It cannot reliably
infer mathematical novelty from prose.

### 14.2 Put friction where a decision is made

The environment already knows things an agent should not have to memorize.
Surface the relevant fact at the attempted operation. Most observations can
be acted on or ignored. A warning identifies a concrete consequence. Refusals
protect an actual boundary.

| Attempt | Response at the point of action |
|---|---|
| Repeat an enumeration | Show matching inputs, code revision, execution and outputs. Reuse or independent replication remains possible. |
| Open a similar investigation or listener | Surface related questions, current participants or the existing subscription. A similar topic alone cannot forbid a new approach. |
| Request the same check | Show the prior report and whether its evidence has changed. Preserve the option of a genuinely independent reading. |
| Return to a parked or refuted line | Link the original obstruction, exact counterexample conditions and any recorded reason to return. |
| Edit verified material or cite a superseded result | Preserve the prior revision, identify the affected uses and explain which checks need renewal. |
| Start immediately with no free slot | Report capacity and offer a pending request. No implicit duplicate launch. |
| Rely on a circular argument | Display the cycle and keep its premises open until independently discharged. |
| Cross a protected boundary | Refuse the unauthorized effect, identify the boundary and leave unrelated work eligible. |

Distinguish identical retries from intentional new experiments. A retry reuses
the operation receipt. An explicitly independent replication gets a new record.
No exclusive ownership of a mathematical question follows from either.

## 15. Network answering and conditional completion

**Design only.** The network can answer questions about recorded relationships.
Researchers establish the relationships and judge their significance. The
kernel evaluates permitted records at a specified revision. Messenger provides
an optional natural-language entry point to those same operations.

### 15.1 What can be answered directly?

| Question | Source and responsibility |
|---|---|
| How did we get here? | Follow historical links from experiment to invitation, motivating observation, decision, question and original objective. |
| What depends on this? | Follow typed mathematical edges and distinguish essential premises, alternatives, sufficient conditions and inspirations. |
| What would remain under these assumptions? | Compute conditional consequences and unresolved premises from recorded arguments. |
| Is this worthwhile? Are two obstacles really equivalent? | Forward the question to a colleague qualified to interpret the evidence. |

Historical links such as “motivated”, “proposed by”, “revises” and “discovered
during” cannot support a deduction. A counterexample that inspired a technique
can later be corrected without invalidating a proof using that technique.
Preserve evidence links for each step of a returned path. Include the selected
scope, graph revision and any incompleteness in the answer. No path found in
the visible records means the relationship is unknown.

### 15.2 Arguments are entities

**Boundary of formalization.** The graph uses a small formal language for
dependencies. Statements, definitions, hypotheses and proofs remain ordinary
mathematical prose or LaTeX. The executable part relates exact scoped records.
It can follow a recorded implication. It cannot infer from wording that a
particular object satisfies a definition, substitute variables, discharge an
unstated hypothesis or certify a proof.

For example, a lemma about every connected graph applies to a particular G
only after the applicability of that lemma to G has been established under the
right conditions. A shared word such as “graph” cannot connect those records.
Where applicability is unclear, show the missing bridge or a proposed
application with its assumptions. Never silently treat an omitted premise
as true. The original argument remains readable even if no part has been mapped.

Two arrows into C cannot tell us whether both sources are needed. Give each
argument an identity, exact premise and conclusion revisions, applicable
hypotheses, evidence artifact, verification receipt and status. This represents
a directed hypergraph using ordinary nodes for arguments. All premises of one
argument are jointly required. Different arguments reaching the same conclusion
are alternatives.

```text
A ──┐
    ├── R1 ──► C
B ──┘          ▲
D ───── R2 ────┘
```

Under compatible hypotheses, A alone cannot discharge R1. D can supply a
separate path via R2. Losing B can disable one derivation while C remains
supported by another. Withdrawing a proof of B removes that justification.
It does not prove B false. Refuting B is a separate event.

**Conservative evaluation**

1. Pin the authorized graph revision and target, including quantifiers and
   assumptions. Start with independently established facts whose supporting
   records remain applicable. Track their justifications so removing a premise
   also removes any derived support that depended exclusively on it.
2. Apply temporary assumptions and exclusions in a private overlay. Flag
   known incompatible hypotheses or a conflict with a recorded refutation.
   Do not silently combine inconsistent scenarios.
3. Follow a checked implication only when all its premises hold in that scope.
   Retain each derivation and distinguish hypothetical support from established
   evidence. Repeat until no additional conclusion follows. A cycle without
   external support establishes nothing.
4. Trace the target backwards through remaining alternatives. Show unmet
   premises, unsupported leaps, missing verification and the assumptions each
   outcome uses. A result reachable in this scenario still needs the ordinary
   acceptance process outside the simulation.

An **exploratory** overlay can separately show proposed arguments and uncertain
Cartographer links. Neither visual proximity nor an advisory relationship
counts as a checked implication. No simulation writes to the Bank, changes
verification, wakes a listener, closes work or redirects a branch.

**Sufficient combinations.** If T needs either A and B or C and D, B needs
E and F, and D needs E, the two recorded sufficient sets are {A, E, F} and
{C, E}. E occurs in both. That makes E a shared prerequisite of the recorded
routes. Whether a new argument could avoid it is a research question. Return
combinations incrementally since their number can grow exponentially. A partial
enumeration cannot establish that every route shares a premise.

### 15.3 A common query interface

Illustrative operations for the Board, agents and Research Map. These names
describe one query interface and need no separate standing prompt instructions.

| Query | Result |
|---|---|
| `what-if STEP8 L42` | Reachable conclusions and residual gaps under explicit assumptions |
| `what-if --all-active-succeed` | Apply the stated mathematical objectives of active investigations and identify what would remain |
| `without` | Recompute surviving support after excluding a claim, artifact or argument |
| `requires` / `affects` | Trace prerequisites or consequences, by relation and direction |
| `alternatives` / `compare` | Show distinct derivations and compare their unresolved requirements |
| `gaps` | Find missing support, pending independent checks and unattended questions |
| `why` / `changed` | Reconstruct origin or compare two revisions |

For “all active succeed”, show the objectives used in the simulation.
Investigating whether a claim is true does not promise a proof of it.
Separate open-ended experiments, searches and alternative outcomes. List
unmapped work explicitly. A human can narrow the scope to named subprojects
or select a particular outcome. Report any remaining gap with no known
investigator. A complete recorded route can still contain an unknown error.

### 15.4 Messenger and @network

Messenger is a small, fast, configurable model behind `@network`. Its question
is “What is the sender trying to learn or communicate, and how can it reach
the right record or colleague with the least unnecessary work?” Explicit
addresses and structured operations bypass it. It has scoped discovery, query,
forwarding and requested personal listener operations. There is no general
workspace execution, verification, unsolicited delegation or research control.
Model calls use the communication policy in §16. A forwarding receipt ends the
Messenger turn. Waiting for the specialist holds no Messenger slot.

For a direct query, resolve references against the requester's authorized
context, run the structured operation and show the interpreted query, scope,
assumptions, revision and source links. Make the query editable and repeatable
without another interpretation call. Ask a short clarification only when
different readings materially affect the result or action. Never conflate
“assume the premise”, “remove that proof” and “assume the premise is false”.

For a question requiring judgment, forward the original wording once with its
sender, thread and permitted attachments intact. The recipient answers directly
in the originating thread. No unsolicited research packet, paraphrase, parallel
consultation or Messenger summary. A routing receipt identifies the destination.
A queued message is visibly pending. Preserve original authorization and prevent
forwarding loops, duplicate sends on retry and disclosure across private scopes.

| Example addressed to `@network` | Expected behaviour |
|---|---|
| A · Which strategies depend on STEP8? | Query `affects`. Separate requirements from alternatives and inspiration. Link to the map. |
| B · Are we wasting our time with STEP8? | Forward only to the Orchestrator. No analysis or retrieval by Messenger. |
| C · Has anyone worked on configurations with disconnected interiors? | Forward only to the Cartographer to identify relevant work across representations. An explicit directory lookup remains available directly. |
| D · Tell me when someone finds a counterexample involving fewer than 30 vertices. | Register a personal listener for the requester. Confirm the predicate, scope and cancellation handle. Explain any coverage limitations when records lack vertex counts. |
| E · If every subproject succeeds tonight, what would still need proving, and who is best positioned to help? | Show the subproject outcomes being assumed, compute remaining gaps and link relevant expertise, current inquiries and past contributions. Identify gaps with no known match. Leave judgments of suitability and staffing decisions to researchers. |

A scope such as “tonight” applies to the selected scenario. It does not schedule
a wake or predict completion. A follow-up like “What about the second one?”
uses a conversation scoped to requester, thread, project and evidence boundary.
Resolve the earlier item's stable identity and flag intervening revisions.
A provider session is never shared across unrelated callers. A restricted
reader cannot recover excluded interpretations through Messenger.

**Keep both entrances.** Direct commands suit precise, repeated or scripted
requests. Natural language helps when the user has a question without knowing
the operator, destination or combination of lookups. A short orientation can
mention Messenger alongside direct help. Preserve the handbook and the direct
route even if Messenger is unavailable. Introducing the service is useful only
where it removes a real discovery or translation burden.

**Teach by showing the operation.** When a natural-language request resolves to
a supported direct operation, Messenger can show the equivalent command beside
the result. Derive it from the validated operation QED actually ran, using the
requester's permitted identifiers. Keep it small, optional and available to
both humans and researchers. No extra teaching turn is needed.

> **Messenger · Research Map**
>
> Assuming L42, two recorded arguments become applicable. One premise remains open.
>
> Equivalent command · `what-if L42`
>
> View on map · Copy command · Edit assumptions

This is an illustrative result. Keep the original scope and graph revision
with the answer. Replaying that snapshot and running against today's graph
are different choices. A direct query bypasses Messenger even when learned
through it. A compound answer can expand to show its actual sequence of
lookups. Never invent a single-command equivalent. Forward-only cases B and C
still end at the routing receipt. For a listener, show the saved condition,
identifier and how to inspect or cancel it. Copying an example cannot silently
register a second listener. A command hint cannot bypass normal permissions,
stop checks or approvals.

### 15.5 Conversational map and Gaps lens

A map question shares the same query engine as the Board. “Show what changed
overnight” selects a time range. “What if STEP8 is refuted?” opens a labelled
scenario with its assumptions and a prominent Clear control. Switching lenses
keeps the focal node and scenario visible. Clearing restores the underlying
view. A written answer can open the corresponding paths in the map.

A sixth **Gaps** lens reveals unresolved premises without an active inquiry,
reductions without a recorded implication, findings with no known use, work
whose motivation was withdrawn, newly satisfied return conditions, incompatible
assumptions and apparently independent strategies sharing one obstacle. Use
distinct markers for missing evidence, a documented gap and a disputed link.
A missing record can mean incomplete mapping. Only human or agent investigation
can identify an unrecorded mathematical error.

**Cases to check before adoption**

- Withdraw one of two supports for C, then both. Test a cycle with and without
  a grounded premise. Confirm exploratory links never change verified status.
- Run “all active succeed” with an open-ended search and a conditional claim.
  Show both limits and preserve the real graph after clearing the scenario.
- Send B and C, retry delivery and check one unaltered message per destination,
  no graph lookups and a direct specialist reply. A stopped project stays stopped.
- Repeat D without creating a second alarm. Follow E from the Board into the
  map and replay the explicit query at the same revision without Messenger.
- Publish a catalogue in response to a Methodologist's observation. No automatic
  self-review occurs. A new experiment finding an error remains deliverable.

## 16. Pre-implementation review

**Reading order.** Sections 1–11 preserve the earlier implementation and its
motivation. The following decisions resolve differences with the target design.
Examples and checks illustrate the contracts. They are not additional gates.

| Topic | Decision for the rewrite |
|---|---|
| Opening (§6, §12.5) | Run Literature Survey before independent first readings on a fresh Hybrid root. A child defaults to no automatic panel. After the panel, ordinary researchers and the Orchestrator start together. Continue does not repeat openings. |
| Duplicate work (§2, §14.2) | Reuse the receipt for a retry. Warn about similar work. Permit intentional independent research on the same question. |
| Capacity (§6, §8, §12.11) | A new immediate start can fail with an option to queue. Work already accepted and eligible continuations queue fairly. A waiting caller releases capacity only after its provider call yields. |
| Consultations (§4, §12.11) | Privacy governs who sees an answer. Blocking governs when a caller can continue. A caller awaiting a private answer can yield its slot. A nonblocking live request can return later to the same authorized conversation. |
| Human decisions (§5, §7, §12.11) | No research wait for a director in Auto. In HITL only dependent work waits. Moving to Auto releases eligible waits without undoing explicit denials or a governing family hold. |
| Watchers (§8, §12.7, §14.1) | A routing destination identifies eligible readers. Indexing, notifying and launching a provider call are separate effects. A private draft does not commission an automatic review. |
| Time (§7, §13.3) | No recurring deliberation because time passed. An explicitly requested one-shot alarm can make its recipient eligible. A stopped family stays stopped. |
| Identity (§4, §12.14, §13.1) | A colleague, a conversation address, a provider session and an authorization scope are distinct. Carry identity and permitted evidence through a handoff. Never infer access from membership. |
| Evidence (§3, §12.6, §15.2) | A verified implication may have open premises. Only the implication is established. A hypothetical consequence cannot enter the Bank as a verified conclusion. |
| Methodology (§12.9, §14) | Colleagues can adapt local practices. Methodologists identify avoidable work and its tradeoffs. No administrative event automatically commissions its own review. |

### Avoid parallel implementations

- One Board discussion can supply an open question, group workspace and
  historical trail. Give each a view of the existing records. Closing one
  discussion does not decide the mathematical question.
- One delivery and scheduling path serves direct replies, listener notices
  and forwarded questions. Distinguish a delivery receipt from a mathematical
  answer. A forward cannot satisfy a caller waiting for the specialist.
- One revision-aware query engine serves the map, commands and Messenger.
  A natural-language rendering has no independent proof authority.
- Use §12.8 for intellectual questions, §12.9 for the Methodologist's scope,
  §13.3 for listener behaviour and §14.1 for activation. An example appearing
  in two sections should never become two prompts, subscriptions or calls.

### Settled design decisions

These decisions govern the rewrite. Command spellings below are illustrative.

**Opening.** A fresh Hybrid root defaults to an independent panel. A Hybrid
child defaults to its originating question and evidence alone. The initiator
can select no panel, inherit the opening configuration, request N independent
readers or assemble a custom mix of existing colleagues and new specialties.
Inheriting settings never copies conversations. An existing colleague invited
for experience is not presumed independent. Tight retains its stage opening,
Loose its optional brainstorm. Continue preserves completed contributions.

**Exposure.** An original reading includes the exact problem, definitions
and binding human constraints. An evidence-informed reading adds admissible
established results and counterexamples. A historically informed reading also
includes earlier attempts, suggestions and interpretations. These are presets
over a per-reader selection. The panel can mix them. Record what each saw.
Honor explicit human attachment and reading instructions, disclose unavoidable
exposure to proposed solutions and never omit a mathematical constraint to
simulate blindness. Independence from peers and ignorance of history differ.

**Prior work.** Messenger can route an import request to the Evidence Extractor.
Use the existing Bank for attempts, gaps, techniques, hypotheses, reported
counterexamples and reusable results, each linked to the original passage.
The Teacher synthesizes and the Cartographer connects them through ordinary
work. Preserve failed or unreadable imports as visible gaps. No new store
and no automatic promotion of human or model claims to verified facts.

**Identity and independence.** Researcher is a persistent identity. Referee
is a protected activity. Messenger is a service. A change of topic or public
community within compatible access can preserve the conversation. A narrower
audience or revoked evidence access requires a fresh provider context and an
authorized handoff whenever prior exposure exceeds what is now permitted.
Changing model or moving to an unrelated family starts fresh. An independent
reading always gets its own isolated context. The original conversation can
resume separately when still permitted. A clean session cannot erase the
authorship of the proof. Prefer an uninvolved referee for acceptance.

**Communication capacity.** Enabled by default with an opt-out. The initial
proposal adds one family-wide Messenger call and one specialist reply beyond
the research limit. With four research calls this permits up to six concurrent
calls. Direct human questions qualify for the same specialist capacity as
forwarded questions. Scope the exception to answering the request. No recursive
exemption for investigations, research recruits, further delegation, proof
searches, panels or children. A busy recipient retains a single writer.
Provider limits, approvals, quotas and Safe Stop apply to every call. Show
both counts separately to the human. With dedicated capacity disabled, or a
dependency that would otherwise deadlock, return a pending receipt and let a
blocking caller checkpoint and yield. Messenger releases its slot on forwarding.
The wait follows the actual specialist reply. Deterministic queries need no model.

**Conditional completion.** Exploratory answers can traverse proposed
implications. Show the Cartographer's confidence, grounds, assumptions and
verification status on the relevant steps and carry uncertainty through the
answer. Strongly encourage the Cartographer to seek independent verification
when a proposed implication would unblock a route, support several lines or
change a consequential decision. Invite research on a missing argument first
if necessary. Reuse a receipt for the exact implication and scope. Confidence
alone never admits an implication to conservative evaluation. No routine check
of every edge.

**Acceptance.** Apply one final acceptance standard per objective across
Tight, Hybrid and Loose. Preserve different discovery methods and intermediate
reviews. Retain historical verdicts with their scope and complete any missing
checks before using them for a stronger acceptance decision.

### Family identities and capped roles

One identity can work across the family. Invite the STEP8 researcher into
4CT under the parent's authority even after STEP8 closes. The invitation
starts no work in STEP8. Carry permitted citations and notebook pages into
the new conversation. Recheck access on every handoff. Keep one active
writer per identity across projects, including communication calls.
Inviting an experienced colleague and requesting a clean reading are
different choices.

Researchers can add or retire interests, working questions and specialties.
Preserve the original specialization, model configuration and history. A
change of description grants no new authority. Locally authored prompts,
practices and tools are versioned research artifacts. Shipped prompts, QED
source, access rights, resource ceilings and acceptance rules remain under
human control.

**Cap designated roles at their defaults in their governing scope.** The
following are the initial defaults for the rewrite.

| Scope | Designated places |
|---|---|
| Family | One Family Orchestrator, one Messenger service, one Teacher and one Connector |
| Project | One Cartographer and one Evidence Extractor. Each Hybrid child has one local Orchestrator. The Hybrid root uses the Family Orchestrator. |
| Configured panels | The configured number of standing Strategists and Methodologists. Independent consultations do not expand a standing panel. |

These limits govern appointments. A service can handle separate conversations
under its existing capacity rules. A stopped, idle or busy incumbent still
occupies its place. Resolve concurrent requests and retries against the same
roster. A replacement takes over the existing place. A full role returns the
incumbent's address and options to ask, invite or explicitly request local
help. Never silently replace the incumbent or convert a summon into a message.

**Local exception.** A community can invite or summon its own coordinator,
extractor or other specialist for a named local purpose. Show the community
and scope in the directory. Participants can voluntarily follow its guidance.
A local coordinator cannot displace other work. A local extractor contributes
attributed evidence through the same Bank. Neither receives the designated
role's routing, default subscriptions, administrative powers or extra capacity.
Only the designated Messenger serves `@network`. Custom names, nested groups
and changes of specialty cannot bypass these limits. Ordinary researchers
have no fixed headcount. Every call still needs admission.

### Summoning a new researcher

Any researcher can request a fresh colleague for any research purpose,
choosing a preset or describing a custom specialty. Both follow the scope
and roster limits above. This includes asking for
work outside the specialty's usual remit. A declared specialty is a starting
perspective. It cannot grant privileged operations. Ordinary researchers may
request an independent referee through the protected review interface. A
restricted reading cannot summon help that leaks its packet or breaks isolation.

| Intent | Operation |
|---|---|
| Contact someone who exists, including an idle colleague | `ask @address` |
| Recruit an existing participant into shared work | `invite @address` |
| Create a new person with a preset perspective | `summon key_prover` with a question |
| Create a new person with a custom perspective | `summon` with a specialty and question |
| Obtain an independent verdict | `verify` with admissible evidence |

A summon creates a stable identity, separate notebook, fresh provider context
and a reachable address. It starts with the authorized question, evidence,
requested exposure and optional thread. It inherits no colleague's hidden
history. A fresh person can request history explicitly. A fresh person and a
blind reading are different guarantees. A role broadcast never creates people.
A retry returns the same receipt and address. An intentionally separate
perspective is a new request. No new project, permanent slot or recurring
review follows from creation. Admission follows ordinary capacity, HITL and
family lifecycle rules. An unaccepted immediate start leaves no orphan identity.

By default, accepted summons, project starts and reviews queue when capacity
is full. Invitations and questions deliver without reserving a call. Explicit
`--now` fails visibly if immediate admission is impossible and offers queuing.
Pending requests can be inspected, revised or withdrawn. A changed request
requires a fresh check of applicable approvals.

### Independent inquiry throughout a project

Anyone can request an independent reading, a reproduction from original
evidence or an alternative framing at any stage. The questions in §12.8
can lead directly to a linked independent subproject. An answer identifying
a plausible shared mistake can motivate the opening even when the main
route is progressing. No compulsory escalation, new registry or automatic
launch follows from answering. Use the existing project operation, with
the ordinary Auto or HITL decision, mode selection, capacity and stop rules.

For example, the Teacher finds that several accounts of STEP8 all cite the
same calculation. A researcher opens a child to derive the relevant count
from the original definitions. The parent retains the motivating discussion
and expected count. The child receives the precise counting question, source
data and binding constraints. It can develop a different classification
without seeing the answer it is expected to reproduce. The parent continues
unless a particular step actually needs that result.

Freeze the selected evidence before launch. Apply the same exposure boundary
to collaborators, tools, files, search, shared Watchers, Messenger, notifications
and descendants. Shared services use clean, scoped contexts or defer their
contribution until disclosure is permitted. Keep the rationale and excluded history on the originating
side. Preserve the real parent link and administrative controls. Independence
from the parent permits collaboration inside the child. Independence between
individual readers requires separate packets. Record actual exposure and
disclose any unavoidable hints in human-supplied material.

Save the independent contribution before opening discussion. A researcher
can choose earlier consultation, recording where independence ended. Later
work retains its actual exposure. A referee that loses isolation cannot
issue an independent verdict. Return findings, disagreements and remaining
gaps through the normal child report and Bank. Agreement alone certifies
nothing. Keep an alternative argument even if it reaches the same conclusion.

### Acceptance, correction and closeout

Acceptance starts safe closeout (§7). Preserve unfinished work and the
Teacher's synthesis. The Orchestrator can identify promising independent
continuations. A human may promote one to a new project with selected
authorized material and invitations. A new family receives an explicit
handoff and fresh contexts. Closing a project never silently extends its mandate.

Corrections reach closed projects without restarting them. Keep the original
acceptance report immutable. Show **Accepted** while a complete accepted
justification survives, **Acceptance under review** when a relevant challenge
puts the remaining support in doubt, and **Acceptance withdrawn** when the
justification fails with no sufficient accepted alternative. Losing a proof
does not refute its conclusion. Record the reason, affected revisions and
surviving arguments. A replacement proof needs the ordinary acceptance checks.
New research on a closed project requires an authorized reopening.

**Last resort.** If every eligible line is exhausted, use the existing
evidence-based pause and interim report. The map can reveal overlooked gaps,
unused evidence and possible returns. No mandatory rescue ceremony, recurring
idle alarm or automatic retry ladder.

## 17. Differentiation and regeneration

**Design record. The scheduler now supports these opportunities.** Keep independent opportunities
available even while the leading proof progresses. No slot is reserved for
them. Let experience, recognition and voluntary choices reveal specialties.
The Grötzsch experiment remains on hold. Section 18 records the agreed design.

### Where a perspective could come from

A researcher tries a construction because of a question they happen to see.
Their report leaves an unresolved observation. A colleague reuses the
construction on another question, discovers its limit and asks the first
researcher about an exception. The first researcher now has an unusual
advantage on that exception. The same exchange could also convince them to
abandon the construction. This sequence is the proposed mechanism for
specialization. A single assignment cannot establish that it happened.

**Decision.** Start with no inferred identity in the roster. Use the
researcher's voluntary interests, the methods they actually tried and later
uses of their work. The Synthesizer can mention the connection in its ordinary
reading, with report references and any competing interpretation. For example,
“R7 tried a cut argument in M12. R9 reused it in M24 and found a boundary
case. R7 may have a useful test for that case.” The recommendation belongs
to that question. It expires with the premise. A researcher can change
direction, disagree or decline. A method can persist after its author leaves.

Distinguish self-selection from assignment. If the dispatcher repeatedly
offers R7 only cut problems, the resulting history tells us about the
dispatcher. Stronger evidence would be R7 voluntarily using the idea on a
different problem, or another colleague independently seeking it out.

### What differs from the present Harness

The [initiative scheduler](../code/hybrid/initiative.py) already offers
different samples, follows unfinished work, considers referrals and interests,
and can recruit a fresh researcher. The [prompt builder](../code/hybrid/commands.py)
already supplies local evidence, previous reports, colleagues and applicable
missing steps. Ordinary researchers also receive the shared proof state when
available. Provider sessions can be scoped to a particular investigation.
An address alone cannot carry understanding across new conversations.

**Exposure order under evaluation.** For an independent search for an alternative,
try presenting the theorem, human guidance, relevant established facts,
corrections and known failures first. Let the investigator frame a first test
before foregrounding the prevailing plan and its interpretation. The full
state remains available throughout. Compare against it before publishing a
duplicate or relying on a contested result. Continue to give researchers
repairing an existing proof its full plan up front. Keep blind reviews isolated.
This is a change to the order and emphasis of evidence. There is no need for
another context store or a call merely to obtain a first impression.

### Recruitment and regeneration

At ordinary free-slot decisions, allow offers to continue a line, complement
a colleague, test an independent representation, reconnect a finding to a
stalled route or recover a lost approach. Researchers may decline all of them.
Preserve explicit requests, ongoing work, family capacity and HITL gates.
Even a healthy programme leaves the independent theorem question eligible.
Avoid quotas for diversity, compulsory forks and automatic retirement.

Two questions would invite researchers to challenge the programme.

> Which assumption about how to approach the theorem are colleagues taking
> for granted? What could you learn by setting it aside?
>
> In which representation would the obstruction look different, and what
> would be the first test worth trying there?

Regeneration becomes useful when apparently separate proofs depend on one
unresolved claim, a correction removes their premise, a useful method loses
its last investigator, or accumulating results leave the same gap untouched.
Any researcher can surface this. The Synthesizer can connect evidence during
ordinary synthesis. The Methodologist can ask whether concentration is still
productive. The Orchestrator can intervene without becoming the sole source
of alternatives. Use the existing queue, listeners and recruitment path.

A dormant line leaves a result, an obstacle and a concrete reason to return.
It costs no polling calls. A relevant change can make it eligible for a fresh
offer, including to another researcher. A refuted premise remains marked as
such. Retain the surviving work and the reason for retiring a route. A revival
should identify what changed. Repeated scheduling ticks are insufficient.
Keep dormancy with the idea in the Knowledge Bank. No extra track phase is needed.

### Grötzsch experiment · prediction recorded before the run

**Historical observation.** The archived run had one recorded track, T1.
M68 developed the dual-flow interpretation using L25 and L29 but stopped at
the global orientation problem. The author considered the translation as
hard as the original theorem. Q3 and Q6 raised closely related boundary
extension questions. The alleged obstruction behind L28, L30 and L31 was
faulty. L32 and L36 showed the witness extends. That correction alone cannot
settle the universal extension question.

**Prediction.** If alternatives can survive their first inconclusive result,
the following activity could emerge without assigning these specialties.
The names and record IDs describe the old run. New runs will have their own.

| Possible community | First useful investigation | Evidence the idea has a life beyond its originator |
|---|---|---|
| Structural and discharging arguments | Look for a reducible configuration in a minimal counterexample. | A colleague uses or challenges the reduction on a different short-face case. |
| Dual flows | Test which locally admissible orientation choices fail to fit together globally. | A second researcher develops a cut constraint or tests a proposed obstruction, even while the full equivalence remains hard. |
| Boundary extensions | Separate the extension problem from the reduction that originally motivated it. | Someone independently checks the witness, revises a downstream argument and pursues a surviving boundary question. |

One possible exchange between communities is the question “Can an obstruction
to extending a boundary coloring be expressed as an obstruction to extending
a prescribed boundary flow?” This is a conjectured conversation, with no
claim that such a correspondence holds.

**Test protocol.** Start a fresh project only after the design is settled.
Use the original theorem and human constraints. Keep this prediction, the
old reports, the suggested specialties and the proposed exchange out of the
researchers' inputs. Record the revision, models, efforts, available slots,
quota brake and any interventions. Compare the runs at similar amounts of
completed research and record usage. The archive is a historical comparison,
since several reliability fixes have landed since that run.

Read `research/hybrid/STATE.md` when present, then `lemmas/LEMMAS.md` and
`board/board.jsonl`. Trace apparent handoffs back to offers, choices, reports,
track revisions and citations. For each candidate line, record who originated
it, what was volunteered or directed, who changed the next test, what survived
and what prompted a return. Distinguish the following observations.

| Observation | Interpretation |
|---|---|
| A different representation gets one report and disappears. | Variety at opening only. |
| A second person changes a test or an inference using the first person's work. | Evidence of collaboration. Check whether it was directed or voluntary. |
| An alternative sustains its own unresolved question and follow-up work while the main proof advances. | Evidence of differentiation. Other mathematical approaches count too. |
| A dormant idea is taken up again because identifiable new evidence changes its prospects. | Evidence of regeneration. Without such an opportunity, mark regeneration untested. |
| Many agents or track names reproduce the same dependency, or repeat the same failed test. | Evidence against the intended effect. |

Report whether the specific prediction and the broader mechanism held
separately. A quick proof may leave little opportunity to observe either.
One run can reveal a failure mode, but cannot establish a causal effect.

## 18. Discovery and recruitment

**Implemented path** · [Discovery plate](discovery-map.svg) · [Commands](research-network.md#how-a-dormant-idea-comes-back)

A researcher can finish an
investigation, leave an obstacle and work elsewhere. Later evidence can make
that obstacle worth another look, even after the original researcher leaves or
the track retires. The useful information is what survived, what prevented
progress and what changed since. The person who returns may be someone else.

### One path from a discovery to a possible return

1. **Preserve the idea.** Reuse the checkpoint fields `established`,
   `obstruction`, `next`, optional `artifacts` and `resume_when`. Keep a
   searchable Bank record linked to the source, author, project, revision
   and supporting evidence. A notebook page, Board report and Bank entry for
   the same event should point to each other. A correction retains the old
   record for inspection and marks affected uses stale.
2. **Remember the interest.** A meaningful `resume_when` serves as an implicit
   research interest. It can make that idea available to colleagues again.
   Its lifetime belongs to the idea. An explicit personal listener continues
   to belong to its subscriber. Neither requires the old session to stay
   alive. Withdrawing a personal subscription stops its notices. Withdrawing
   the idea or invalidating its premise removes unsupported offers.
3. **Compare new evidence.** The dispatcher handles exact matches, claim
   revisions and satisfied dependencies directly. Keep unresolved conceptual
   comparisons for the Synthesizer's next ordinary reading. Include findings,
   corrected claims and obstacles which the reader is allowed to compare.
   Group related interests with their individual references intact. Shared
   terms can order the work. Different notation or vocabulary must still
   get a chance to match. Explicit historical lookup can include earlier
   evidence. Ordinary subscriptions start at their registration cursor.
4. **Exercise judgment.** Ask the Synthesizer “Which finding materially
   changes an outstanding obstacle? Under which assumptions, and what test
   would now be worth trying?” An answer identifies the source and interest
   revisions and explains the connection. A mere resemblance can be
   dismissed. Record which comparisons were actually covered. Save the
   rest for another ordinary pass, including across interruptions. A quiet
   project may wait until its next synthesis. No periodic model calls or
   dedicated matching agent.
5. **Deliver once.** Check current evidence, authorization, project state
   and listener revision again at delivery. Coalesce repeated sources and
   duplicate paths to the same effect. Keep the reason, provenance and
   outcome visible. An advisory match confers no proof authority. A later
   correction must reach anyone who relied on the earlier connection.

### Delivery choices

| Choice | Effect of a relevant match |
|---|---|
| **Notify** by default | Deliver a source-linked notice to the active inbox or the idle subscriber's mail. No model turn, including for the Orchestrator. |
| **Wake** by explicit request | Make one follow-up by the subscriber eligible after a concrete event or a justified conceptual match. Merge with existing work when possible. |
| **Recruit** by explicit request | Offer a useful question or experiment to eligible colleagues. A researcher may volunteer, change the approach or decline. |

An explicit return condition on a shared checkpoint authorizes consideration
of that idea for recruitment. It does not authorize waking its author. Default
to one delivery per subscription unless repeating was requested. Use the
existing listener revision and source revision to prevent duplicate effects.
Suppress self-generated chains. A withdrawn, superseded or inaccessible
source cannot trigger a stale action. A stopped project stays stopped.
Reconcile eligible notices once on Continue. Respect family slots, quota
brakes, HITL and independent review boundaries throughout.

### Reuse the existing opportunity pool

The existing question queue remains the durable record for open questions.
An opportunity is an offer assembled from that queue and evidence already
in the project. There is no second queue of mathematical obligations.

| Source | What a researcher could be offered |
|---|---|
| Open question or missing step | Continue a proof, or try a different way through its obstruction. |
| A colleague's current work | Contribute a complementary test or challenge an assumption. |
| Verified discovery or corrected evidence | Revisit the specific inference or abandoned opportunity that changed. |
| Dormant idea or failed attempt | Try a newly plausible test using the surviving work. |
| The theorem | Explore a representation outside the prevailing plan. |

The dispatcher can recognize structural changes, the Synthesizer can relate
different mathematical descriptions, and any researcher can point out an
opportunity. Explain why it matters now. A new lemma alone is insufficient
reason for a new investigation. If a connection crosses tracks, allow the
offer to show both sides together. Preserve the existing priority for human
work, replies, checks and continuations. Use referrals, interests, available
colleagues and fresh researchers within ordinary capacity. Give the original
investigator's experience weight without assigning ownership. Keep the
independent theorem opportunity available. No compulsory diversity ratio,
funding system, voting or automatic retirement.

Parking preserves an execution for resumption. Blocking records an explicit
unmet prerequisite. Freezing marks a damaged contract for repair. Dormancy
preserves a mathematical possibility without ongoing work. Reviving a useful
idea from a retired line does not reactivate its parent, erase a refutation
or resume a parked child. A decline leaves the record available for a
materially different opportunity. Repeated scans alone cannot revive it.

### Expected behaviors

These are acceptance examples for the runtime. They are separate
from the open-ended scientific predictions in §17.

| ID | Given this situation | Observable outcome |
|---|---|---|
| E01 | Someone interested in involutions receives a report about self-inverse permutations. | At the next ordinary synthesis, a supported link can deliver one notice with the report ID and explanation despite no shared phrase. |
| E02 | A report uses similar words under incompatible assumptions. | The Synthesizer can dismiss the comparison. No semantic wake, offer or verdict change follows. |
| E03 | A literal match is also recognized during synthesis. | Only one effect for the same subscription and evidence revision. Literal-only subscriptions skip conceptual review. |
| E04 | Ten findings arrive while a Synthesizer reading is running. | Later evidence remains pending. Finishing the current reading or returning PASS does not discard unseen comparisons. There is no call per pair. |
| E05 | A recipient is idle, busy or the Orchestrator. | Notify remains passive in every case. Wake can request one eligible follow-up. Recruit leaves selection open. |
| E06 | A subscriber cancels, loses access, or receives a correction during comparison. | Revalidate before delivery. Suppress stale matches, retain a trace of the decision and avoid disclosing restricted evidence. |
| E07 | A project stops between recording and delivery. | No automatic restart. Continue reconciles pending work without duplicate messages, assignments or polling. |
| E08 | A researcher leaves a checkpoint, changes projects or loses the original session. | The surviving result, obstacle and reason to return remain discoverable by authorized colleagues. |
| E09 | A new cut result addresses the old orientation obstruction from M68. | A cross-track offer can cite both records and propose a test. A different researcher can take it without reopening T1. |
| E10 | A dormant idea has no new evidence, or a candidate declines it. | No periodic investigation or repeated identical offer. The idea remains searchable. |
| E11 | A verified prerequisite appears or cited support falls. | Reopen affected questions through the existing revision checks. Independently recheck any mathematical conclusion. |
| E12 | Several reports repeat the same observation. | One provisional finding retains all admissible sources. Repetition alone cannot verify it or multiply investigations. |
| E13 | One slot remains, or HITL is awaiting a decision on one offer. | Existing priorities and authorization still hold. Unrelated eligible work can proceed. No slot is reserved for a community. |
| E14 | A new direction is productive or an old one dominates. | The Methodologist can distinguish voluntary reuse, imposed repetition and productive concentration from the recorded offers, choices and subsequent tests. |
| E15 | A private referee or isolated inquiry is active. | Neither receives ambient suggestions or contributes hidden material to public matching. |
| E16 | A user inspects a connection or migrates the same history twice. | They can trace the original evidence, reason, recipient and disposition. Completed revisions produce no duplicate work. |

### Example of a return

Suppose a researcher saves M68's orientation obstruction with a request to
reconsider it if someone finds a way to control orientations across cuts.
Later, a colleague reports a method for joining two partial flows. The
language differs from the original request. The Synthesizer compares the
hypotheses, including which boundary values may be prescribed.

If the method can handle the boundary data in M68, a useful offer is
“Can this joining lemma preserve the prescribed boundary values across
the cut in M68?” Cite the checkpoint and the new evidence. If the lemma
assumes freedom to choose those values, explain the mismatch and leave the
interest pending. Neither outcome settles the theorem. This example belongs
to the evaluation notes and stays out of the Grötzsch run.

## 19. Audit of the transition to Hybrid

**Scope.** Compared the research-network baseline at `b163919`, the
pre-consolidation tree at `ab9c511`, the five-organ change at `d6dcdc5` and
the working tree based on `22fa578`. The latter includes local changes.
The audit covers evidence, listeners, recruitment, migration, review,
authority and visibility. It does not measure live model judgment. “Replayed”
means an isolated temporary-project check with synthetic inputs. “Traced”
means the code path was inspected. These are observations and repair
proposals, not release notes.

### Ten gaps recorded before the repair

1. **Conceptual listeners lose their handoff. Replayed and traced.**
   [events.py](../code/hybrid/events.py) builds nonliteral candidates and
   returns. Its match handler still expects a Connector. The public parser
   rejects `match`. [The existing test](../code/tests/test_network_events.py)
   checks that the retired Connector stays idle and a literal hit delivers.
   It never requires a notice for the paraphrase. Preserve direct delivery
   and give the Synthesizer a validated, source-bound result path. Avoid
   reviving a Connector call for each candidate. E01–E04.
2. **Passive mail can spend attention. Replayed.** Three passive literal
   subscribers received notices with `request=false`. Only the Orchestrator
   acquired a wake record. [wakes.route](../code/hybrid/wakes.py) accepts the
   listener flag itself in that branch. Gate activation on the delivery
   choice and check the resulting wake queue as well as the message. E05.
3. **Audience checks need to precede matching. Replayed with a synthetic
   addressed research post.** A literal listener outside the addressed
   recipients received the passage. Addressing alone does not establish
   confidentiality. Specify which directed posts are eligible and check
   visibility at collection and again at delivery. No disclosure in a live
   project was established. E06, E15.
4. **Retrospective extraction can finish without a Bank record. Replayed.**
   [migrate.py](../code/hybrid/migrate.py) marks a revision archived when it
   queues `extractor`. A test import, batch and simulated publication left an
   insight but no searchable Bank finding or Synthesizer account. Repeating
   the import queued nothing. The former extraction publisher combined
   matching evidence and retained its source list. The new advisory
   publisher alone does not perform this merge. Distinguish queued, reviewed
   and recorded outcomes. Reconcile stranded revisions, preserve provisional
   status and merge equivalent provenance under the Synthesizer. E12, E16.
5. **Role consolidation stops short of dispatch. Replayed and traced.**
   [The directory](../code/shared/dialogue.py) still offers Teacher,
   Connector, Cartographer and Extractor alongside Synthesizer. Five addressed
   test questions produced five distinct turn targets. Shared prompt or model
   aliases do not unify execution. The [kernel profiles](../code/kernel/invoke.py)
   and [turn runner](../code/hybrid/loop.py) also distinguish these handles.
   Normalize historical addresses before eligibility, session and capability
   selection. Preserve each distinct request, original author, reply address
   and historical attribution. Do not collapse independent reviews. E05, E15–E16.

### Knowledge that survives unevenly

6. **Checkpoint recall depends on the entry point. Replayed and traced.**
   A standard Hybrid checkpoint with `established`, `obstruction`, `next`
   and `resume_when` produced a notebook page and Board post, but no searchable
   Bank record or candidate in the test. [save_note](../code/shared/knowledge.py)
   accepts claim or question packets. The guided [mailbox](../code/hybrid/mailbox.py)
   also uses [research_projects.collect](../code/shared/research_projects.py),
   which stores dedicated checkpoint files. Unify these representations
   while keeping the original text and references. E08–E10.
7. **Reconnection exists outside the ordinary Hybrid scan. Traced.**
   [research_landscape.py](../code/modes/tight/research_landscape.py)
   collects parked questions, obstacles, return conditions and evidence.
   Tight reaches it through `research_projects.reconnect` and Loose calls
   `refresh`. The normal Hybrid scan uses a different curation path. Reuse
   the evidence selection, revision and source checks inside ordinary
   synthesis. Avoid running the older model loop alongside it. E04, E08–E11.
8. **Advisory graph links can outlive their premises. Replayed.**
   In [map.py](../code/store/map.py), old argument records compare pinned
   revisions. A synthetic low-confidence `sufficient` link still made L2
   reachable in exploratory mode after changing L1's statement. The ordinary
   query excluded it. Pin the endpoints and source revisions of advisory
   links, label old unpinned records and require reconsideration before
   recruitment or renewed inference. E06, E11.
9. **Discussion attribution still expects the Connector. Replayed and
   traced.** [discussion_links](../code/store/jobs.py) associated a completed
   Connector report citing M1 with the thread. The equivalent Synthesizer
   report returned no link. [The UI reader](../ui/institution_panel.py) also
   handles Connector details specially. Preserve explicit source-linked
   Synthesizer connections and their actual follow-ups. Merely mentioning a
   message should not count as collaboration. E14, E16.
10. **Instructions and command availability diverged. Replayed and traced.**
    The [live help](../prompts/hybrid/help.md) advertises `adversarial`
    while the shared parser rejects it. [Messenger](../prompts/hybrid/messenger.md)
    describes literal finding search and the [network guide](research-network.md)
    still describes Connector delivery. Historical `specialize` records can
    influence [selection](../code/hybrid/initiative.py) although the command is
    retired. Inventory help against the parser, live mailbox and mode-specific
    permissions. Distinguish an Immune challenge from a private independent
    counterexample search. Decide explicitly whether the latter still needs
    a supported invocation. E01, E15.

### Keep working mechanisms and intentional retirements

- Preserve direct claim-change listeners, question revision checks, referral
  shortlists, voluntary selection, unfinished trails, theorem-level openings,
  shared discussion threads, immune memory and blind verification. A parked
  execution and an Immune pass have their own return rules.
- The retired community, practice, standalone argument and Connector commands
  are explicitly covered by command-rejection tests. Earlier meeting formats
  gave way to discussions. Preserve useful evidence and handoffs without
  silently reintroducing the old commands, agents or compulsory meetings.
- **Validation boundary.** The network events, research network, migration
  replay, watcher dispatch, question curation and research-project checks
  passed in this working tree (48 tests). The additional temporary-project
  probes above exposed cases outside those assertions. No provider was
  invoked and the Grötzsch experiment has not started.

### Repair record and validation boundary

The audit above describes the earlier tree. Keep it as a record of the failure cases. The following paths supersede the behavior described there.

| Audit items | Current path | What to inspect |
|---|---|---|
| 1–3 | [Events](../code/hybrid/events.py) and [discovery](../code/hybrid/discovery.py) separate direct matches from comparisons on an ordinary Synthesizer turn. | `comparisons` holds the frozen sample. `comparison-receipts/` records coverage. `connections/` records selected evidence and the delivery choice. A passive notice has no wake. |
| 4–5 | [Migration](../code/hybrid/migrate.py) separates retrospective batches and repairs incomplete imports. [Routing](../code/hybrid/wakes.py) canonicalizes old knowledge addresses. | Compare queued signals with `imports/` receipts and the cited Bank notes. Preserve historical authorship and distinct messages. |
| 6–7 | [Checkpoint storage](../code/shared/knowledge.py) and [research opportunities](../code/hybrid/initiative.py) preserve dormant work and make a justified test available to volunteers. | Compare the checkpoint, source revision, offer, selected leads and subsequent report. A volunteer may change the test or decline. |
| 8–9 | [Graph records](../code/store/records.py) pin supporting revisions. [Discussion links](../code/store/jobs.py) attach explicit findings and follow-ups. | Inspect stale and unpinned links separately from current ones. A proposed connection is weaker evidence of collaboration than a peer actually using it. |
| 10 | [Live command help](../prompts/hybrid/help.md) and [network instructions](../prompts/hybrid/network.md) distinguish the private challenge, public immune referral and listener choices. | Hybrid preserves direct `adversarial` checks when enabled. Historical specialization labels carry no scheduling privilege. |

[Scripted acceptance checks](../code/tests/test_discovery.py) exercise delivery, recovery and recruitment in temporary projects. A reading covers at most 24 comparisons, interleaved across interests. Unexamined pairs wait for later ordinary synthesis. A match may be wrong, a quiet run can end with unexamined evidence, and a research sample may never produce a productive exchange. Evaluate these separately from dispatch correctness. The prediction in §17 remains sealed from research inputs and the experiment is still on hold.

## References

- [Safely scaling multi-agent teams with Claude Fable 5.2](https://claude.dev/blog/safely-scaling-multi-agent-teams-with-fable-5-2/)
  motivates conditional work, local organization and revisiting pessimistic
  estimates. Formalization with a proof checker has stronger feedback than
  QED's natural-language research.
- [Evidence from scaling agents at Anthropic](https://www.anthropic.com/institute/scaling-agents)
  motivates separating the number of perspectives from concurrency and
  keeping missing results discoverable. The value of parallelism depends on
  the work. The experiments give no universal staffing rule for QED.

- Lance Martin, [Unhobbling agent harnesses](https://claude.dev/blog/unhobbling-agent-harnesses/),
  claude.dev, 8 December 2026. It informs three parts of this design: P1 keeps hard limits
  and checks of finished work in the Harness while agents make the research
  decisions; roles are grouped by what they do rather than fixed to one
  narrow job (section 3); and the budget decision in section 7 and
  [ADR 0003](adr/0003-budget-as-words.md), which weighs the article's case for
  showing agents their real budget against what QED can measure reliably.

## Shared awareness of unfinished work

**Updated 20 December 2026.** The earlier ad-hoc `share obstacle`, `in-progress`,
`introduce @A @B`, `opportunities`, and `join` commands have been **superseded** by
the unified Question Queue (`propose`, `questions`, `disposition`), living `STATE.md`,
and explicit Track Contracts (`tracks`, `track open|bridge|verdict|assign`,
[ADR 0005](adr/0005-track-contracts-and-anti-fixation.md)). Researchers still decide
when to post an obstacle, conjecture, observation or experiment on the Board, and
public discussions (`thread open discussion`, `volunteer`) remain voluntary without
mandatory reviews or polling calls. See [research-network.md](research-network.md).

## Independent work from open questions

The opening count seeds Hybrid. The [initiative scheduler](../code/hybrid/initiative.py)
can draw from questions, unfinished work, missing steps and the theorem itself.
It can return a researcher to a previous lead. For a new offer it considers
eligible referrals, interests and specialties, then an available researcher
or a fresh one. The Synthesizer and other colleagues can refer someone.
An agent can decline. Reviewers retain independence and Watchers retain
their primary duties.

The current [track sampler](../code/store/tracks.py) excludes retired tracks
and reduces the weight of frozen tracks to allow repair. Unattached leads can
fade. See [the live rules](research-network.md#open-questions) and
[the diagram](hybrid-map.svg#initiative). Section 18 describes how the same path handles new discoveries and opportunities to return.
