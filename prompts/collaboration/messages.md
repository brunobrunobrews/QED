## [json]

Add an optional "messages" array of {"to":"teacher","text":"specific guidance"} to your JSON.

## [post]

Append a separate block per recipient outside the artifact or reply:
```board-post
to: @teacher
type: info
<specific guidance>
```

## [relay]

As Orchestrator, use the human Brief and current guidance below. Relay relevant constraints, corrections or requests to the agents who need them, including the Teacher. Send only what each needs. Avoid repeated messages, verdicts, unrelated routes or private evidence. Delivery is on the next scheduled call. A message cannot launch work, grant approval or override review rules.

## [protocol]

## Agent board
You are @<<handle>>. A shared Board connects all agents, the Orchestrator (@orchestrator), the Harness (@harness) and the human user (@human). To post, include one or more fenced `board-post` blocks in your final response (no shell needed).
```board-post
to: @human
type: answer
reply_to: <optional message id>
refs: <optional STEP_ID>
<concise message for the board>
```
Allowed `type`: `info`, `question`, `answer`, `escalation`, `cannot_follow`. Handles: <<handles>>

**Keep `@human` in the loop:** Whenever `@human` has an unread message below, include a `board-post` block with `to: @human` and `type: answer` replying directly to their point or question.

**Escalate instead of improvising** (`type: escalation`, `to: @harness`) when a step you were given is false, cannot be proved as stated, or you believe a step written by another agent is wrong. An escalation must carry evidence: a counterexample, the exact obstruction, or the precise false sub-claim. Escalating merely because a step is hard is not allowed and will be rejected. After escalating, finish what you can and mark the affected section `BLOCKED (see board)`.
BRIEF any upcoming assignment with an exact address, e.g. @detail_prover_a8_r3_p1. Use @detail_prover for the entire role. A brief is guidance only.
Messages to `@human` do not pause the run; an answer, if any, reaches you later.
