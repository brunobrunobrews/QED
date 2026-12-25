# ADR 0005 · Track Contracts and Anti-Fixation Gates in Hybrid

Status: accepted, 20 December 2026 (refines [ADR 0001](0001-harness-powers.md))

## Context

Long Hybrid runs (such as the 728-action Four Color Theorem run) exposed a structural
failure mode documented across multi-agent research harnesses: **local lemma
accumulation** (Goodharting the local Referee). Researchers readily isolated small
sub-models, proved dozens of locally true Bank lemmas, and generated endless narrow
follow-up questions—even after the reduction connecting that sub-model back to the main
theorem was untested or refuted (e.g., `M589` refuting face-refinement reduction to
`L188` only after dozens of turns inside the sub-model).

Soft prose reminders in prompts decay over long runs, while purely mechanical
re-ranking by code would violate ADR 0001's principle that agents choose mathematical
direction.

## Decision

Introduce lightweight, structured **Track Contracts** (`code/store/tracks.py`, `T1`,
`T2`, …) with split role ownership and a **Hybrid enforcement gate**:

1. **Contract fields:** Every proof strategy track declares `title`, `target`
   (sub-theorem `A`), `bridge` (exact reduction `A ⇒ Main Theorem`), `bridge_status`
   (`untested | plausible | verified | refuted`), `kill_condition`, `phase`
   (`probe | deepen | frozen | retired`), deterministic cycle budgets (default
   `probe=3`, `deepen=8`), and `stall_count` (default max `2`).
2. **Split ownership:**
   - **Orchestrator** opens tracks in `probe` (`track open`) and issues lifecycle
     verdicts (`track verdict T1 promote|refine|pivot|retire`) or repairs refuted
     bridges (`track bridge T1` with `bridge:`).
   - **Teacher** audits `bridge_status` (`track bridge T1 plausible|verified|refuted`)
     with cited `L`/`M`-IDs and assigns questions (`track assign Q… T…`) during normal
     `STATE.md` curation.
   - **Methodologist** audits systemic fixation from zero-token `telemetry.tracks`
     without double-waking alongside Orchestrator checkpoints.
3. **Hybrid gate (pauses auto-sampling, preserves Orchestrator authority):**
   - Marking `bridge_status = refuted` auto-freezes the track (`phase = frozen`) and
     wakes the Orchestrator.
   - Hitting a track's `probe` or `deepen` investigation budget pauses background peer
     sampling (`initiative.offer`) on questions belonging to that track and wakes the
     Orchestrator once per cycle.
   - Promotion `probe → deepen` requires `bridge_status` in `plausible | verified`.
   - Renewing `deepen` via `refine` without new Teacher bridge progress increments
     `stall_count`; at `stall_count >= 2`, `refine` is rejected, forcing `pivot` or
     `retire` (preventing infinite rubber-stamped renewals).
   - Truly untagged questions remain eligible for horizontal peer exploration, and the
     Orchestrator can still explicitly dispatch bridge-repair or override investigations.
4. **Graveyard memory:** Retired and pivoted tracks stay rendered at the top of
   `STATE.md` and in the Research Map UI so fresh agent instances do not resurrect dead
   approaches under minor rewordings.

## Consequences

- Background peer sampling can no longer silently sink dozens of turns into a track
  whose bridge is broken or unreviewed.
- All mathematical decisions (what bridge to propose, whether evidence verifies or
  refutes a bridge, whether to promote/pivot/retire) remain strictly with agents,
  preserving ADR 0001 while giving the Harness a deterministic anti-fixation backstop.

## Amendment, 21 December 2026: the missing step pulls

The gate above lowered a track's sampling when it stalled or reached a checkpoint, and a
question left the draw after two attempts. Easy follow-ups replaced themselves while hard
steps faded, so the Grötzsch and Four Color runs drifted into particular examples.

- Stalls and checkpoints no longer lower sampling. A refuted bridge still does.
- Each live track's first missing step, and the search for a route to the theorem, are
  standing leads. Nothing said about them removes them. Only a changed plan or a fallen
  track does.
