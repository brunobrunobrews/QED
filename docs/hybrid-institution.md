# Hybrid as an institution

**Implementation notebook · 16 December 2026.** This notebook describes what the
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
an institution of specialists who trust each other's work within its remit.

*Reason.* Commands produced compliance without judgment. Cooperation has to be
something an agent chooses because it knows the institution and its colleagues.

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

**P4 · The institution is discoverable.** Each agent can find out where it is,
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
| The numbered decision loop (one JSON action per Orchestrator turn, in `hybrid_chair.run`) is removed. `hybrid_engine` runs sittings: every colleague, the Orchestrator included, works in turns of `qed` commands, and every Hybrid call goes through `hybrid_engine.ask`. | Two loops for one mode meant two sets of rules for the same work. The engine already did everything the loop did. |
| A Board message to a colleague gets one delivery receipt per recipient, with one rule for its states (`hybrid_dispatch.receipt`, `advance`). | Cancel, acknowledge and resume each moved receipts by their own rules, so a late delivery could undo a cancellation. |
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
| Methodologist | Could QED have organized this research more effectively? | Kept. |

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
notebook, discussion, earlier answers or institutional interpretation. The
caller can bring the resulting idea into the public discussion afterwards.

### Teacher and institutional memory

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
It covers the parent and linked descendants. It has two readers. A specialist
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

In **Hybrid**, a project runs as an institution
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
| `status` | Delivery, replies, execution state, wait reasons, human gates and recorded outcomes by ID. |
| `help`, `help verify`, `help seminar` | Available capabilities, exact syntax, examples, consequences and recovery options for a particular action. |

These queries read authorized data directly. They neither wake colleagues
nor advance delivery acknowledgements. A search for switching arguments
returns the relevant passages. “Why have these arguments repeatedly failed?”
is a question for the Teacher. An agent with no shell can use the same reads
through the Harness. A private reader can inspect only its admissible packet
and tools. Even a search result, file name or suggested recipient can reveal
information the reader should never see.

#### A personal notebook and a usable workspace

Each recurring research agent has a persistent notebook within its project.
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

**Inviting a colleague.** A project keeps a stable roster identity such as
`key_prover#1`. A call address such as `key_prover_a8_r3_p1` identifies one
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

> Was there anything about this institution that made useful research
> unnecessarily difficult?

An agent can use `observe` to report a concrete incident, such as losing
an experiment on resume, missing an earlier proof in search, receiving
contradictory instructions or abandoning a consultation to avoid interruption.
The Methodologist compares incidents across calls and proposes changes to
QED's organization or tools. No survey, extra call or mandatory response is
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
| `verify [--depends …]` or `verify L5` | Supplied `statement:` and `proof:` with verified dependencies, or a specific Bank revision | Detailed Verifier |
| `adversarial` | `statement:`, optional `focus:` | Adversarial reviewer |
| `decompose` | `question:`, `context:` | Decomposer |
| `strategize [--seat 2]` | `question:`, `context:` | Strategist panel, or one seat |
| `strategize --independent` | `question:`, admissible `facts:` only. No shared `context:` | A fresh, isolated Strategist |
| `literature` | `question:`, `context:` | Literature on demand |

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

**Orchestrator only.** A sitting supports `submit` (a whole proof for acceptance),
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
`hybrid_commands.py`. Every Hybrid call goes through `hybrid_engine.ask`, which
sends the assembled prompt with no other instructions. Private reviews call the
runner directly in `private_review.ask` with only their packet.

**Referee view.** The material for a checker contains the exact statement,
definitions, hypotheses, mathematical argument, admissible dependencies,
necessary artifacts and relevant verification standards. A standalone
independent Strategist receives the question and admissible facts. Neither
receives authorship, the Board, previous judgments, strategic preferences,
a desired outcome or a Teacher interpretation. Escalation may identify the
unclear mathematical step. A private request alone does not make a reviewer
independent.

**What else reaches the provider.** Four things, each mechanical:

| Where | What it adds |
| --- | --- |
| `qed_mailbox.call` | While a turn runs, the mailbox path `inbox.json` and the `live` (or `guided`) section of the help. The agent writes `qed` commands to `requests/NAME.qed` and reads each answer under `answers.NAME` during the same turn; `new` lists every message since the turn began with its receipt. Every working call in every mode has one, and no second (operator) inbox. |
| `model_runner` | Removes budget and quota meters from every prompt (ADR 0003). |
| `model_runner` | After a model switch, "Read problem.tex and the saved proof before continuing" and the model-switch reference. |
| `model_runner` | For Codex and Gemini, moves the same three parts into the provider's format. |

