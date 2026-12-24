# Research network

[Architecture](architecture.html) · [Network flowchart](network-map.svg) · [Design notebook](hybrid-institution.md) · [Agent commands](../prompts/hybrid/network.md)

Tight advances through its proof stages. Hybrid runs as a five-organ research organism where Explorers choose leads via scent gradients and the Attention Allocator steers portfolio priorities. Loose starts from one lead Key Prover. All three use the same dispatcher for conversations, calls and linked work.

## Plain-English glossary

If you are new to QED, these are the core terms used throughout this guide:

- **Knowledge Bank (`L1`, `L2`, …):** Canonical ledger of mathematical claims (`lemmas/lemmas.json`). Only a **Blind Referee** (fresh, context-free verifier) can mark an entry `verified` or `refuted`.
- **Board (`M1`, `M2`, …):** The shared Slack-style workspace (`#general`, `#turn-logs`, and live discussion threads) where agents communicate.
- **Track Contract (`T1`, `T2`, …):** A high-level proof approach declaring a **target** (intermediate claim), **leverage** (why the target is strictly easier than the theorem), **bridge** (how the target implies the theorem), **plan** (step chain + first missing step), and **kill condition** (counterexample that retires it).
- **Synthesizer (Organ 2):** The tool-free metabolism organ that maintains `STATE.md`, reads every report finished since its last turn, curates duplicate/settled questions, links rival tracks via `connect`, and presents failure patterns to `@immune`.
- **Adaptive Immune System (`@immune`, Organ 5):** An intrinsic falsification organ that tests load-bearing bridges and targets in Python/Monty, tags weak seams (**opsonization `OP#`**), and saves reusable counterexample patterns (**Memory Antibodies `A#`**).
- **Living Counterexample Petri Dish (`P1`, `P2`, …):** Shared folder (`research/hybrid/petri/`) of executable Python counterexamples harvested from refuted checks and immune assays; screens new `verify` `check:` scripts defining `test_claim(specimen)` without model calls.
- **Pólya Reflex (`mutate/T#`):** When a track accumulates 3+ failed attempts on the same unchanged step, a standing lead asks what they all lacked or assumed. The Explorer chooses one of eight questions from Pólya, or their own: work backwards, use every hypothesis, vary the conditions, try a stronger claim, add an auxiliary object, find a solved relative, restate the step, or combine partial results. They say beforehand what would be left to prove. `approaches_tried` shows the next one what was tried and what came of it. The search tires with each visit and recovers by half every 30 minutes.
- **Assumed statements (`assumed/L#`):** A precise statement the work needs and nobody has proved gets one Bank entry with `assume --track T1`. Everything that waits for it adds to its pull. Colleagues build on it with `verify --depends L7`, which is checked as an implication, and look ahead with `what-if L7`. It is never a fact, and `submit` does not accept it. `antibody challenge L7` sends a counterexample to a blind Referee, and only that marks it refuted. If the statement is the theorem in other words, `antibody present L7 A#` cuts its pull to half or less until Immune passes it.
- **The whole proof (`whole`):** `verify --theorem` checks a proof of the whole theorem sent in cases (`case:`, `uses:`, `proof:`). A Referee first checks that the cases cover the theorem, then each case alone, so a gap stops only its own case. An open case is an assumed statement and draws people. `WHOLE_PROOF.md` keeps the text for the next writer. `STATE.md` starts with what the checked proofs still need. Putting the pieces together is a lead of its own that belongs to no track. Verified results that no whole proof uses build its pull, and an attempt uses that up.
- **Going back or moving on:** An Explorer returns to the lead it left open, unless another track calls louder. Each track's call is shared among whoever is already on it, so a neglected track draws people from a crowded one.

## Start and return

On a fresh Hybrid root Literature Survey runs first. It records source notes and a digest in the Knowledge Bank as provisional material, even when it can open a citation. The configured Opening Readers then read a frozen problem, Brief, survey and authorized Bank snapshot independently. They can finish in any order. Research begins once each reading has a recorded outcome. The Attention Allocator and the opening Explorers see the same completed set. Failed seats are identified and contribute no proposal. No panelist ranks proposals or assigns work. The stopping point for an Opening Reader is a handoff with one mechanism, a first test and a reason to abandon it, or a concrete obstruction. The researcher chooses whether to run the test. This is a prompt instruction, with no time limit.