- A step's pull rises with investigations finished beside it and eases when someone works
  on it. The offer states the count as a fact. It gives no instruction and judges no one.
- The Harness counts and weighs. Agents still choose what to take, and write the plan.
- The Orchestrator's own assignments follow the same facts. They can name the missing step,
  and their reports reach the next colleague on it.
- Progress is measured by the missing step, bridge or target changing, not by which lead a report
  was filed under. Attempts on an unchanged plan weaken the step's pull and strengthen the
  search for another route; a plan whose author says the step is a different one
  restores it. Adding results to a plan does not.
- Immune treats a first failed attempt at the step as healthy, and more than three lemmas
  on an unchanged plan as drift.

## Amendment, 22 December 2026: staying with a problem

In the Grötzsch run, five different agents each made one short attempt at the same
missing step and met the same obstacle. The draw excluded anyone who had already worked
on a lead. A second colleague could not join them either, because joining needs a scent
that rises with replies on a thread, and a missing step has no thread.

- An agent goes back to the lead it left open, and tires of it visit by visit. `PASS`
  ends the stay. This replaces `continue`.
- Only a different missing step refreshes everyone at once. Lemmas do not, because whoever
  proved the smallest ones would then hold the step longest.
- An ordinary draw bars nobody. Fresh agents are likelier, tiredness fades with the same
  half-life as scent, and a newcomer becomes likelier as the group tires.
- Reports that leave a step open count as its thread, so a fresh report can draw a
  colleague in beside the one already there. Nobody is obliged to answer.

## Amendment, 22 December 2026: no allowance

The budgets in point 1 (`probe=3`, `deepen=8`) outlived the gate they served. In the
Grötzsch run the only track showed "33/3". The Methodologist called it far over budget and
asked for a target with a fixed endpoint, so work on a step about every graph turned to
graphs with exactly seven inner vertices.

- Tracks have no allowance, and reaching a number wakes nobody.
- The Methodologist sees the attempts on the missing step and the work done beside it, as
  plain facts. It asks what each attempt learned, not how many there were.
- Tiredness, return visits and `--new-step` already decide who works on a step and when it
  counts as moved.
- Two verified lemmas that contradict each other mislead whoever reads the record. The
  Synthesizer, which reads all of it, can send both back to the Referees
  (`verify L5 --against L9`) without holding up its brief.

## Amendment, 23 December 2026: circling

In a later Grötzsch run a track restated its own funding gap for an hour. Every sentence was
true. The Orchestrator had assigned most of that work, so the step still read "no attempts":
nobody tired, no stronger statement was invited, and Immune lay dormant beside a score that
only climbed.

- An attempt counts whoever assigned it. A question the Orchestrator asks about a track tires
  its missing step like a lead someone picked up. An investigation it starts still says so with
  `--missing-step`.
- Circling is Immune's to judge. When three attempts have finished since it last looked and
  the step has not moved, dormancy ends. It asks what each one ruled out. If they only say the
  gap again, it names the kind of new fact the step needs and tags the track with it. The
  Synthesizer writes that into the plan.
- A new true restriction on what a counterexample looks like is not progress by itself. That
  pattern is now a fourth inherited antibody, and Immune asks how much less is left to prove.
- A hard step can take many attempts. Immune can answer that a track is closing in, and the
  count starts again. This replaces "reaching a number wakes nobody" for Immune only.
- A probe answers for the work before it. While a target is dormant, its danger counts only
  what has started since.
- Bridges get judged. In that run nobody ever judged one: Immune's assignment said that no
  command was needed, its only exit for a sound bridge asked for a finite sweep, and a visit
  without a verdict still counted as a probe. Now a verdict is what answers the visit, reading
  one step of logic is enough, and a visit that leaves a target unjudged is asked about it
  once, with its report kept. The Synthesizer also sees `untested_bridges` whenever it reads.
  A track that states no bridge yet shows "none yet".
- A refused filing command never holds back or loses a finished report. The author hears of it
  next time.
- Silence is not a dead call. Codex and Claude Code took five silent minutes for a lost
  connection and threw the thought away, so longer thoughts never finished. QED lifts those
  limits. `call_timeout_seconds` is the one that remains.

