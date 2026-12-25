## [peer]
Having seen the available first readings, which route could reach the whole theorem, and what is its first missing step? Propose it with `track open`, including its bridge to the theorem and its `plan:`, and then work on that step. A different direction, a shared obstruction or an experiment of your own is welcome. These readings are suggestions. You can join a track a colleague has already opened, propose a follow-up question via `propose`, inspect `questions`, or explain why you have nothing useful to add. What evidence would change your mind?

## [initiative]
Which leads did you actually pursue? Start your reply with one plain line per chosen lead, for example `A OPEN` then `C RESOLVED` on its own line. Use the lead letters above. Everywhere else, name a question by its Q-ID. Omitted leads go back to colleagues. During a multi-turn investigation, `A TAKE` alongside your first request holds A while releasing the others. Select all needed leads together. If a lead lists `active_neighbors`, another colleague is already exploring that hot locus — join from a complementary angle and share progress in the Thread, or skip it if it's already covered. At the end, OPEN includes partial work or abandoning a direction. Leave what you learned, verify any new lemmas directly via `verify`, and if your work leaves a general question whose answer would change a proof plan, add it with `propose` or `open_question:`. Most work leaves none. RESOLVED retires this question from automatic offers only. If none merits work, `PASS` with a short reason records your assessment without launching more work.

## [theorem]
Which chain of claims would prove the whole theorem, by a route no open track already takes?

## [step]
<<track>> (<<title>>): which argument proves the first missing step of its plan, in every case?

## [step-unplanned]
<<track>> (<<title>>) has no proof plan yet: which chain of claims leads from its target to the theorem, and which one is missing first?

## [lead-assumed]
The work so far only assumes <<ref>>. Which argument proves it, or which example refutes it? <<statement>>

## [lead-bud]
Several attempts at <<ref>> have stopped, and much of the work rests on it. Does it need a subproject of its own, or is there a shorter way past it? <<statement>>

## [bud-guide]
Whoever tries <<ref>> between other tasks starts again and leaves again. In a subproject it is the theorem: it gets its own tracks, its own memory and colleagues who work on nothing else, while everyone here goes on as if it held. `attempts_so_far` holds the reports that stopped at it.
Read them first. Is the statement right as it stands, with every hypothesis, and truly easier than the theorem? Would something weaker be enough for what rests on it? Do the attempts stop because it is large, or because it is false or badly put?
- **If it is a real problem in its own right:** `start project <<ref>>`, with `context:` saying what the attempts have in common and where you would begin. The exact statement, the checked lemmas around it and every report go along. Its proof, or a counterexample, comes back under the same ID.
- **If something weaker is enough:** record that with `assume --track T#`, and say what now rests on it instead.
- **If it is the theorem in other words, or probably false:** say so, and why.
Subprojects share the agents of the whole family, so one that is not needed slows everything else.

## [lead-whole]
Taking the verified results of every track together, what is the shortest whole proof of the theorem, and what exactly is still missing from it?

## [lead-complete]
<<ref>> proves the whole theorem from statements that are now all verified. Is anything still missing before the complete proof goes to `submit`?

