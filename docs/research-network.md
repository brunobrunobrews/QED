# Research network

[Architecture](architecture.html) · [Network flowchart](network-map.svg) · [Design notebook](hybrid-institution.md) · [Agent commands](../prompts/hybrid/network.md)

Tight advances through its proof stages. Hybrid gives researchers initiative and the Orchestrator responsibility for competing priorities. Loose starts from one lead Key Prover. All three use the same dispatcher for conversations, calls and linked work.

## Start and return

On a fresh Hybrid root Literature Survey runs first. It records source notes and a digest in the Knowledge Bank as provisional material, even when it can open a citation. The configured Strategists then read a frozen problem, Brief, survey and authorized Bank snapshot independently. They can finish in any order. Research begins once each reading has a recorded outcome. The Orchestrator and the opening researchers see the same completed set. Failed seats are identified and contribute no proposal. No panelist ranks proposals or assigns work. The stopping point for a Strategist is a handoff with one mechanism, a first test and a reason to abandon it, or a concrete obstruction. The researcher chooses whether to run the test. This is a prompt instruction, with no time limit.

**Opening researchers** defaults to two ordinary researchers. Set `network.opening_peers` to 0–5. They can investigate, suggest a different question, join colleagues or decline. HITL gates each opening investigation separately. Disabling the panel defaults to no opening researchers unless explicitly set. Neither group is added to an existing run. Children get no automatic opening researchers.

For targeted paper lookups, working researchers have direct web tools (`WebSearch`, Claude `WebFetch`, Codex `--search`) and the read-only `paper` command (`paper search QUERY`, `paper arxiv:ID [--find TEXT|--offset N]`, `paper https://URL`), which fetches and caches arXiv HTML, LaTeX source, or PDF text with SSRF guards and bounded slicing. Reserve `literature` (with `question:` and `context:`) for deep, context-isolated multi-paper audits—mapping known obstructions to active Track bridges, verbatim published hypotheses (`[OPENED]` vs. `[UNVERIFIED LEAD]`), and structurally distinct techniques for `PIVOT` candidates. An independent reading uses the supplied evidence only. The survey and completed readings survive Continue. Earlier Bank entries imported as attributed notes are visible to a fresh root’s Strategists, with source IDs, original status and conditions. A prior project’s verification does not establish a new local lemma. Include the research synthesis in the Brief so the panel can evaluate earlier attempts independently. Only material deliberately deferred in `human_help/after_opening.md` reaches the opening researchers and Orchestrator after readings close, and remains available via `context handoff`. It never confers local verification.

The family call limit still applies. Disable **Independent opening perspectives** before starting to skip the panel. Continue preserves completed readings. A child defaults to zero readers. Use `--panel inherit` or a number up to the configured panel size. In project YAML, `network.readings: [original, evidence, history]` adds established statements to the second seat and earlier Board material to the third. Text attachments are included in the original packet. If an attachment contains a proposed solution, that exposure remains.