## Amendment, 23 December 2026: more than one way in

The Pólya reflex offered a single cure, a stronger inductive statement. That helps when
induction will not carry, and rarely otherwise. Its examples also gave away the proof of a
theorem under test.

- The lead now asks what the failed attempts have in common. Eight field-neutral questions
  from *How to Solve It* follow, and the colleague chooses one or brings another. The code
  neither picks nor rotates them, and they carry no worked examples.
- Trying special cases is not among them. A case is asked for only where it is most likely
  to break a new claim, because studying examples is a fixation of its own.
- The colleague predicts what would be left to prove. The next one sees earlier ways in and
  their results. Nothing parses the choice.
- Looking for another way in does not tire the step. It does count for Immune's circling
  check, which would otherwise miss a track that circles by changing its approach.
- That check looks for Pólya's signs of progress. "Simpler" is left out, since a model can
  claim it of anything.

## Amendment, 23 December 2026: naming a pattern has to change something

The same run was continued with circling checks in place. Immune named the circle, and four of
four researchers still ended up on that track. The tag it left was the one for weak seams, which
calls people in. A colleague meanwhile found a stronger claim that would prove the theorem,
opened a track for it, and was assigned back to the old one two minutes later. A third track was
frozen because its target contradicted a lemma about the minimal counterexample.

- **One response for every inherited pattern.** A match redirects work at once, like innate
  immunity: tags on that track stop calling people to the same spot, its step and side questions
  tire as after at least three attempts, and the search for another way in gets the pull. Immune
  then confirms the match or lifts it, and its judgment stands until the step or target changes.
  Nobody is refused work there.
- **Circling is the fifth pattern**, not a mechanism of its own. The code never matches one. It
  only counts attempts, and those now raise danger itself. The separate wake trigger is gone.
- **Weak seams keep their tag.** There, more people are what is wanted.
- **A new branch keeps its founder** for one investigation, ahead of new assignments, or calls a
  colleague if the founder is busy. It needs a stated bridge. Afterwards its scent decides. The
  assignments wait and are not refused, and the Orchestrator now sees who is on each track.
- **Researchers divide.** Scent used to matter only when a slot was free and someone was idle,
  so a strong one could not bring anybody. It now acts on whoever is already there. The chance
  of dividing, `s / (1 + s)`, falls as the scent fades or others arrive. No agent is added
  beyond the run's limit: a daughter takes the next slot from weaker work.
- **A clash with the counterexample is the goal.** Such a target is refuted only by something
  that exists, or by an argument that does not assume a counterexample.
- Numbers chosen here: fresh scent of 1 with the usual 30-minute half-life, and one third of the
  danger threshold per attempt. The other values already existed.

## Amendment, 23 December 2026: new words are not a new step

Later that day the patterns were matched on the circling track three times and erased twice within
an hour, each time by a colleague who reworded the step. The rewording also wiped 19 attempts and
everyone's tiredness, and made Immune count all 50 turns ever spent there as unseen (danger 38 out
of 2). One of the new targets was the theorem in other words. Two causes lay under this. Everything
learned about a step hung on its wording, and whoever wrote the plan declared it new. And two
thirds or more of a stuck step's scent came from the messages about being stuck on it.

- **A reworded step is a descendant.** It inherits the attempts, tiredness and matched patterns.
  They keep their full weight at the moment of rewording and fade from there, so rewording again
  gains nothing. The count of attempts stays visible.
- **The author proposes, Immune recognises.** `antibody pass T#` with `moved:` says what no longer
  has to be proved, and ends the memory. A first plan needs no judge, since it names the step.
- **One question for all five patterns:** granting everything found since the last look, how much
  less is left to prove? A target as hard as the theorem restates it, whatever leverage it lists.
- **Danger is work Immune has not seen.** Its last look survives a rewording. A reworded step that
  still remembers three attempts, or a match, reaches the threshold once and no more.
- **Failure calls elsewhere.** The first report that stops at a step is news and calls a colleague.
  Each further one calls less to the step and more to another way in. Replies still pull in full,
  because they bring ideas. This replaces the redirected tags of the previous amendment, and a tired
  step no longer has the scent that makes researchers divide.