*Reason.* Before the rewrite, about fifteen places along the Tight call path
appended their own text (orders, command syntax for some tools, notices the
agent did not ask for). Agents received several copies of overlapping rules in
different formats, which defeated the three-part prompt and P3. Tight and Loose
keep that assembly (`agent_runner.call` adds the Brief and unread directed Board
messages); bringing them into the institution is outside this notebook (section 11).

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
the institution's memory while nobody is spending quota on them.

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

**Design boundary.** Board posts hold the conversation. The Knowledge Bank
holds reusable evidence and the Teacher's synthesis. The journal records
execution receipts, coordination decisions and checkpoints. Hybrid adds no
separate question registry, ownership field or question lifecycle. Only
executable work competes for slots.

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
  enters the institution's records. The Teacher and Connector can later bring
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

**Literature on demand.** A colleague can request a fresh search with a
specific question and context, just as they can request VERIFY, ADVERSARIAL,
DECOMPOSE or STRATEGIZE. An existing citation can be retrieved from the Bank.

### Autonomous research and shared capacity

**Hybrid has no internal funding system.** In Auto every agent can initiate
research. This includes experiments, consultations, interviews, pollination,
independent readings, sustained investigations, Tight pipelines, Seminars
and subprojects in any supported mode. A researcher can continue useful work
across rounds without renewal. There are no individual allowances, grants,
internal spending receipts or fixed round budgets. No question is exclusive.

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

An illustrative sitting might begin with this summary.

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
| Sittings, jobs, every agent call, closeout, upgrade of older runs | `hybrid_engine.py` |
| Board routing, delivery receipts, seats, wake events | `hybrid_dispatch.py` |
| Records in `research/hybrid/` and the overview the interface shows | `hybrid_store.py` |
| The `qed` grammar, the three-part prompt, lookups and seat mail | `hybrid_commands.py` |
| Command effects, authority checks, replayable receipts | `hybrid_actions.py` |
| The live mailbox during a turn | `qed_mailbox.py` |
| Call names: `turn_<role>_<n>` for colleague turns, `investigation_<role>_<id>_<n>` for funded investigations (older runs: `hybrid_`) | `hybrid_engine.py`, `hybrid_chair.work` |
| What changed since the Orchestrator's last sitting | `hybrid_commands.changes` |
| Versioned evidence and the watchers (sections 3 and 8) | `hybrid_evidence.py` |
| Programme snapshot, independent readings, proof acceptance | `hybrid_chair.py` |
| Family authority, HITL review and shared slots | `family_chair.py`, `family_capacity.py` |
| Offline preview and migration of older records | `migrate_hybrid.py` |
| Prompts | `prompts/hybrid/` (questions, handbook, help, Orchestrator, watch) |

## 10. Migrating existing runs

Migration has two parts. **Record migration** preserves execution state.
**Retrospective consolidation** queues earlier evidence for the watchers.
Neither resumes a stopped run, replays completed research or turns a historical
suggestion into a launch.

### Preserve execution state

- `python code/migrate_hybrid.py <project>` previews the linked family without
  starting a model: per project, the Board boundary, the number of sources and the
  unfinished journal rows.
- `--apply` writes a receipt to `research/hybrid/migration.json`: the Board
  message boundary, the last journal number, a revision for each source (Board
  messages, finished journal rows, notes, checkpoints, Teacher, graph and finding
  records, Bank entries) and the unfinished rows. It retires an unfinished legacy
  `rescue` action with a journal note and replays the family's knowledge records
  locally (`institution.consolidate`, no model calls). A second pass keeps the
  first boundary. Journal numbering is never changed.
- Without migration, the first Continue upgrades the run itself. When there is no
  `sitting` record, `hybrid_engine.run` ends the run if a proof was accepted under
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
- **Other modes.** Tight and Loose are not part of the institution. Tight's
  research review still uses its rescue sequence, and the Loose referee still
  accepts after a single verifier call.

## References

- Lance Martin, [Unhobbling agent harnesses](https://claude.dev/blog/unhobbling-agent-harnesses/),
  claude.dev, 8 December 2026. It informs three parts of this design: P1 keeps hard limits
  and checks of finished work in the Harness while agents make the research
  decisions; roles are grouped by what they do rather than fixed to one
  narrow job (section 3); and the budget decision in section 7 and
  [ADR 0003](adr/0003-budget-as-words.md), which weighs the article's case for
  showing agents their real budget against what QED can measure reliably.