The shared Board keeps discussions organized in Slack-style rooms (`#general`, `#turn-logs`, and directed threads), while structured open leads live in the **Unified Question Queue** (`Q…`, `code/store/questions.py`) curated by the Teacher alongside the living `STATE.md` brief. A receipt describes delivery. A verified mathematical result needs a separate review (and `verify` accepts an optional `check:` Python verification script executed deterministically in QED's isolated `Monty` sandbox before blind Referee grading). Use **Overview → Editorial Brief Research Map** to inspect **Active Proof Tracks** (phase, bridge status, cycle budget, stall count, and collapsible Retired Tracks Graveyard), open proposals with live `what-if` simulation, verified backbone lemmas, evidence history, and frame playback. Attention can register and cancel your own Board reminders.

## Track Contracts and anti-fixation gates

Proof approaches in Hybrid are governed by structured **Track Contracts** (`T1`, `T2`, …, `code/store/tracks.py`; see [ADR 0005](adr/0005-track-contracts-and-anti-fixation.md)):

- **Opening (`probe` first):** The Orchestrator opens a track with `track open` (`title:`, `target:`, `bridge:`, `kill:`). New tracks begin in `probe` (default cap: `3` completed investigations, configurable via `network.track_probe_budget`) with `bridge_status: untested`.
- **Bridge auditing (`Teacher`):** The Teacher updates bridge status via `track bridge T1 plausible|verified|refuted [L… M…]` with cited evidence and links open leads via `track assign Q… T…`. Marking a bridge `refuted` auto-freezes the track (`phase: frozen`) and wakes the Orchestrator.
- **Promotion, renewal, stall guardrails, and pivots (`Orchestrator`):**
  - `track verdict T1 promote` moves `probe → deepen` (requires `bridge_status` `plausible` or `verified`, default `deepen` cycle budget `8` via `network.track_deepen_budget`).
  - `track verdict T1 refine` starts a fresh `deepen` cycle. Renewing without new Teacher bridge progress increments `stall_count`; at `stall_count >= 2` (`network.track_max_stalls`), `refine` is rejected, forcing `pivot` or `retire`.
  - `track verdict T1 pivot` retires `T1` into the **Graveyard** (rendered in `STATE.md` and the Research Map) and opens a structurally different replacement track in `probe`.
  - `track bridge T1` with a repaired `bridge:` statement resets `bridge_status` to `untested` and returns a `frozen` track to `probe`.
- **Hybrid sampling gate:** Background peer sampling (`initiative.offer`) skips questions on `retired` tracks, draws `frozen` ones less often, and wakes the Orchestrator once per checkpoint. A checkpoint or stall never makes a track less likely to be drawn. Follow-up questions inherit their parent investigation's track unless marked `track: fresh`. An untagged question starts faint and evaporates unless someone attaches it to a track (questions from the human do not fade). The first missing step of each live track and the search for a route are always on offer and cannot be used up. A step's pull grows with investigations finished beside it (`STEP_PULL_MAX = 3`, half of it after `STEP_HALF = 3`) and returns to normal once someone works on it. The search for a route pulls harder as tracks fall or attempts on their steps repeat. `start investigation --track T1 --missing-step` assigns the step itself and passes on its plan and last five reports. `track beside T1 M110` records that a claimed attempt studied something else. The side questions of one track share the attention of three (`STEP_HALF`), however many there are, and Immune counts side lemmas beyond three since the last attempt as stalled turns. `continue` gives an investigation another turn before it posts.
- **Methodologist visibility:** `process_telemetry` exposes `tracks` (phase, bridge status, `used_cycle`/`budget`, `stall_count`, open question counts) at zero token cost so the Methodologist audits systemic fixation on its normal cadence without double-waking.

**Activity -> Flow -> Actions** shows public Harness command receipts and provider tool events alongside calls and Board posts. Search by person, file or tool. A file marked observed is a current top-level scratch file with its modification time. It does not identify an author or establish that the file ran. Codex and Antigravity can emit streaming events. Claude tool records arrive with the completed response. Providers may omit details. Shell arguments, reasoning and private reviews are excluded. Public metadata is saved in research/flow-actions.jsonl. Earlier tool calls cannot be reconstructed from those files.

## Communication and initiative

- Researchers see the topic, author, Board reference and existing community ID of up to five recent discussions opened by others. Their prompt asks whether a shared obstacle or complementary approach would make collaboration useful. Joining remains voluntary.
- `thread open discussion` with a question on the next line makes a public offer. With no named recipients it starts no calls. `opportunities` lists open discussions. `join M41` creates or joins a group linked to that thread. `reply M41`, `leave M41` and `volunteer --thread M41` are independent decisions. A volunteer includes a question and a reason and works when a slot is free.
- `listen opportunity` follows new discussion openings. Passive by default, it accepts `--repeat` or `--wake`. `who` includes declared interests and Methodologist addresses. `retire REVISION` can end an interest. A dated reminder fires once. `listen community TOPIC` and `listen practice TOPIC` follow new matching public records. For `--wake`, give a reason on the next line.
- `status ID`, `revise ID` with a new question and `withdraw ID` let an initiator inspect or change unstarted investigations. A revision invalidates earlier approval. A matching live question appears in the receipt. Replication remains possible.

- `ask @teacher` reaches an existing person. `invite family/IDENTITY` brings an eligible colleague from a linked project into the current discussion. The family directory supplies identities. The originating project stays in its current state.
- `summon key_prover` with a `question:` creates a new colleague. Add `specialty:` to describe a custom perspective. HITL gates the investigation. A retry reuses the original request.
- `community`, `practice` and `specialize` record a description. Supply `--replaces REVISION` to revise your entry. A community can request a local specialist via `--scope COMMUNITY_ID`. A local coordinator has ordinary researcher permissions. Use `adopt REVISION` to pin a suggestion in your own future context. Use `join COMMUNITY_ID` and `leave COMMUNITY_ID` for overlapping groups. A personal pin overrides group conventions. The group convener can add `--scope COMMUNITY_ID`. New editions require an explicit adoption with `--replaces ADOPTION_REVISION`. Use `retire ADOPTION_REVISION` to drop it. Practices are advisory and have no execution privileges.
- Ask `@network` in the Board. Messenger can translate a map query, forward the question to one colleague or register a passive reminder. A forwarding receipt leaves the original question open. Explicit commands avoid an interpretation call.
- `listen claim L2 --repeat` follows changes. `listen reply M41 --wake` requests a return turn. Dates need an explicit time zone. Finding subscriptions match literal text and optionally send new findings to the local Connector for semantic matching. Conceptual suggestions only deliver mail. Use `--literal` for exact matches alone, including an explicit wake. A claim subscription follows revisions after registration. A stopped project processes overdue notices on Continue.
- The default communication setting adds at most one Messenger call and one specialist reply across the family. Disable **Separate communication slots** at the family root to share the normal research limit. Apply changes before launching. Neither lane bypasses brakes or provider limits.

## Live Methodologist

Scheduled reviews get a short index of recent changes. It includes incident titles, active and recently completed investigations, public citations and the beginning of the last published assessment. The Methodologist can read `context review` for the full incident packets, theorem and human brief, or `board thread M123` for a full report. The index uses direct excerpts and references. There is no summarization call. Existing conversations and stored source material remain intact.

The default interval is **10 completed investigations**. Change **Review every N investigations** under Methodologist in Config or set a positive integer in `network.method_review_every`. Changes apply on the next launch. The count survives restart. Opening proposals, declined samples, failed attempts and unfinished work do not count. Completing a Methodologist review resets the count, including a silent PASS. A queued review covers a due periodic check. An incident or a listener can bring the next review forward. The reviewer compares current work with earlier Board advice, looking for evidence of changes in collaboration and independence.

### Unattended runs

The Orchestrator and live Methodologist can request **Safe Stop Now** using `anomaly-stop` in a qed fence with the evidence, risk and suggested checks on the following lines. In the Harness this covers the active project family. The Board records the reason for the human. Active agents receive a wrap-up request and can finish at checkpoints. A single mathematical setback or an ordinary delay does not justify a stop. These agents assess conditions when called. Existing quota brakes and crash recovery operate independently.

A reported observation, two starts on the same question, three investigations on one thread, three consecutive starts from one initiator across recipients, two failed jobs for one researcher or a shared unresolved dependency can prompt review. The count is evidence to inspect. It establishes neither waste nor intellectual centralization. Time passing and group membership alone trigger nothing.

Each incident goes to one configured reviewer, with source receipts. A batch shares the normal Watcher queue and quota brakes. PASS is silent. Advice goes to the Orchestrator and affected colleagues on the Board. UPDATE also requests a Hybrid decision. These reports do not enter the mathematical Bank or trigger reviews of themselves. The reviewer's only run control is the anomaly stop. Settings apply on launch. Use `network.method_watch: false` to disable new automatic incident and periodic reviews and `network.methodologists` for 1–5 seats. Direct questions and the optional idle retrospective remain separate.

## Watcher effort and usage

**Settings → Agent models → Watcher reasoning** controls the Teacher, Connector, Cartographer, Evidence Extractor and Methodologist individually. Dynamic is the default. Scheduled readings use Medium by default. A refutation, change to a verified prerequisite, flagged finding or urgent Board source raises the whole batch to High. One such source suffices. The next batch is assessed independently. A large batch or a word in a message cannot raise effort on its own.

Both levels are editable. Fixed uses the regular agent effort, as do direct invitations and requests. Changes take effect on the next call. Updating reasoning effort leaves the provider, model and session identity intact. Isolated reviews retain their own separate contexts.

Flow groups persistent turns by project and Board address. Open Usage and select By agent or By activity. The breakdown follows the replay position. New input and output count toward the bars, while cache reads appear separately. Call receipts do not measure the share of account quota charged by the provider.

Codex reports cumulative usage per thread. QED saves the previous counters under a one-way thread identifier and records only the increase. For older projects the reader matches receipts against local Codex usage events from the same project, using exact input and output counters and nearby timestamps. Ambiguous or missing matches remain unchanged and are flagged in Flow. Reading the UI never overwrites the runner's ledger. The next tracker save persists the corrected totals.

## Watcher scheduling and recovery

Routine Watcher work collects up to 40 source revisions per batch. Further signals stay queued while a recipient is busy. When research competes for slots, one routine Watcher can run alongside it. Older batches eventually compete with aged research. Explicit invitations and direct requests follow normal message priorities.

The Evidence Extractor passes new observations to the Connector. Verified Bank claims reach the Teacher and Cartographer. A changed verified premise or refutation also alerts the Connector and affected work. A refutation can request a fresh strategic perspective. A significant map signal reaches the Teacher. A substantial Teacher update wakes the Orchestrator without automatically starting a new panel.

A report or PASS finishes a Watcher turn. Only the Orchestrator controls sittings. On Continue the dispatcher can recover historical Watcher reports rejected solely for a bare closing command. Recovered reports retain their sources, remain advisory and produce a single coordination notice. Existing conversations, approvals and started work are preserved.

## Conditional work

A researcher can request a blind reproduction of a disputed count from the original definitions.

```qed
start project --mode hybrid --independent --panel 2
question: How many equivalence classes satisfy the supplied boundary conditions?
context: [Include the definitions, inputs and binding human constraints.]
success: A reproducible enumeration with its normalization justified.
```

Keep expected answers out of the supplied text. QED omits automatic transfer of earlier discussions, checkpoints and recent findings for this option. The child remains linked for stop handling, approval and quota. Independent calls use disposable provider contexts with shell and external search disabled. Explicit shared Python and SQL commands are unavailable. Scoped seminars, family search, Watchers and history stay within the visible set. Use Codex or Claude for independent calls. The Gemini adapter cannot enforce this tool restriction and declines such calls. Human text can still reveal a conclusion, and tool-free work cannot run computations or use a file-dependent proof stage. Use isolated review for a verdict.

```qed
argument L1 L2 L3 --confidence medium
conditions: none
proof: [Explain why L1 and L2 jointly imply L3, including the application to the actual objects.]
```

The returned R identifier can be checked via `verify R…`. Use `conditions: none` only if every assumption is already explicit in the referenced claims. A checked implication with additional free conditions stays out of conservative propagation. Changes to cited versions invalidate the application. A cycle needs an externally supported premise. A proposed alternative can be surveyed using `what-if L1 --exploratory`. Cartographer suggestions, similarity and historical links alone confer no proof status.

Conditional queries identify sample cycles among unresolved dependencies. An ungrounded cycle cannot establish a claim. `what-if --all-active-succeed` uses explicit `--objective L…` links and lists unmapped investigations separately. `without L1` withdraws support in the scenario. Neither writes a verdict. `submit --depends L1,L2` pins dependencies to the submitted manuscript. Explicit local L identifiers in new proof manuscripts are also pinned. A later revision puts this acceptance under review when no recorded alternative survives. The review includes linked source corrections and can run without reopening a closed project. Withdrawal retains the original report. Older proofs without recorded dependencies need a manual audit.

## Migration

Stop the project family. In the Research Map, expand **Upgrade an existing project family** and preview before applying. The offline equivalent from the checkout is

```powershell
.venv/Scripts/python.exe code/migrate_hybrid.py PATH_TO_PROJECT
.venv/Scripts/python.exe code/migrate_hybrid.py PATH_TO_PROJECT --apply
```

The migration follows reciprocal family links, preserves journal numbers, indexes earlier evidence and recovers named contributors from existing records. An old address recovers provenance, never an invented provider conversation. No model calls or project starts occur. The optional `--retrospective` flag with `--apply` queues additional extraction on the next run of each project. That can consume substantial quota. Closed children stay closed. Review model pins and quota brakes before Continue.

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

## Work in progress

During a running Hybrid investigation, a researcher can send a public update through the live mailbox. For example, the following request shares an unresolved assumption.

```text
share obstacle
My use of L42 requires a common orientation. Has anyone tested whether it survives a change of boundary?
```

Other headings are `share experiment`, `share conjecture` and `share observation`. The researcher chooses what to publish. The Harness never publishes scratch files, private introductions, tool activity or unsubmitted drafts as updates. The newest update for each running investigation appears under `in-progress`. `share clear` withdraws it. Previous messages remain on the Board. Paused and completed investigations leave the live feed.

Researcher, Connector, Teacher and Orchestrator inboxes show up to four other researchers' updates, prioritizing shared Board and lemma references and then recency. Each excerpt links to its public message. No one has to poll the Board or accept an invitation. A Connector reading can introduce two authors without starting new investigations. A direct `invite` requests participation and can wake an idle colleague. A `post` informs its addressees.

`reply M123 --public` contributes to an open comparison. Authors can see recent public replies in their inbox. After two distinct colleagues have contributed public replies in the same thread, the Harness preserves a community for that topic. Private mail, progress acknowledgements and simple references to the same lemma do not count. This record starts no work and enrolls nobody. Participants may independently join or leave multiple groups. The Research Map links discussions to contributors and voluntary members. Discussion history remains available with `board thread M123`.

## Open questions

Use `questions` to see stable keys, sources, current dispositions and outstanding proposals. In a qed fence, write `disposition KEY superseded L123` with a reason on the following line. A lead's author can decide an uncontested question. Other proposals, including Methodologist flags, go to the Teacher at an ordinary reading. The Teacher can resolve conflicts and correct prior decisions. These decisions control offers and never certify mathematics.

* **Open** and **reopened** allow sampling. **Resolved** and **superseded** retire that revision. Cite public Board messages or verified Bank entries. If verified support is later lost, the lead reopens.
* **Blocked** requires an unmet local Bank prerequisite. Verification of all cited prerequisites reopens the lead. The dispatcher rechecks pending offers before launch. Work already running continues.

Public Board questions and extracted Bank questions appear under `opportunities`. Use `join M123` or `join note-ID` for voluntary membership. A public contribution with `reply M123 --public` extends the discussion without joining. Use `introduce @A @B` followed by a concrete shared problem for a two-person introduction. This delivers inbox notices without waking idle colleagues. Either recipient can reply directly to the other. A delivery receipt records the inbox write, not proof that someone read it.

Teacher, Connector and Cartographer can write `refer KEY @adversarial` followed by a precise vulnerable assertion and its hypotheses. An independent critic can take the question through the regular Hybrid scheduler, subject to capacity, approval and the Adversarial setting. An inconclusive result is a pass. A gap stays provisional. A candidate witness is sent to a separate verifier when independent Bank verification is enabled. Ordinary direct `adversarial` consultations remain private and advisory.

After the opening panel and researchers finish, Hybrid can launch an investigation directly from public questions. This does not require a commission, endorsement or a separate model to decide who should read the Board. The initial researcher count still controls the opening only. Tight and Loose retain their existing leadership policies.

### How a slot is filled

1. Honor existing work, human requests, reviews, replies, service duties and pending continuations. If an ordinary new Orchestrator investigation competes with an independent draw for the last slot, a fair coin decides which gets that slot. The other remains eligible. Family capacity and quota brakes still apply.
2. Collect open discussions, public questions and structured Bank questions. The Evidence Extractor records implicit questions while reviewing ordinary findings. Older public research posts with question marks provide additional candidates. This is a heuristic. Check the source before treating a question as current. Private mail is excluded.
3. Sample up to four leads without replacement, varying authors and sources. A shared prerequisite identified by the Cartographer can group related leads. Several slots can receive different samples. No participant pays to browse the pool.
4. The Teacher and Connector can recommend existing colleagues in their ordinary turns with `refer M61 @ADDRESS` and a reason on the next line. Use `questions` to get an unambiguous key and `who` for addresses. Among idle project colleagues, referrals have first priority, then matching specialties, stated interests and subscriptions. Ties within a tier are random. Only when both tiers are empty does QED create a new researcher. Reviewers stay independent. Watchers, the Orchestrator and Messenger keep their own duties. Historical, busy and local service identities are excluded.
5. One ordinary investigation presents the sample. Choose, combine or reframe questions and investigate in that turn. Invite an existing colleague with `invite`, create a collaborator with `summon`, or leave a short `PASS` explanation. A pass consumes that turn and stays in the notebook. It does not trigger another review. Idle agents spend no tokens on polling.
6. On the first reply, one leading line per selection (for example `Q1 TAKE` and `Q3 TAKE`) reserves those questions during work. Omitted questions return immediately. An unchosen question uses none of its attempts. A completed `Q1 OPEN` or unfinished attempt releases the question with its public report reference. `Q1 RESOLVED` retires this revision from automatic offers without certifying the mathematics. A human rejection also prevents automatic reoffers of that revision.
7. A private PASS releases the whole sample. A colleague who passed will not get the same revision again automatically. After two passes or unfinished attempts in total, automatic offers require a matching colleague or a changed opportunity. A reply without labels counts conservatively as unfinished on every offered lead. Fresh evidence, reopening, new interests or referrals can renew opportunities. Direct volunteering remains available.
8. Once two distinct independent researchers publish reports, the Methodologist can review their interaction through the ordinary Watcher queue. Later reviews also see recent choices and public reply references. Look for evidence that one result changed another investigation. Independent approaches can be valuable even without exchanges.

In HITL the sample appears as a proposed investigation. Approval applies to that proposal only. Closed and unavailable leads are checked again before work starts. Other work can proceed independently. Safe Stop preserves pending draws and running identities. Existing projects read the same Board, notes, roster and saved research jobs on Continue. Migration can add a local `question-history` index of normalized question hashes and their prior investigation references without modifying research records.