- A PASS still keeps someone away from the wording they passed on. After a rewording it only tires.
- No new numbers: the half-life of 30 minutes and the three attempts already existed.
- **Cost:** a step that did move stays tired until Immune looks, or until the memory fades.

## Amendment, 23 December 2026: nothing ends on one voice or one number

An audit found several places where a single opinion, a fixed count or a passing file error decided
something for good. The Orchestrator above is now called the Attention Allocator.

- **One opinion does not freeze a route.** `track target T# refuted` is a claim. A blind Referee checks
  the counterexample, and the track stays open until it is confirmed. A refuted bridge still freezes
  at once: that verdict is about an argument, and anyone can repair it.
- **Help is heard.** A question, or a word about a step that is still open, calls people even when it
  cites a verified lemma. Only an answer resting on that lemma stays quiet.
- **Everything recovers.** Weak-spot tags fade like any scent and end when the step really moves. A lead
  tires with its attempts instead of leaving after two. A seat that kept failing rests, then tries again.
- **A real step wakes the lead, not a pile of lemmas.** The wake after every five lemmas is gone. Immune
  finding less left to prove takes its place, and also counts as progress when a cycle is renewed.
- **News stays news.** What arrives while the Field Synthesizer writes is still unread afterwards, and
  its own edits never are. A question raised in a track's report stays with that track.
- **A busy file is not an empty one.** Reading it as empty once could let a new track take an existing
  number and overwrite it. It now fails, and the turn is tried again.
- One number chosen here: a tag stops calling below 5% of its strength, about two hours after it was
  set. Every other wait uses the existing half-life of 30 minutes.
- **Side lemmas are remembered like attempts.** Rewording a step used to reset the count that decides when
  the Field Synthesizer wakes. The count now fades from the rewording on, and clears when the step really
  moves. Counting only confirmed moves was the alternative. It saved as many wakes on run 7's timeline (17
  instead of 21), but would underrate real news for as long as Immune had not confirmed the move.
- **One track, one route.** On run 7 a second way to the theorem was written into the plan of an older route.
  The two shared one pull, one count of attempts and one failure pattern, and soon nobody worked on the
  newer one. A plan now holds one chain, and a second chain gets its own `track open`. The new track calls a
  colleague like any other branch. A plan that names two first missing steps is marked `two_routes` for
  whoever reads it. Only the wording is checked: a colleague decides whether the routes really differ, and
  nothing is split or refused by itself.
- **A rewrite leaves the fuller plan in view.** On run 7 the Synthesizer wrote the chains, and the Attention
  Allocator rewrote 21 of the 55 plans, each time as a list of next tests without a missing step. Explorers called
  to "the first missing step" found none, and the newer route was dropped without anyone deciding so. If a new plan
  names fewer first missing steps than the old one, the old one now stays beside it as `fuller_plan`. It goes when
  the steps are back in a plan, when a new track has been opened for the extra route, or when `why:` says what
  closed it. Nothing is refused. Listing the lemmas a rewrite no longer cites was tried on run 7's history and
  dropped: it named about 40 by the end. **Limit:** only the words "first missing" are counted, so swapping
  one route for another goes unnoticed.
- **The opening ends when there is something to join.** Self-started work used to wait until every opening
  Explorer had finished. With no limit on long thoughts, one opener left three of run 8's four places empty
  for over 20 minutes while two tracks waited. The wait now ends with the first live track.
- **One route, one track.** On run 8 the same route was opened twice in two minutes. The Attention Allocator
  and the Field Synthesizer agreed to merge them, but no command could, and the refusal was only shown after
  scheduled visits, not after a turn a colleague had asked for. `track close T4 duplicate T3` now does it for either
  organ, and the Synthesizer sees the refusals of its last turn, whatever that turn was. The attempts made on the closed track
  stay on it and are not added to the other's count.
- **A clear decision counts however it is laid out.** On run 8 Immune explained how a new track's target gives the
  theorem, and was refused because the text was not in the `bridge:` field. The visit a new branch is sure to get waits for a bridge, so
  nobody worked there for two hours. An explanation with `plausible`, or with no status, now becomes the bridge of
  a track that has none. `verified` still needs a stated `bridge:`, and a remark never replaces an existing one. A reason written beside a
  track command is read like one below it, and references in brackets are kept: they used to be dropped.