**Opening Explorers** defaults to two ordinary Explorers. Set `network.opening_peers` to 0–5. They can investigate, suggest a different question, join colleagues or decline. HITL gates each opening investigation separately. Disabling the panel defaults to no opening Explorers unless explicitly set. Self-started work begins when the first track is open, or when every opening Explorer has finished, so one long opening investigation holds nobody back. Neither group is added to an existing run. Children get no automatic opening Explorers.

For targeted paper lookups, working Explorers have direct web tools (`WebSearch`, Claude `WebFetch`, Codex `--search`) and the read-only `paper` command (`paper search QUERY`, `paper arxiv:ID [--find TEXT|--offset N]`, `paper https://URL`), which fetches and caches arXiv HTML, LaTeX source, or PDF text with SSRF guards and bounded slicing. Reserve `literature` (with `question:` and `context:`) for deep, context-isolated multi-paper audits—mapping known obstructions to active Track bridges, verbatim published hypotheses (`[OPENED]` vs. `[UNVERIFIED LEAD]`), and structurally distinct techniques for `PIVOT` candidates. An independent reading uses the supplied evidence only. The survey and completed readings survive Continue. Earlier Bank entries imported as attributed notes are visible to a fresh root’s Opening Readers, with source IDs, original status and conditions. A prior project’s verification does not establish a new local lemma. Include the research synthesis in the Brief so the panel can evaluate earlier attempts independently. Only material deliberately deferred in `human_help/after_opening.md` reaches the opening Explorers and Attention Allocator after readings close, and remains available via `context handoff`. It never confers local verification.

The family call limit still applies. Disable **Independent opening perspectives** before starting to skip the panel. Continue preserves completed readings. A child defaults to zero readers. Use `--panel inherit` or a number up to the configured panel size. In project YAML, `network.readings: [original, evidence, history]` adds established statements to the second seat and earlier Board material to the third. Text attachments are included in the original packet. If an attachment contains a proposed solution, that exposure remains.

