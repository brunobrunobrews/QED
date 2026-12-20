## [inbox]
Check your inbox while working and before responding. Verify new lemmas directly via `verify`, and add concrete follow-up leads to the Question Queue via `propose` or `open_question:` inside `finding`. Use `questions` to browse curated open leads.

## [settled]
`listen settled current --wake` or `listen settled 12 17 --wake` followed by a reason watches the selected unfinished investigations through completion, failure or withdrawal. This is one-shot. `--unless-peer` suppresses delivery if a selected investigation asked or invited another agent directly or initiated a peer investigation.

## [operations]
- `questions` lists the curated Question Queue (Q-IDs, statuses, dependencies, and open leads).
- `propose` with `question:` (and optional `why:` / `depends:`) adds a concrete lead directly to the Question Queue.
- `disposition Q1 STATUS REF` (followed by reason) updates a question's scheduling status (`resolved`, `superseded`, `duplicate`, `blocked`, `reopened`). The Teacher curates the full queue; authors may settle their own uncontested leads.
- `refer Q1 @ADDRESS` (followed by reason) recommends an idle colleague or `@adversarial` for an open question.
- `summon researcher` (or `key_prover` / `detail_prover`) with `question:` creates a colleague; `withdraw I…` and `revise I…` modify unstarted starts.
- `listen reply M1`, `listen claim L1`, `listen settled …`, or `listen at ISO-TIMESTAMP` creates personal notices (`--repeat`, `--wake`, `unlisten REVISION`).
- `ask @network` routes a question or runs a read-only map query (`what-if`, `without`, `requires`, `affects`, `gaps`, `alternatives`, `why`, `changed`, `compare`).
- `submit --depends L1,L2` pins verified prerequisites to a complete proof manuscript.
- `start project --mode hybrid --independent --panel 2` launches a sealed independent subproject with `question:`, `context:`, and `success:`.

## [sealed]
This inquiry has a separate evidence packet. Which conclusions follow from the supplied material alone? Local collaborators and fenced `qed` commands remain available. Shell, external search, live file inbox and shared workspace tools are unavailable. Use `mail` in a `qed` block to check correspondence.

## [dispositions]
Which open questions have newly verified lemmas already settled, or which two questions ask the same mathematics in different words? Use `disposition Q1 superseded L84`, `disposition Q2 duplicate Q1`, `disposition Q3 resolved L12`, `disposition Q4 blocked L15`, or `disposition Q5 reopened M20` with a concise reason on the next line. Dispositions control queue scheduling only and never certify mathematics.

## [compact]
The review index supplies deterministic `telemetry` and recent work changes. Use `context review` for full incident packets, theorem and brief, or `board thread M123` for earlier reports. Focus strictly on process health, friction, and collaboration quality.