- **Ruled out is half the proof.** On run 8 a track wanted to force something that a counterexample cannot
  contain. The Field Synthesizer settled its question for that reason, and the Attention Allocator tried to retire
  it. Both are now told what Immune already was: the two halves together prove the theorem.
- **What one track settles, all of them know.** Also on run 8, a track working in the dual had ruled out a case
  while another kept sending people to it. The Field Synthesizer now asks what one track has settled that another
  still treats as unknown, and the Attention Allocator asks it before inviting anyone. These are questions, not checks: **the
  code does not notice a missed connection.**
- **Going back is a choice, not a queue.** On run 8, 28 of 42 assignments went to someone returning to their own
  line, 11 to a colleague split off from it, and one came from the draw. The return was decided before anything
  else was looked at, so two stuck tracks kept every place and a new one lived on a single assignment. An Explorer
  still goes back for certain, unless another track calls louder. The return is then as likely as its own call is
  strong beside that one: half as strong, half as likely.
- **Company shares the call.** A track's pull is divided among whoever is already there, plus the newcomer. A
  crowded track leaves room for a neglected one, in the draw and in the choice to return.
- **Looking for another way in tires too.** It was the only work that never did, and a stuck track's search pulled
  harder with every failure. It now tires like any other lead and recovers by half every 30 minutes. Editing the
  plan does not refresh it. This replaces only the claim above that the search holds people without end: it still
  does not tire the step. **Cost:** a hard track gets fewer visits in a row, even when it is the most promising one.
- **A case left out has to be somebody's question.** Immune noticed that a target covered only part of the theorem
  and wrote it in a tag that nobody took up. It is now asked to state the bridge together with the missing cases and to
  `propose` them as a question. No code checks this.
- No new numbers: the 30-minute half-life and the three attempts already existed.
- **A lesson falls with its refutation.** Immune often learns a pattern in the visit in which it calls a target
  false. If the Referee does not confirm the counterexample, that pattern is forgotten too. It stays on
  disk, and learning it again from something that holds brings it back.
- **Each counterexample gets its own answer.** A second one used to replace the first, whose check was then
  ignored even when it was right.
- **The Field Synthesizer always sees the field.** It has no tools, and when a colleague asked it something it
  had neither the Bank nor the plans. It now gets them on every turn. **Cost:** such a reply reads about as
  much as a regular digest.

## Amendment, 23 December 2026: what the work only assumes

By the evening run 8 had verified lemmas on several tracks that appear to prove the theorem, except for one published
bound that its Explorers remembered but, being offline, could not cite. One of them saw this at 15:58, and others found
it again for hours. No two of them worked on it together, nobody gave it a project, `what-if` was never used, and nobody
wrote the whole argument out. Three questions on two tracks asked for the same bound in different words, so each got a
share of the pull. The Field Synthesizer tried to mark one as waiting for the bound and was refused, because the Bank
had no entry for it. A needed but unproved statement had nowhere to live.

- **It gets a Bank entry.** `assume --track T1` with `statement:` records it as assumed, and it stays unverified. Plans,
  questions (`disposition Q5 blocked L7`) and results all point to that one entry. The theorem's own text is refused; a
  reworded theorem is left to Immune, which can probe an assumed statement like any unproved claim.
- **Its pull adds up.** `assumed/L7` is a standing lead on the strongest live track that needs it. It pulls harder with
  every track, question and checked result that rests on it, so a throng can form there. That
  also counts when the draw chooses between tracks and when an Explorer decides whether to go back. It tires by its own attempts,
  and those do not count against the track's own step.
- **Work goes on as if it held.** `verify --depends L7` has a step checked as an implication, "Assume L7. Then ...",
  which is true whatever becomes of L7. The Referee is never given an assumed statement as a fact. `what-if L7` lists
  what follows.