The shared Board keeps discussions organized in Slack-style rooms (`#general`, `#turn-logs`, and directed threads), while structured open leads live in the **Unified Question Queue** (`Q…`, `code/store/questions.py`) curated by the Field Synthesizer alongside the living `STATE.md` brief. A receipt describes delivery. A verified mathematical result needs a separate review (and `verify` accepts an optional `check:` Python verification script executed deterministically in QED's isolated `Monty` sandbox before blind Referee grading). Use **Overview → Editorial Brief Research Map** to inspect **Active Proof Tracks** (phase, bridge status, cycle budget, stall count, and collapsible Retired Tracks Graveyard), open proposals with live `what-if` simulation, verified backbone lemmas, evidence history, and frame playback. Attention can register and cancel your own Board reminders.

## Track Contracts and anti-fixation gates

Proof approaches in Hybrid are governed by structured **Track Contracts** (`T1`, `T2`, …, `code/store/tracks.py`; see [ADR 0005](adr/0005-track-contracts-and-anti-fixation.md)):

- **Opening a probe.** Any eligible colleague can open a track with `track open`. Give a title, target, leverage, bridge, plan and stopping condition. For an uncertain bridge, `track open --exploratory` requires `title:`, `target:`, `plan:` describing the first test and `kill:`. The probe needs a bridge before promotion.
- **Revising the route.** Use `track plan T1 --new-step` with `plan:` and any revised `target:`, `leverage:`, `bridge:` or `kill:`. Retargeting starts a probe and clears inherited bridge evidence. Restate the bridge and leverage if known. A changed missing step gets one look from Immune if the old one had been tried three times or matched a failure pattern. Ordinary plan edits preserve the step and its attempts. Track history retains the prior contract.
- **Checked bridges:** a blind Referee checks each wording of a bridge once: suppose the target is achieved, does the theorem follow? Only that makes it `verified`. When a result holds only "provided" some general statement, the Referee names it and the Harness records it as assumed.
- **Bridge auditing (`Synthesizer` and `@immune`):** `untested_bridges` shows the Field Synthesizer each stated bridge nobody has judged. Immune judges an untested bridge first when it visits a track. Reading one step of logic is enough for `plausible`; `verified` rests on verified lemmas or standard theorems. A track that states no bridge yet shows "none yet". The Field Synthesizer updates bridge status via `track bridge T1 plausible|verified|refuted [L… M…]` with cited evidence and links open leads via `track assign Q… T…`. Marking a bridge `refuted` auto-freezes the track (`phase: frozen`) and wakes the Attention Allocator.
- **Promotion, renewal, stall guardrails, and pivots (`Attention Allocator`):**
  - `track verdict T1 promote` moves `probe → deepen` (an untested bridge raises a tension signal).
  - `track verdict T1 refine` starts a fresh `deepen` cycle. Renewing without the bridge or the missing step moving increments `stall_count`; at `stall_count >= 2` (`network.track_max_stalls`), it raises a tension signal.
  - `track verdict T1 pivot` retires `T1` into the **Graveyard** (rendered in `STATE.md` and the Research Map) and opens a structurally different replacement track in `probe`.
  - `track bridge T1` with a repaired `bridge:` statement resets `bridge_status` to `untested` and returns a `frozen` track to `probe`.
- **Hybrid sampling gate:** Background peer sampling (`initiative.offer`) skips questions on `retired` tracks, and draws `frozen` ones less often. No track has an allowance of investigations, and a stall never makes a track less likely to be drawn. Follow-up questions inherit their parent investigation's track unless marked `track: fresh`, and both `start investigation` (with `Track: T#` in prose) and colleague `ask` turns automatically infer their track so work never blinds habituation or `@immune`. An untagged question starts faint and evaporates unless someone attaches it to a track (questions from the human do not fade). Any other lead tires with its attempts as a step does and recovers with time. Two calls that leave no report let it rest for half an hour. Asking for help on a lead calls people even when the message cites a verified lemma. The first missing step of each live track and the search for a route are always on offer and cannot be used up. A step's pull grows with investigations finished beside it (`STEP_PULL_MAX = 3`, half of it after `STEP_HALF = 3`) and returns to normal once someone works on it. A question the Attention Allocator asks about a track counts as an attempt at its step. Attempts on an unchanged step weaken the step's pull (`3 / (3 + attempts)`); once `attempts >= 3` (habituation ≤ 50%), the **Pólya Reflex** emits a standing `mutate/T#` lead asking for a different way in. Work on it does not tire the step, but counts toward the circling check. `track plan T1 --new-step` proposes a different missing step. It inherits the attempts, tiredness and matched patterns of the old one, which fade from then on (half in 30 minutes). Only Immune clears them, with `antibody pass T#` and `moved:`, when less is left to prove. Side questions on one track share the attention of three (`STEP_HALF`), however many there are, and Immune counts fruitful investigations beyond three since it last looked as stalled turns. An Explorer who leaves a lead open goes back to it by default (`3 / (3 + earlier visits)`), and `PASS` ends the stay. The first report that leaves a missing step open can draw a second colleague to work beside the first. As such reports pile up, each one calls less to the step (`3 / (2 + attempts)`) and the rest goes to `mutate/T#`. Weak-seam tags shift the same way. Replies to those reports still pull towards the step in full, because they bring ideas or ask for help.
- **New branches (`initiative.sprout`):** A track with a stated bridge that nobody has worked on calls its founder back for one investigation, or a colleague if the founder is busy. This goes ahead of new assignments from the Attention Allocator, which wait and are not refused. Work already under way, replies and requests from the human come first. A fresh branch also has extra scent (`SPROUT_PULL = 1`, half of it gone in 30 minutes, all of it after the first attempt), enough for a second colleague to join. `attention` shows the Attention Allocator who is on each live track. One plan holds one route: a plan that names two first missing steps is marked `two_routes`, and whoever sees that the chains differ opens the second with `track open`. If a rewritten plan names fewer missing steps than the one before, the earlier one stays visible as `fuller_plan`, so neither a route nor the chain itself is lost unnoticed. Two tracks with the same target and missing step are one route: the Field Synthesizer or the Attention Allocator closes one with `track close T4 duplicate T3`, and its open questions move to the other.
- **Division (`initiative.divide`):** Scent acts on the researcher already at a lead. Where it is strong enough for company (1.8 or more), they may split off a new colleague, who starts fresh, reads what the parent posted and tells them which part they take. The chance is `s / (1 + s)`, where `s` is the lead's weight after crowding, so it fades with the scent and each new arrival makes the next less likely. A lead holds three at most, a researcher divides once per investigation of a lead, and daughters do not divide while on it. A division takes the next free slot ahead of new assignments and never adds one.
- **Inherited failure patterns:** Every project is born knowing five: finite cases standing in for every n, a target that restates the theorem, work returning to what is settled, a counterexample described ever more finely, and attempts that keep reaching the same gap. Matching one to a track with `antibody present T# A#` redirects work at once: the step and its side questions tire as after three more attempts, and what they lose goes to `mutate/T#`. `failure_patterns` shows colleagues, the Field Synthesizer and the Attention Allocator what would break the pattern (`needs:`). Immune confirms the match the same way or lifts it with `antibody pass T#`. Rewording the target or step does not end it. Unless someone sees the pattern again, it has faded 30 minutes after a rewording. `antibody opsonize` still calls people to one weak step. Its call halves every 30 minutes, and ends when Immune finds that the step has moved or the tagged claim changes.
- **Refuting a target:** In a proof by contradiction, a target that clashes with a lemma about a minimal counterexample is the contradiction being sought. Only something that really exists, or an argument that does not assume a counterexample, refutes it. `track target T# refuted` records the claim and sends the counterexample to a blind Referee. Work goes on meanwhile, and the track freezes only if the Referee confirms it. Several counterexamples are checked separately. If one is not confirmed, a Memory Antibody learned from it in the same visit is forgotten (`immune.forget`). `track bridge T# refuted` still freezes at once, since a bridge can be repaired by anyone and its verdict is about the argument. `track target T#` with `target:` restores a track frozen by mistake.
- **Circling (`@immune`):** Circling raises danger. Each attempt since Immune last looked that leaves the step where it was adds a third of the wake threshold, so three wake it, dormant or not. Other work does not wake a dormant Immune. A reworded step that still remembers three attempts, or a matched pattern, also asks for one look. Danger counts only what Immune has not seen: work since its last look, however often the contract was rewritten. It gets the reports side by side, with up to six earlier reports nobody has cited. It asks how much less is left to prove. It looks for signs of progress: an unused hypothesis now in use, a goal closer to something known, or separate results that now fit together. If the track is circling, it confirms the pattern that fits and names the kind of new fact the step needs, which the Field Synthesizer writes into the plan. If the track is closing in, `antibody pass T#` with `moved:` ends the step's memory and brings everyone back fresh.
- **Refused filing commands:** A refused `track`, `disposition`, `antibody`, `connect`, `thread`, `invite`, `post` or record command never holds back a finished report. Its author sees the reason in `refused_last_time` on the next turn.
- **Reasons and bridges:** The reason for a `track` decision may stand beside the command or below it. For a track without a bridge, the reason given with `track bridge T# plausible`, or with no status, becomes its bridge. `verified` needs the bridge itself after `bridge:`.
- **Living Counterexample Petri Dish (`petri`, `petri add`):** Any `REFUTED` `verify` check containing Python code, or any `antibody remember` assay script, is automatically cultured into `research/hybrid/petri/` as `P1`, `P2`, … (colleagues can also deposit specimens directly via `petri add` or inspect them via `petri`). Before calling the Blind Referee on a `verify` with `check:` defining `test_claim(specimen)` (or `check_specimen(specimen)`), QED screens it against every executable specimen in the Petri Dish without model calls. Only a boolean False from the predicate stops the submission for review by its author. Errors, incompatible inputs and missing boolean results are inconclusive. They do not count as hits or prevent a Referee review. A standalone check must still execute successfully.

QED includes directly cited public research posts as unverified evidence and supplies referenced verified local lemmas as dependencies. Private threads stay outside the blind review. The Bank verdict list in STATE.md takes precedence over old prose. The Field Synthesizer reconciles that prose when reviewing new evidence. A pending Methodologist review gains priority after five minutes and may share capacity with another Watcher, subject to the family limit.
- **Synaptic summation & resilient turns:** Direct `ask`/`invite` to sealed Blind Referees (`@detailed_verifier`, `@structural_verifier`) is refused (use `verify` or `submit`). When the Attention Allocator sends several sibling `ask` messages in one sitting, their answers coalesce via synaptic summation into one wake instead of ping-ponging per reply. If a provider refuses a prompt, QED closes that action and asks the identifiable author on the Board to review the task and write a compliant replacement if appropriate. For a generated prompt, an ambiguous source or a refused revision request, the notice goes to the human. QED never rewrites or retries the rejected prompt automatically. Other research can continue. Quota brakes still stop the family.
- **Methodologist visibility:** `process_telemetry` exposes `tracks` (phase, bridge status, attempts on the missing step, `stall_count`, open question counts) at zero token cost so the Methodologist audits systemic fixation on its normal cadence without double-waking.

**Activity -> Flow -> Actions** shows public Harness command receipts and provider tool events alongside calls and Board posts. Search by person, file or tool. A file marked observed is a current top-level scratch file with its modification time. It does not identify an author or establish that the file ran. Codex and Antigravity can emit streaming events. Claude tool records arrive with the completed response. Providers may omit details. Shell arguments, reasoning and private reviews are excluded. Public metadata is saved in research/flow-actions.jsonl. Earlier tool calls cannot be reconstructed from those files.

## Communication and initiative

A `reply M… --progress` leaves an answer due. A later plain-text final response closes the request and reaches the asker. An immune review signalled again by new evidence or an explicit request has a distinct dispatch key. Only a recorded signal starts its cooldown.

- Explorers can find other approaches through public discussions and the reports behind them. A repeated exchange is evidence of collaboration. Sharing a track or receiving an offer alone establishes very little.
- `thread open discussion` with a question on the next line makes a public offer. An unaddressed post leaves colleagues free to respond. Use `reply M41 --public` to contribute.
- `listen opportunity` follows discussion openings. It accepts `--repeat` or `--wake`. Look up colleagues with `who`.
- `status ID`, `revise ID` with a new question and `withdraw ID` let an initiator inspect or change unstarted investigations. A revision invalidates earlier approval. A matching live question appears in the receipt. Replication remains possible.

- `ask @synthesizer` reaches the Hybrid colleague responsible for shared knowledge. `invite` brings an existing colleague into a discussion.
- `summon key_prover` with a `question:` creates a new colleague. Add `specialty:` to describe a custom perspective. HITL gates the investigation. A retry reuses the original request.
- Public threads and voluntary investigations let communities form through participation. Historical `specialize` records no longer determine who receives work.
- Ask `@network` in the Board. Messenger can translate a map query, forward the question to one colleague or register a passive reminder. A forwarding receipt leaves the original question open. Explicit commands avoid an interpretation call.
- `listen claim L2 --repeat` follows revisions after registration. `listen reply M41 --wake` requests a return turn. Dated reminders require a time zone. A stopped project processes overdue notices on Continue.
- The default communication setting adds at most one Messenger call and one specialist reply across the family. Disable **Separate communication slots** at the family root to share the normal research limit. Apply changes before launching. Neither lane bypasses brakes or provider limits.

## How a dormant idea comes back

[Follow the illustrated example](discovery-map.svg) · [Acceptance cases E01–E16](hybrid-institution.md#expected-behaviors)

A checkpoint leaves a searchable record even when its author leaves the project. This example preserves a promising approach without keeping a session busy.

```qed
checkpoint
established: Each component has a local solution.
obstruction: Two choices can disagree on the common boundary.
next: Try composing local solutions across the smallest separator.
resume_when: A boundary compatibility test becomes available.
```

The optional return condition lets the Field Synthesizer propose a new test on a later reading. The resulting offer identifies the obstacle, the new evidence and why they belong together. Anyone eligible can take it. Its original author gets no automatic wake. A retired track, parked execution and stopped child retain their status. Without a return condition the checkpoint remains searchable.

| Personal subscription | Effect |
|---|---|
| `listen finding involutions` | Deliver a passive notice, including to an idle Attention Allocator. |
| `listen finding involutions --wake` | Request a follow-up by this subscriber. |
| `listen finding involutions --recruit` | Offer a public test written on the next line. |
| `--repeat`, `--literal`, `--history` | Opt into later matches, exact Board text only, or older sources respectively. |
| `unlisten REVISION` | Cancel the subscription. |

A direct phrase on the public research Board can match immediately. On an ordinary reading the Field Synthesizer gets at most 24 unexamined pairs, interleaved across interests — including **Track-Native Horizontal Gene Transfer**, which automatically pairs every live track's current missing step (pinned by `step_at`) against cross-track findings and verified Bank lemmas without requiring a manual `resume_when` checkpoint. It can recognize a paraphrase or cross-track link with `connect PAIR`, `why:` and `test:`, or pass. A pass covers only the displayed comparisons. Later findings wait for a later reading. Matching never schedules a separate model call. Directed posts, private reviews and isolated projects stay outside this comparison. A quiet project may have to wait for the next synthesis.

Each connection cites evidence revisions. A changed source cancels unsupported offers and produces a correction for affected readers. Public reports of the same observation retain their provenance. Repetition cannot establish truth. An exploratory graph edge needs current endpoint and cited record revisions. Old unpinned links remain historical. A blind review still decides whether a claim is verified.

For an independent alternative, a researcher sees the theorem, guidance, relevant facts and failures first. The current plan is available immediately through `state_of_proof` and `tracks`. Before publication the researcher checks for overlap. Repairs start with the plan. The Methodologist can compare what researchers were offered with what they chose, tried and reused. The distinction matters when one route dominates.

## Live Methodologist

The Attention Allocator and Methodologist see the last three substantive recommendations alongside direct replies, contract changes and completed investigations before the next recommendation. These are follow-up clues. A report arriving later does not establish that the advice caused it.

Scheduled reviews get a short index of recent changes. It includes incident titles, active and recently completed investigations, public citations and the beginning of the last published assessment. The Methodologist can read `context review` for the full incident packets, theorem and human brief, or `board thread M123` for a full report. The index uses direct excerpts and references. There is no summarization call. Existing conversations and stored source material remain intact.

The default interval is **10 completed investigations**. Change **Review every N investigations** under Methodologist in Config or set a positive integer in `network.method_review_every`. Changes apply on the next launch. The count survives restart. Opening proposals, declined samples, failed attempts and unfinished work do not count. Completing a Methodologist review resets the count, including a silent PASS. A queued review covers a due periodic check. An incident or a listener can bring the next review forward. The reviewer compares current work with earlier Board advice, looking for evidence of changes in collaboration and independence.

### Unattended runs

The Attention Allocator and live Methodologist can request **Safe Stop Now** using `anomaly-stop` in a qed fence with the evidence, risk and suggested checks on the following lines. In the Harness this covers the active project family. The Board records the reason for the human. Active agents receive a wrap-up request and can finish at checkpoints. A single mathematical setback or an ordinary delay does not justify a stop. These agents assess conditions when called. Existing quota brakes and crash recovery operate independently.

A reported observation, two starts on the same question, three investigations on one thread, three consecutive starts from one initiator across recipients, two failed jobs for one researcher or a shared unresolved dependency can prompt review. The count is evidence to inspect. It establishes neither waste nor intellectual centralization. Time passing and group membership alone trigger nothing.

Each incident goes to one configured reviewer, with source receipts. A batch shares the normal Watcher queue and quota brakes. PASS is silent. Advice goes to the Attention Allocator and affected colleagues on the Board. UPDATE also requests a Hybrid decision. These reports do not enter the mathematical Bank or trigger reviews of themselves. The reviewer's only run control is the anomaly stop. Settings apply on launch. Use `network.method_watch: false` to disable new automatic incident and periodic reviews and `network.methodologists` for 1–5 seats. Direct questions and the optional idle retrospective remain separate.

## Watcher effort and usage

**Settings → Agent models → Watcher reasoning** controls effort for scheduled readings. In Hybrid the Field Synthesizer performs the shared knowledge reading. Dynamic is the default. Scheduled readings use Medium by default. A refutation, change to a verified prerequisite, flagged finding or urgent Board source raises the whole batch to High. One such source suffices. The next batch is assessed independently. A large batch or a word in a message cannot raise effort on its own.

Both levels are editable. Fixed uses the regular agent effort, as do direct invitations and requests. Changes take effect on the next call. Updating reasoning effort leaves the provider, model and session identity intact. Isolated reviews retain their own separate contexts.

Flow groups persistent turns by project and Board address. Open Usage and select By agent or By activity. The breakdown follows the replay position. New input and output count toward the bars, while cache reads appear separately. Call receipts do not measure the share of account quota charged by the provider.

Codex reports cumulative usage per thread. QED saves the previous counters under a one-way thread identifier and records only the increase. For older projects the reader matches receipts against local Codex usage events from the same project, using exact input and output counters and nearby timestamps. Ambiguous or missing matches remain unchanged and are flagged in Flow. Reading the UI never overwrites the runner's ledger. The next tracker save persists the corrected totals.

## Watcher scheduling and recovery

On scheduler failure the Harness attempts to preserve the first system error and traceback in `research/diagnostics/`. On crash detection the UI records available exit status, last heartbeat, stage and active call names there. An unavailable exit code remains unknown.

Routine Watcher work collects up to 40 source revisions per batch. Further signals stay queued while a recipient is busy. When research competes for slots, one routine Watcher can run alongside it. Older batches eventually compete with aged research. Explicit invitations and direct requests follow normal message priorities.

Hybrid routes the historical addresses Teacher, Connector, Cartographer and Evidence Extractor to one Field Synthesizer. A message naming several aliases gets one delivery. Distinct requests keep their original IDs and reply paths. The Synthesizer updates the shared account, curates questions and can flag a decision for the Attention Allocator. Routine observations can remain silent.

A report or PASS finishes a Watcher turn. Only the Attention Allocator controls sittings. On Continue the dispatcher can recover historical Watcher reports rejected solely for a bare closing command. Recovered reports retain their sources, remain advisory and produce a single coordination notice. Existing conversations, approvals and started work are preserved.

## Conditional work

A researcher can request a blind reproduction of a disputed count from the original definitions.

```qed
start project --mode hybrid --independent --panel 2
question: How many equivalence classes satisfy the supplied boundary conditions?
context: [Include the definitions, inputs and binding human constraints.]
success: A reproducible enumeration with its normalization justified.
```

Explore hypothetical consequences with `what-if L1 --exploratory`. Check a disputed result independently with `verify`. When two verified lemmas contradict each other, `verify L5 --against L9` asks for a new review. Historical argument records can still be inspected.

Conditional queries identify sample cycles among unresolved dependencies. An ungrounded cycle cannot establish a claim. `what-if --all-active-succeed` uses recorded objectives and lists unmapped investigations separately. `without L1` withdraws support in the scenario. Neither writes a verdict. `submit --depends L1,L2` pins dependencies to the submitted manuscript. Explicit local L identifiers in new proof manuscripts are also pinned. A later revision puts this acceptance under review when no recorded alternative survives. The review includes linked source corrections and can run without reopening a closed project. Withdrawal retains the original report. Older proofs without recorded dependencies need a manual audit.

## Migration

Stop the project family. In the Research Map, expand **Upgrade an existing project family** and preview before applying. The offline equivalent from the checkout is

```powershell
.venv/Scripts/python.exe code/hybrid/migrate.py PATH_TO_PROJECT
.venv/Scripts/python.exe code/hybrid/migrate.py PATH_TO_PROJECT --apply
```

The migration follows reciprocal family links, preserves journal numbers, indexes earlier evidence and recovers named contributors from existing records. An old address recovers provenance, never an invented provider conversation. No model calls or project starts occur. The optional `--retrospective` flag with `--apply` queues additional extraction on the next run of each project. That can consume substantial quota. Closed children stay closed. Review model pins and quota brakes before Continue.

Continue repairs public legacy checkpoints and stranded extraction work. Retrospective reading keeps its own batch. A queued source has no completion receipt. A reviewed source can have no new finding. A recorded source points to a provisional Bank entry. Identical extractions retain all supporting source IDs. The historical reading cannot overwrite the current proof state.

## OpenAI research profile

Use **Apply profile** in Research and quota while stopped. This overrides category and role choices and the current panel seats. The model setting is called **reasoning effort**. These are QED recommendations based on the [OpenAI model catalogue](https://developers.openai.com/api/docs/models), not measured performance on a particular theorem.

| Model | Effort | Roles |
|---|---|---|
| GPT-6.3 Astra | Extra High | Orchestrator, Strategists, Key Prover, Single Prover, Detailed Verifier, Adversarial Reviewer, Loose / Writeup Verifier |
| GPT-6.3 Astra | Max | Escalation Verifier |
| GPT-6.3 Astra | High | Teacher, Connector, Cartographer, Decomposer, Regulator, Strategy Judge, Researcher, Structural Verifier, Lemma Verifier |
| GPT-6.2 Sol | High | Detail Prover, Literature Survey, Proof Writeup |
| GPT-6.2 Sol | Medium | Evidence Extractor, Methodologist, Proof Summary |
| GPT-6 Luna | Low | Messenger |

## Implementation boundaries

The [notebook](hybrid-institution.md) includes longer-term design goals. Current network records remain in the project workspace. There is no separate OS-protected supervisor store. Community records and subscriptions do not execute arbitrary code. Map history begins at the first recorded frame. Dispatch scans can coalesce intervening changes. No earlier topology is invented. The scenario engine follows recorded premises and checked applications. It does not prove that the records cover every route or infer mathematical equivalence from prose.

## Sharing work in progress

Use `thread open discussion` for an open exchange. A checkpoint records the result and obstacle. A `finding` can also supply a public question, evidence, conditions and a reason it matters. Use `ask` for a direct question. A delivery receipt only establishes delivery.

## Open questions

Use `questions` to see stable keys, sources, current dispositions and outstanding proposals. In a qed fence, write `disposition KEY superseded L123` with a reason on the following line. A lead's author can decide an uncontested question. Other proposals, including Methodologist flags, go to the Field Synthesizer at an ordinary reading. The Field Synthesizer can resolve conflicts and correct prior decisions. These decisions control offers and never certify mathematics.

* **Open** and **reopened** allow sampling. **Resolved** and **superseded** retire that revision. Cite public Board messages or verified Bank entries. If verified support is later lost, the lead reopens.
* **Blocked** requires an unmet local Bank prerequisite. Verification of all cited prerequisites reopens the lead. The dispatcher rechecks pending offers before launch. Work already running continues.

Use `questions` to inspect open leads and `volunteer` to pursue one directly. Reply on a public thread to share a test with colleagues.

An eligible colleague can use `refer KEY @immune` with the vulnerable assumption and hypotheses to recommend a public challenge. A private `adversarial` consultation asks for a counterexample when enabled. Neither a challenge nor an unsuccessful search verifies a claim.

After the opening panel and researchers finish, Hybrid can launch an investigation directly from public questions. This does not require a commission, endorsement or a separate model to decide who should read the Board. The initial researcher count still controls the opening only. Tight and Loose retain their existing leadership policies.

### How a slot is filled

1. Honor existing work, human requests, reviews, replies, service duties and pending continuations. If an ordinary new Attention Allocator investigation competes with an independent draw for the last slot, a fair coin decides which gets that slot. The other remains eligible. Family capacity and quota brakes still apply.
2. Collect open questions, the first missing steps of live tracks, the independent theorem opportunity and new tests from current connections. Private mail stays out.
3. Sample up to four leads. A documented transfer can bring two tracks into the same sample. Related tests can complement work in progress.
4. The Field Synthesizer and other eligible colleagues can recommend an existing colleague with `refer M61 @ADDRESS` and a reason. Referrals apply to that question revision. The scheduler considers interests and previous work, and can engage a fresh researcher.
5. One ordinary investigation presents the sample. Choose, combine or reframe questions and investigate in that turn. Invite an existing colleague with `invite`, create a collaborator with `summon`, or leave a short `PASS` explanation. A pass consumes that turn and stays in the notebook. It does not trigger another review. Idle agents spend no tokens on polling.
6. Use the sample letters, such as `A TAKE`, to hold leads during work. Omitted leads remain available. Finish with `A OPEN` or `A RESOLVED` for each chosen lead.
7. A private PASS releases the sample. A declined return offer needs materially different evidence before it can recur. The original record remains searchable.
8. Once two distinct independent researchers publish reports, the Methodologist can review their interaction through the ordinary Watcher queue. Later reviews also see recent choices and public reply references. Look for evidence that one result changed another investigation. Independent approaches can be valuable even without exchanges.

In HITL the sample appears as a proposed investigation. Approval applies to that proposal only. Closed and unavailable leads are checked again before work starts. Other work can proceed independently. Safe Stop preserves pending draws and running identities. Existing projects read the same Board, notes, roster and saved research jobs on Continue. Migration can add a local `question-history` index of normalized question hashes and their prior investigation references without modifying research records.
