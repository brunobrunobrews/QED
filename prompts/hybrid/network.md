## [inbox]
Check your inbox while working and before responding. Verify new lemmas directly via `verify`, and add a question to the Question Queue via `propose` or `open_question:` inside `finding` when its answer would change a proof plan. Use `questions` to browse curated open leads.

## [settled]
`listen settled current --wake` or `listen settled 12 17 --wake` followed by a reason watches the selected unfinished investigations through completion, failure or withdrawal. This is one-shot. `--unless-peer` suppresses delivery if a selected investigation asked or invited another agent directly or initiated a peer investigation.

## [operations]
- `questions` lists the curated Question Queue (Q-IDs, track tags, statuses, dependencies, and open leads).
- `tracks` lists all active Track Contracts (phase, bridge status, checkpoint budget, stall count) and retired approaches.
- `paper search QUERY`, `paper arxiv:ID [--find TEXT|--offset N]`, or `paper https://URL` directly searches arXiv and reads cached HTML/LaTeX/PDF text for targeted lookups (workers and `literature_survey` only).
- `literature` with `question:` and `context:` summons the isolated Deep Literature & Obstruction Auditor for broad multi-paper surveys (e.g., mapping known barriers during `probe` or finding new techniques for a `PIVOT`).
- `verify` with `statement:`, `proof:`, and optional `check:` (self-contained Python verification script executed in QED's isolated sandbox before blind Referee review) verifies a lemma or finite counterexample directly.
- `propose` with `question:` (and optional `why:`, `depends:`, `track: T1` or `track: fresh`) adds a concrete lead to the Question Queue (follow-ups inherit your investigation's track by default unless marked `track: fresh`).
- `track open|bridge|target|verdict|assign` manages Track Contracts (see `help track`).
- `disposition Q1 STATUS REF` (followed by reason) updates a question's scheduling status (`resolved`, `superseded`, `duplicate`, `blocked`, `reopened`). The Synthesizer curates the full queue; authors or any colleague citing a verified Bank ID may settle leads.
- `refer Q1 @ADDRESS` (followed by reason) recommends an idle colleague or `@immune` for an open question.
- `antibodies` and `antibody present|opsonize|remember|pass` inspect and interact with Adaptive Immune Memory.
- `summon researcher` (or `key_prover` / `detail_prover`) with `question:` creates a colleague; `withdraw I…` and `revise I…` modify unstarted starts.
- `listen reply M1`, `listen claim L1`, `listen settled …`, or `listen at ISO-TIMESTAMP` creates personal notices (`--repeat`, `--wake`, `unlisten REVISION`).
- `ask @network` routes a question or runs a read-only map query (`what-if`, `without`, `requires`, `affects`, `gaps`, `alternatives`, `why`, `changed`, `compare`).
- `submit --depends L1,L2` with `proof:` submits a complete proof manuscript directly to the isolated Blind Referee Membrane (available to Explorers and the Attention Allocator; deduplicated while a submission is in review).
- `start project --mode hybrid --independent --panel 2` launches a sealed independent subproject with `question:`, `context:`, and `success:`.

## [sealed]
This inquiry has a separate evidence packet. Which conclusions follow from the supplied material alone? Local collaborators and fenced `qed` commands remain available. Shell, external search, live file inbox and shared workspace tools are unavailable. Use `mail` in a `qed` block to check correspondence.

## [dispositions]
Which open questions have newly verified lemmas already settled, or which two questions ask the same mathematics in different words? Use `disposition Q1 superseded L84`, `disposition Q2 duplicate Q1`, `disposition Q3 resolved L12`, `disposition Q4 blocked L15`, or `disposition Q5 reopened M20` with a concise reason on the next line. Dispositions control queue scheduling only and never certify mathematics.
```qed
disposition Q2 duplicate Q1
Both ask whether the same boundary coloring extends.
```

## [compact]
The review index supplies deterministic `telemetry` (including `tracks` budget/bridge/stall metrics) and recent work changes. Use `context review` for full incident packets, theorem and brief, or `board thread M123` for earlier reports. Focus strictly on process health, anti-fixation discipline, friction, and collaboration quality.

## [tracks]
Track Contracts keep long-running proof work anchored to the main theorem through shared sensory visibility rather than hard locks:
- `tracks` (read-only) lists active tracks (`phase`, `bridge_status`, `used_cycle/budget`, `stall_count`, `tension`) and retired approaches.
- `track open` *(any colleague)* opens a new track in `probe` (`bridge_status=untested`) with `title:`, `target:`, `leverage:` *(why `target` is strictly easier than the main theorem)*, `bridge:`, `kill:`, and `plan:`.
- `track bridge T1 plausible|verified|refuted|untested [L12 M45]` *(any colleague)* updates `bridge_status` with a concise reason on the next line. `refuted` marks the track `frozen` (down-weighted and annotated for bridge repair in peer sampling) and wakes the Orchestrator. Anyone may also pass `bridge:` to propose a repaired reduction and return the track to `probe`.
- `track target T1 refuted [L12 M45]` *(any colleague)* auto-freezes the track when the target/mechanism itself is refuted by a counterexample; pass `target:` and/or `leverage:` to repair and return to `probe`.
- `track verdict T1 promote|refine|pivot|retire [L12 M45]` *(Orchestrator)* records a portfolio decision with a reason on the next line. Promoting with an untested bridge or refining past `max_stalls` without bridge progress is allowed, but raises a sensory tension signal to the Methodologist and surfaces prominently in `STATE.md`. `pivot` requires `title:`, `target:`, `bridge:`, `kill:` (plus `leverage:`) for a replacement track; `retire` records the approach in the Graveyard.
- `track plan T1` *(any colleague)*, with the plan on the lines below, replaces the track's chain of claims to the theorem and its first missing step.
- `track beside T1 M110` *(Synthesizer or Orchestrator)*, with the reason on the next line, says that a report offered as work on the first missing step studied something else. The step then counts as untouched by it.
- `track assign Q5 T1` *(any colleague)* assigns an open question to a track (or `none` to clear). A lead without a Q-ID can be named by its `key` and joins the queue.