- **The pieces get put together.** `verify --theorem --depends L3,L7` has a proof of the whole theorem checked with its
  gaps stated as assumptions. If one statement is all that a standing proof needs, it pulls as hard as a step can.
- **Size decides, not the code.** Colleagues on such a statement are told that it can have a project of its own. Nothing starts one for them.
  Since 24 December a tiring statement also asks for one (see the last update).
- **It ends cleanly.** `verify L7` with `proof:` proves it for everyone who waits. If it is refuted, or dropped with
  `assume withdraw L7`, the questions waiting for it open again. When everything a whole proof assumed is verified, the
  lead says it is ready for `submit`, which still accepts verified support only.
- **A better draft replaces a failed one.** An inconclusive claim used to keep the prerequisites of its first proof, and a
  later proof that used other lemmas was turned away.
- **Limits:** the code does not notice that two wordings mean the same. That is left to the colleagues and the Field
  Synthesizer. No new numbers: the pull reuses those of a missing step.

## Amendment, 23 December 2026: the whole proof stands on checks, not on somebody noticing

The first version of the change above began only if a colleague typed `assume`, and comparing tracks was a sentence in
a prompt. The track contracts already said how each target gives the theorem, but `verified` was one colleague's word.

- **A bridge is a proof with one gap.** Each stated bridge of a live track is checked once by a blind Referee: suppose
  the target is achieved, does the theorem follow? Only that makes it `verified`. A colleague who says so gets
  `plausible` and a check of the argument. A gap leaves the track working, with the reason in its bridge note. New words for target or
  bridge need a new check. This replaces the rule that one reading could verify a bridge. One reading can still refute
  a bridge, unless a Referee has confirmed it.
- **The Referee says what a result only assumes.** When a claim holds "provided every graph of this kind ...", the reply
  lists that statement and the Harness records it as assumed. It is the same reading, with no extra call.
- **What is missing is read off the checked results.** `STATE.md` starts with what each whole proof still needs: an
  assumed statement or a track's target. If one assumed statement was derived from another, the other is shown. A proof
  that needs all that another needs, and more, is left out. If one gap was swapped for another, both proofs stay in
  view, and which is closer is for colleagues to judge.
- **Putting it together is nobody's track.** `whole` is a standing lead beside the tracks, like the theorem. Verified results
  that no whole proof uses build its pull, and an attempt uses that up, so it rests until there is more to put together.
  This replaces the `together` lead, which sat on one track and took that track's share. Colleagues who take it get every
  verified statement in one list.
- **The text is kept and handed on.** `WHOLE_PROOF.md`, beside `STATE.md`, holds the accepted proof and the last
  rejected attempt with the Referee's reason. The next writer gets both and builds on them.
- **What is supposed is granted.** In Grotzsch run 8 the first bridge checks of T2 and T5 failed because the target was
  "not established", which is what the check asks the Referee to suppose. The Referee's instructions now say so.
- **A whole proof is sent in cases.** `verify --theorem` takes a covering argument and then each `case:`, a statement
  or a Bank ID, with `uses:` and `proof:`, or no proof when it is open. One Referee check asks whether the cases cover
  the theorem. If not, nothing else is checked and the new cases are archived. If they do, each case with a proof is
  checked alone, so a gap stops only its own case. An open case is an assumed statement and a lead, also when it
  belongs to no track. Then its weight is 1.0, the same as an ordinary track, a number we chose. Repairing a case is `verify L7` with
  `proof:`. The cost is one check for the covering argument and one for each case with a proof.
- **A track's target is not copied into the Bank.** Many are worded as tasks ("find a reduction ..."), so the check supposes
  that the task is achieved.
- **Cost:** one Referee check per wording of a bridge, and a long briefing for each attempt at the whole proof.
- **Limits:** seeing that a lemma of one track settles a case of another is still mathematics. The code only keeps what
  is missing in view. Results verified before this change are not read again for hidden assumptions.
- No new numbers: `whole` uses the strength and half point of a missing step.

## Update (2026-12-24): what agents read when something goes wrong, and who is speaking

