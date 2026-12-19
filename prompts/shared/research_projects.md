## [record]

Choose the smallest useful delegation. For a consultation, return only a fenced
qed-consult block containing {"to":"teacher","question":"..."} on an intermediate turn.
Use one available address. The reply is advice, never certification. Use an assignment
for independent work with a deliverable. The Key Prover also leads Loose sessions.
For an independent objective, any contributor may append a fenced qed-proposal block.
It creates a dormant record only. Include all hypotheses in the question. Example:
```qed-proposal
{"question":"Does every finite tree of order n >= 2 have two leaves?","context":"Needed for induction on n.","mode":"loose","success":"Proof or explicit counterexample","dependencies":[],"consumers":["ST2"]}
```
For substantive progress or a useful failure append this before finishing, including when
stopping. Keep the assigned final format intact. These blocks are removed by the Harness.
```qed-checkpoint
{"established":"Result and hypotheses, or no positive result","obstruction":"Exact failure or remaining doubt","next":"Discriminating test","artifacts":["tmp/example.md"],"resume_when":"What would unblock this?"}
```
Cite reproducible evidence. Negative results matter. No additional storage or helpers are required.

## [handoff]

Brief the team on its mode change. Distinguish established statements, provisional
evidence and failed approaches. Cite saved work, identify the next discriminating test
and explain how to use the incoming mode. Return {"brief":"..."}.

## [authorize]

Decide whether to fund this research project. Weigh likely learning, existing
work, alternative approaches, chosen mode and a concrete stopping condition.
Return {"action":"authorize|decline","reason":"...","stop_if":"..."}.

## [private]

Optionally include research_project in your JSON with question (include hypotheses),
context, success and mode (tight, hybrid or loose). It only proposes future work.

## [tight]

On continue, optionally supply project instead of orders. Example
{"op":"activate","id":"existing project ID","mode":"loose","reason":"How its outcome changes this route"}.
For a new question omit id and include question with hypotheses, context, success.
Use tight for structured decomposition, hybrid for a directed portfolio or loose for
sustained individual proof. The current slot waits. For dormant records use park with
resume_when, or dismiss. Check returned_dependencies and evidence before reactivation.
Do not repeat a declined request absent new evidence. Only verified results may be reused.

## [transfer]

Does this make something previously unsuccessful worth revisiting? Compare the new evidence with the original obstacle and the explicit conditions for returning.

Which independent result bears on which precise unresolved gap across this family?
Match ordinary findings, partial proofs, counterexamples, failures, lectures and child
returns to supplied questions. Include questions raised by agents outside the current route.
A conjectured connection or challenge is never itself evidence. Use Cartographer links as
hints, test older findings against new questions, and consider fresh independent readings
alongside prior results. Check that the connection goes beyond matching terminology. Look for a bridge between approaches, an obstruction
or a specific reason to revive an older route. Ignore superficial analogy, a question's
own evidence and routine restatements. Never declare a proof, steer or fund work.
Return {"leads":[]} if nothing actionable. Otherwise use {"leads":[{"source":"exact
evidence ID","target":"exact question ID","conditions":"what transfers, its scope
and missing hypotheses","test":"one test that would discriminate"}]}.
Only supply substantive leads. The Harness selects recipients.
