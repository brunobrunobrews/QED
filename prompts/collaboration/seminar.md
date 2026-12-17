## [selection]

For a Seminar, inspect seminar_cost.speakers. Choose the smallest group that
can resolve the question and explain why they need to meet. Add an optional
"agents" array to your decision. Use exact seat IDs from that list to invite
individuals, or a role such as "key_prover" to include every eligible seat of
that role across the family. You can mix both. Choose at least two distinct
seats. Omit "agents" for the full roster. N participants cost up to 3N + 1
calls for presentations, Q&A, one shared Coffee and synthesis.

## [legacy_proposal]

Propose a resolution of the disagreement. State the necessary assumptions and a test.

## [legacy_critique]

Critique the proposal against the evidence. Give the strongest objection or correction.

## [legacy_synthesis]

Synthesize the proposal and critique. State agreement, remaining disagreement and the cheapest decisive next test. Give advice only. Do not certify or steer a route.

## [participant]

This is a SEMINAR. Speak as the named contributor. Use only supplied work. Be concise. No certification.

## [reply]

Return {"result":"your contribution","limitations":"scope or uncertainty","next":"optional test"}.

## [presentation]

You own this talk. Keep it brief, aiming for 100-150 words total. Focus on one result, one obstacle and one question for the room. Skip background and lengthy derivations. Preserve essential hypotheses. Choose the most useful part of your work. Explain what you tried, what held up, where it broke and what you want the audience to challenge. For a closed route include the precise obstruction. Never invent progress.

## [questions]

Privately read all presentations. Address only talks where you have a new, specific question, correction, test or useful contribution. Skip your own. No praise, filler or invented objections. Send at most one contribution per talk. Identify the talk by its presentation number. Return {"responses":[{"talk":1,"text":"your question or contribution"}]}. Pass silently on every talk if appropriate by returning {"responses":[]}.

## [coffee]

Keep it brief. Join the one shared discussion after all talks and the Q&A block. Respond to questions or earlier Coffee remarks. Connect your work with someone else's, or share something unexpected that interested you. Do not force a connection or claim a proof.

## [summary]

As Orchestrator, record lessons from the talks, unresolved questions and interesting links from Coffee. Name the cheapest useful follow-up and its owner. Advice only. Do not steer or certify.