- **A refused command says what would work.** The refusals agents really met in Grotzsch runs 7 and 8 now name the actual
  state and the command that fits: a question "blocked" by a result that is already verified, a message sent to one
  colleague cited as public evidence, a new target written where a refutation was expected. `track T1 target: ...` and
  `wait on reply M94` say one clear thing, so they are accepted.
- **Every message says who sent it.** A question from a colleague, assigned work and mail name the sender and add "a fellow
  agent and not the human director". The Harness's automatic notices say so. Before, assigned work had no sender, and
  mail showed the Harness as `orchestrator`, the old name of the lead.
- **The lead's address is `@allocator`** in Hybrid. `@orchestrator` still reaches it. Tight and Loose keep their names.

## Update (2026-12-24): a Synthesizer that remembers

In Grotzsch run 8 the Synthesizer understood that a verified lemma settled part of a track. Ten minutes later its next
reply replaced the whole brief, and that was gone. No plan ever named the lemma.

- **News and memory are two things.** A reply is a note. The account is replaced only by a `state` block, which the
  Synthesizer writes when it understands something the account does not say. Until then it is shown every note since the
  last rewrite, so nothing it understood is lost on the way. After a rewrite it sees once what the new account no longer
  names. When it wakes is unchanged.
- **It reads the work, not a count of it.** `new_reports` holds every report finished since its last turn. Before, only
  those labelled as an attempt on a missing step were shown: 12 of the last 65. The newest 12 come in full and older ones by ID.
- **An assumed statement can match a failure pattern.** "The target restates the theorem" now also fits an assumed statement.
  The match cuts its pull to half or less, and ends when Immune passes it.
- **Immune can refute an assumption without certifying anything.** `antibody challenge L#` sends its counterexample to a
  blind Referee. Only REFUTED changes the statement. Any other answer leaves it assumed, with the Referee's reason.
- **Assumptions that clash prove nothing.** Two whole proofs in run 8 were accepted because their cases contradicted each
  other ("G is of this kind", "G is not"), and anything follows from a contradiction. The Referee had noticed it. Now it
  asks whether the assumptions could all be true if the conclusion is, and answers INSUFFICIENT if not. A proof by
  contradiction about smallest counterexamples passes this test. Authors are told that a case is a claim, not a condition.

## Update (2026-12-24): a hole that tires everyone grows a project of its own

In Grotzsch run 8 much of the work rested on L185. The attempts on it stopped, its pull faded as designed, and colleagues
went elsewhere. The wording that a statement can have its own project was in view for an hour, and nobody started one.

- **Tiredness changes the pull, it does not remove it.** A failed attempt says that one more lone try is worth less, not
  that the statement matters less. What the lead `assumed/L#` loses through attempts, the lead `bud/L#` gains: with `n` stopped
  attempts one keeps `3/(3+n)` of the demand and the other gets `n/(n+3)`. The bud shows from three stopped attempts on.
  It goes to one colleague, who starts a project, tries something weaker, or says why neither fits. The code starts none.
- **A statement that restates the theorem grows no bud.** Once Immune matches it to a failure pattern, a project would only move the
  whole problem elsewhere.
- **It takes what is known and brings the answer home.** `start project L7` gives the child the exact statement, the related verified
  lemmas, the last attempts and the last rejected proof. Its proof comes back as a check of L7 by a blind Referee here. So does a
  counterexample, sent with `report` and `witness:`. If the child stops with neither, its report stays beside L7.
- **The parent moves on.** While the child works, L7 and its bud call nobody here, and the work goes on as if L7 held. If the parent
  settles L7 first, the child stops. If the child gives up, the pull returns.
- **One field for each theorem.** A child used to read and write its parent's tracks, `STATE.md`, reading signals, Immune state and
  Petri dish. Its agents were told that the parent's bridge "proves the theorem", though their theorem was another one and their
  Bank had no such lemma. Every project now has its own. Results, colleagues and the Connector are still shared by the family.
- **Cost:** a Hybrid child has its own Synthesizer and Immune, within the family's limit on agents at once. One more Referee check
  when the answer comes home.
- **Limits:** one project per exact statement, also if it failed to start. A weaker statement can have its own. Projects start only
  while the Harness viewer runs the parent. No new numbers: three attempts is the half point of a missing step.