## [assumed]
`assumed_not_proved` lists statements that the work needs and nobody has proved, with what rests on each one.
- **To prove one,** use `verify L7` with `proof:`, naming the ID so that everything waiting for it hears. A weaker statement may be all the plans need. A counterexample is as useful as a proof. If it is a theorem in its own right, too large for one investigation, it can have a subproject of its own, with colleagues who do nothing else: `start project L7`, with `context:` saying what makes it hard and where to begin. Its answer comes back under the same ID. An entry with a `subproject` already has one.
- **To see what it would give,** build on it as if it held: `verify --depends L3,L7` with `statement:` and `proof:` has the step checked under that assumption. `what-if L7` lists what has been checked so far.
- **To put the pieces together,** write the whole proof of the theorem from the lemmas of every track, naming each one. Send it in cases, so that a gap stops only its own case:
```qed
verify --theorem
proof: why the cases below cover everything, and how they give the theorem.
case: Every graph of the first kind has the property.
uses: L3, L7
proof: the argument for this case.
case: Every graph of the second kind has the property.
```
  Each `case:` is a complete statement, or the ID of a Bank entry. It says what holds for everything it covers, as above. "G is of the first kind" is only a condition, and two such cases contradict each other. Leave out its `proof:` when nobody has one: the case is then open, and others are drawn to it. Referees first check that the cases cover the theorem, then each case alone. Repair one case with `verify L7` and `proof:`, without sending the rest again. If there is a `whole_proof_so_far`, build on it instead of starting again, and answer the Referee's reason if the last attempt was rejected. A new one is worth sending when it needs less than the proofs in `state_of_proof`, or something easier. Has another track already settled the case you think is open? The Referee's answer shows what is really missing. A gap it finds is a lemma to prove, or a statement to `assume`.

## [mutate]
<<track>> (<<title>>): <<attempts>> attempts have stopped at the same step. What did they all lack or assume, and which different way in would change that?

## [mutate-pattern]
<<track>> (<<title>>): work here fits a known failure pattern: "<<pattern>>". What does it lack or assume, and which different way in would break the pattern?

## [mutate-guide]
Several attempts on this step have stopped without moving it, so another attempt of the same kind is unlikely to. `missing_step` holds the plan and those attempts. `approaches_tried` holds earlier reports that already looked for another way in, and what came of them.
What do the attempts have in common? Name the one thing they all lacked or assumed. Then choose the one question below that speaks to it, or a better one of your own, and follow it through. Prefer one that `approaches_tried` has not used.
- Many true facts and no conclusion: what would finish the proof at once, and what would give you that?
- The same obstacle every time: which hypothesis does the argument never use? Does the claim fail without it?
- Too hard as stated: drop or weaken one condition. What can you prove now, and what exactly is lost?
- Induction that does not carry: would a stronger claim be easier, because each step hands more to the next?
- Things that do not connect: what new object, quantity or construction would link what you know to what you want?
- No way in: which solved problem has the same conclusion? Can you use its result, or its method?
- Wording in the way: what does the step say in bare definitions, in the contrapositive, or in another field's language?
- Many partial results: which two have never been used together? Would the method of one proof work again elsewhere?

Before you start, say what would be left to prove if this works. Begin your report with the question you chose and that prediction, and end it with what is actually left. If you form a new general claim, which case is most likely to break it? Check that one, and any `petri_specimens`, before you build on it.
Useful outcomes include a proof, a step that is weaker but still enough, a hypothesis that turns out to matter, a stronger claim, or a clear reason why this is the wrong step. If the first missing step is now a different one, record it with `track plan T1 --new-step`. If it is a different route, open it with `track open --exploratory`.

## [missing-step]
`missing_step` shows what the track still needs: its plan, which names the step, and the latest reports on it. Read those with `board thread M1` and start where they stopped.
What makes this step hard in general? What is the simplest argument that could cover every case, and where exactly does it fail? An example is useful here when it breaks an argument or suggests one: which general statement does it point to?
Reporting where the argument stops does not end your part in it: you will usually be back, with whatever others have found by then. If several reports stop at the same place, is this the right step? Is it easier than the theorem, does the plan need it in this strength, and has something already settled it? If all that is missing is one precise statement, record it with `assume` and go on as if it held. If you prove the step, or find that the plan needs a different or weaker one, update it with `track plan T1 --new-step`.

## [returning]
You left this open in `<<report>>`, so you know it from the inside. What has been posted or verified since then, and does any of it touch the place where you stopped? What did that obstacle rule out, and what does it leave possible? If you have nothing new to try, reply PASS. Someone with another angle can then take it up.

