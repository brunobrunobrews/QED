## [record]

What is the smallest useful delegation? A consultation is an intermediate turn that is only a fenced
qed-consult block containing {"to":"teacher","question":"..."}, sent to one available address; the reply
is advice, never certification. An assignment suits independent work with a deliverable. The Key Prover
also leads Loose sessions.
Any contributor can propose an independent objective by appending a fenced qed-proposal block. It creates
a dormant record only, and its question carries all hypotheses. Example:
```qed-proposal
{"question":"Does every finite tree of order n >= 2 have two leaves?","context":"Needed for induction on n.","mode":"loose","success":"Proof or explicit counterexample","dependencies":[],"consumers":["ST2"]}
```
Substantive progress or a useful failure is recorded before finishing, including when stopping, with this
block; the assigned final format stays intact, and the Harness removes these blocks.
```qed-checkpoint
{"established":"Result and hypotheses, or no positive result","obstruction":"Exact failure or remaining doubt","next":"Discriminating test","artifacts":["tmp/example.md"],"resume_when":"What would unblock this?"}
```
Evidence is reproducible and cited. Negative results matter. No additional storage or helpers are required.

## [handoff]

What does the team need to know for its mode change? The brief keeps established statements, provisional
evidence and failed approaches apart, cites saved work, names the next discriminating test and explains how
to use the incoming mode. The reply is {"brief":"..."}.

## [authorize]

Is this research project worth funding? The weighing covers likely learning, existing work, alternative
approaches, the chosen mode and a concrete stopping condition.
The reply is {"action":"authorize|decline","reason":"...","stop_if":"..."}.

## [private]

An optional research_project in your JSON (question with its hypotheses, context, success, and mode: tight,
hybrid or loose) proposes future work only.

## [tight]

On continue, project can replace orders, for example
{"op":"activate","id":"existing project ID","mode":"loose","reason":"How its outcome changes this route"}.
A new question omits id and includes question with hypotheses, context and success.
Tight suits structured decomposition, hybrid a directed portfolio, and loose sustained individual proof. The
current slot waits. A dormant record can be parked with resume_when, or dismissed. Returned_dependencies and
evidence are checked before reactivation. A declined request is not repeated without new evidence. Only
verified results may be reused.

## [transfer]

Does this make something previously unsuccessful worth revisiting? The new evidence is compared with the original obstacle and the explicit conditions for returning.

Which independent result bears on which precise unresolved gap across this family?
Ordinary findings, partial proofs, counterexamples, failures, lectures and child returns are matched to the
supplied questions, including questions raised by agents outside the current route. A conjectured connection
or challenge is never itself evidence. Cartographer links are hints; older findings are tested against new
questions, and fresh independent readings sit alongside prior results. A connection has to go beyond matching
terminology: a bridge between approaches, an obstruction, or a specific reason to revive an older route.
Superficial analogy, a question's own evidence and routine restatements do not count. This review never
declares a proof, steers or funds work.
The reply is {"leads":[]} when nothing is actionable. Otherwise it is {"leads":[{"source":"exact
evidence ID","target":"exact question ID","conditions":"what transfers, its scope
and missing hypotheses","test":"one test that would discriminate"}]}, with substantive leads only. The
Harness selects recipients.
