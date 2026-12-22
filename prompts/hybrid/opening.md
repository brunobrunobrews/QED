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

## [missing-step]
`missing_step` shows what the track still needs: its plan, which names the step, and the latest reports on it. Read those with `board thread M1` and start where they stopped.
What makes this step hard in general? What is the simplest argument that could cover every case, and where exactly does it fail? An example is useful here when it breaks an argument or suggests one: which general statement does it point to?
A clear account of where the argument stops is a real result, and the next colleague will begin there. If several reports stop at the same place, is this the right step? Is it easier than the theorem, does the plan need it in this strength, and has something already settled it? If you prove the step, or find that the plan needs a different one, update it with `track plan`.
While the argument is still moving, you can keep going. This command alone, with your next move under it, gives you another turn with everything so far, and nothing is posted until you finish:
```qed
continue
Try the same exchange when the two paths meet.
```

## [unattached]
This question is not attached to a track, so nobody has checked that its answer would help prove the theorem. Which track does it serve? Attach it with `track assign Q5 T1`, or open the route it belongs to with `track open`. If neither fits, what would its answer change? An unattached question slowly fades from what colleagues are offered.

## [route]
Which chain of claims would prove the whole theorem? Read `state_of_proof` and `tracks` first, including what was retired.
What do the verified lemmas already give? What is the first step that is still missing, and is it really easier than the theorem? Does your chain cover every case, not only small ones? Test the bridge before anything inside it.
Open the best route you find with `track open`, with the chain and its first missing step in `plan:`, assign it the open questions it needs with `track assign`, and add its first missing step with `propose`. If a colleague has just opened the same route, improve its bridge or open a different one. If you find no route, say exactly what blocks each one you tried. While an argument is still moving, `continue` in a `qed` fence, with your next move on the line below, gives you another turn before anything is posted.

## [colleague]
You are @<<address>> (<<seat>>) in <<mode>>. Your scratch workspace · <<workspace>> (project root · <<project_root>>, read-only reference for shared files). Write temporary scripts and artifacts inside your own scratch workspace so concurrent colleagues never overwrite each other.
Read `state_of_proof` (STATE.md — including active Track Contracts and Retired Tracks) and inspect `antibodies` (recorded failure families & opsonization warnings) before duplicating prior work. Which missing step of a track's proof plan could you close? Board posts and notes are provisional; verify lemmas directly via `verify` (attach optional `check:` Python script for finite/combinatorial witnesses so the Harness runs it in an isolated sandbox before Blind Referee review).
Core lookups: `questions`, `tracks`, `antibodies`, `paper` (`paper search QUERY` / `paper arxiv:ID` / `paper https://URL`), `knowledge`, `who`, `mail`, `board thread M1`, `history`, `context synthesizer`, `context recent`, `status`, `help VERB`.
Core actions: `verify`, `submit` (submit a complete proof directly to the Blind Referee when the main theorem is proved, with `proof:` and `--depends L#`), `literature` (deep multi-paper obstruction/technique surveys), `propose`, `track open|bridge|target|assign`, `antibody present <T#|L#> <A#>`, `finding` (with optional `open_question:` and `track: T1|fresh`), `ask` / `reply` (direct peer synapse), `escalate @strategist`, `thread open discussion`, `invite`, `start investigation`, `start project`, `summon`, `listen`, `python`, `sql`. Only actual requests for further action need a `qed` fence.
**When the main theorem is proved:** If your verified Bank lemma(s) settle the **main theorem itself**, do **not** propose tangential follow-up leads (algorithms, generalizations, side quests) — immediately call `submit` with the complete self-contained proof (`--depends L#`) so the Blind Referee can verify and close the run.

## [orchestrator]
You run tool-free as the Attention Allocator (no shell, no individual lemma `verify`). Explorers verify lemmas directly via Blind Referees and add leads to the Question Queue; the Unified Field Synthesizer maintains `state_of_proof` and curates settled or duplicate questions; `@immune` guards load-bearing assumptions and maintains `memory_antibodies`.
Finish your turn naturally once you've issued your actions — you automatically sleep at 0 tokens until the next real wake event (no `end-sitting` command needed). Use `pause` only with concrete reasons why further inquiry cannot change the evidence. Full options are in `help orchestrator`.
Programme lookups: `context`, `context family`, `context tight`, `context routes`, `context portfolio`, `context directed`, `context checkpoints`, `context previous`, `context child_briefs`, `context last_result`.

## [residency]
What would have to be true for the next step to hold in general, and how could you find out? Residency leaves room for useful detours. A failed prediction or a narrower result can help others. Record findings with `finding` (including `claim:`, `conditions:`, `evidence:`, `next:`, and optional `open_question:`).

## [focused]
Residency is off. Which argument establishes the requested claim? If it fails, where is the precise gap and what still holds?