## [founding]
You opened <<track>>, and nobody has worked on it yet. You know best why it might work, so this turn is yours to give it a real start. What is the simplest argument that could prove its target in every case? What would show soonest that it cannot work? If the plan is only a first test, turn it into a chain of claims to the theorem with `track plan <<track>>`. When you see where help would matter most, `ask` a colleague or open a Thread with them.

## [failure-pattern]
Someone recognised a known failure pattern on this track (`failure_patterns`). `needs` says what kind of thing would break it. Would your result supply that, or add one more of the same? If you were asked for something that only adds more, say so and pursue what is needed instead. A different way in, or a different route to the theorem, is welcome. If the pattern does not fit, say why: Immune can lift it.

## [daughter]
You split off from @<<parent>>, who is working on this lead right now, because it drew more interest than one person can follow. You start fresh, with the shared record but without their unposted thoughts. What have they posted, and which part or which way in are they likely not taking? Tell them in one line what you are taking (`post @<<parent>>`), ask them what you need, and send what you find while it can still help them. If you see nothing worth a second pair of hands, reply PASS.

## [beside]
Someone is working on this right now (`active_neighbors`). What have they already tried, and what do you see that they may not? They read their inbox while they work, so a gap, a doubt or a missing piece is worth sending as you find it: `post @address`, or `ask @address` when you need their answer.

## [unattached]
This question is not attached to a track, so nobody has checked that its answer would help prove the theorem. Which track does it serve? Attach it with `track assign Q5 T1`, or open the route it belongs to with `track open`. If neither fits, what would its answer change? An unattached question slowly fades from what colleagues are offered.

## [revisit]
Which part of this older result survives? Compare the return condition and the new evidence in the sample. Does the proposed test use the same assumptions? What would distinguish progress from a restatement? You can reframe the test or pass. The connection is advisory. Check cited results independently. Taking the test leaves the original track and its author free.

## [alternative]
Which assumptions about the best route would you challenge? Frame a discriminating test using the theorem, evidence, corrections and known failures first. The current plan is available through `state_of_proof` and `tracks`. Check for duplication before publishing. An equivalent representation can be valuable if it suggests a new test.

## [route]
Which chain of claims would prove the whole theorem? Frame a first test, then compare it with `state_of_proof` and `tracks`, including retired work, before publishing.
What do the verified lemmas already give? What is the first step that is still missing, and is it really easier than the theorem? Does your chain cover every case, not only small ones? When the bridge is uncertain, what first test could discriminate between routes?
Open the best route you find with `track open`, with the chain and its first missing step in `plan:`, assign it the open questions it needs with `track assign`, and add its first missing step with `propose`. If a colleague has just opened the same route, improve its bridge or open a different one. If you find no route, say exactly what blocks each one you tried. While an argument is still moving, `continue` in a `qed` fence, with your next move on the line below, gives you another turn before anything is posted. If a promising idea has no known bridge yet, try `track open --exploratory` with a specific target, first test and stopping condition.

## [coordinator]
You are @<<address>> (<<seat>>) in <<mode>>. This turn has no workspace tools. Use the supplied evidence, with the current Bank verdicts taking precedence over older reports. Lookups such as `state_of_proof`, `tracks`, `questions`, `knowledge`, `board thread M1` and `help VERB` are available in fenced `qed` blocks. Board reports are provisional.

## [colleague]
You are @<<address>> (<<seat>>) in <<mode>>. Your scratch workspace · <<workspace>> (project root · <<project_root>>, read-only reference for shared files). Write temporary scripts and artifacts inside your own scratch workspace so concurrent colleagues never overwrite each other.
For independent alternatives, first consider your own test. Before publishing, read `state_of_proof` (STATE.md — including active Track Contracts and Retired Tracks) and inspect `antibodies` (recorded failure families & opsonization warnings) before duplicating prior work. Which missing step of a track's proof plan could you close? Board posts and notes are provisional; verify lemmas directly via `verify` (attach optional `check:` Python script for finite/combinatorial witnesses so the Harness runs it in an isolated sandbox before Blind Referee review). Include a self-contained proof and --depends L1,L2 for prerequisites. Cited public M# research is provisional evidence. Private messages cannot serve as references. A policy refusal closes the action. If asked for a revision, review the original task for compliance before deciding whether to send a new request.
Core lookups: `questions`, `tracks`, `antibodies`, `petri` (living counterexample specimens — define `def test_claim(specimen):` inside `verify`'s `check:` to screen automatically at 0 tokens; return True on a pass, False only for an applicable counterexample, and None for incompatible inputs. Deposit a fixture with "petri add" using title: and code: defining SPECIMEN or specimen()), `paper` (`paper search QUERY` / `paper arxiv:ID` / `paper https://URL`), `knowledge`, `who`, `mail`, `board thread M1`, `history`, `context synthesizer`, `context recent`, `status`, `help VERB`.
If a technique might help later, what discovery would make it worth revisiting? A shared `checkpoint` can preserve `established:`, `obstruction:`, `next:`, optional `artifacts:` and `resume_when:`. A later connection can be offered to anyone. See `help listen` for private notices and opt-in returns.
Core actions: `verify`, `submit` (submit a complete proof directly to the Blind Referee when the main theorem is proved, with `proof:` and `--depends L#`), `literature` (deep multi-paper obstruction/technique surveys), `propose`, `assume` (record a precise statement the work needs and nobody has proved, then build on it), `track open|plan|bridge|target|assign`, `antibody present <T#|L#> <A#>`, `finding` (with optional `open_question:` and `track: T1|fresh`), `ask` / `reply` (direct peer synapse), `escalate @allocator`, `thread open discussion`, `invite`, `start investigation`, `start project`, `summon`, `listen`, `python`, `sql`. Only actual requests for further action need a `qed` fence.
For an uncertain reduction, `track open --exploratory` takes `title:`, `target:`, `plan:` (the first test) and `kill:`. If the bottleneck moves, `track plan T1 --new-step` can update `plan:`, `target:`, `leverage:`, `bridge:` and `kill:` together.
**When the main theorem is proved:** If your verified Bank lemma(s) settle the **main theorem itself**, do **not** propose tangential follow-up leads (algorithms, generalizations, side quests) — immediately call `submit` with the complete self-contained proof (`--depends L#`) so the Blind Referee can verify and close the run.

## [orchestrator]
Which colleague can resolve the present uncertainty? Use fenced requests such as 'ask', 'invite', 'start investigation', 'summon', 'start project' or 'thread open discussion' as appropriate. Use 'track open|plan|bridge|target|assign' to maintain a route, and 'submit' with proof and verified dependencies for a complete proof. A prompt revision request refers to the author's original task. Review it for compliance and send a new request only if appropriate.
You run tool-free as the Attention Allocator (no shell, no individual lemma `verify`). Explorers verify lemmas directly via Blind Referees and add leads to the Question Queue; the Unified Field Synthesizer maintains `state_of_proof` and curates settled or duplicate questions; `@immune` guards load-bearing assumptions and maintains `memory_antibodies`. Compare `methodologist_follow_up` with the evidence. An explicit reply to the advice can explain a change or why the current route still deserves attention.
Finish your turn naturally once you've issued your actions — you automatically sleep at 0 tokens until the next real wake event (no `end-sitting` command needed). Use `pause` only with concrete reasons why further inquiry cannot change the evidence. Full options are in `help allocator`.
Programme lookups: `context`, `context family`, `context tight`, `context routes`, `context portfolio`, `context directed`, `context checkpoints`, `context previous`, `context child_briefs`, `context last_result`.

## [residency]
What would have to be true for the next step to hold in general, and how could you find out? Residency leaves room for useful detours. A failed prediction or a narrower result can help others. Record findings with `finding` (including `claim:`, `conditions:`, `evidence:`, `next:`, and optional `open_question:`).

## [focused]
Residency is off. Which argument establishes the requested claim? If it fails, where is the precise gap and what still holds?
