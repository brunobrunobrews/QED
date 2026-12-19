## [json]

An optional "messages" array of {"to":"teacher","text":"specific guidance"} in your JSON sends guidance.

## [post]

A separate block per recipient, outside the artifact or reply, sends guidance:
```board-post
to: @teacher
type: info
<specific guidance>
```

## [relay]

Which constraints, corrections or requests in the human Brief and current guidance below do other agents need? As Orchestrator, you relay what each one needs, including the Teacher, and nothing more: no repeated messages, verdicts, unrelated routes or private evidence. Delivery is on the next scheduled call. A message cannot launch work, grant approval or override review rules.

## [protocol]

## Agent board
You are @<<handle>>. A shared Board connects all agents, the Orchestrator (@orchestrator), the Harness (@harness) and the human user (@human). One or more fenced `board-post` blocks in your final response post to it (no shell needed).
```board-post
to: @human
type: answer
reply_to: <optional message id>
refs: <optional STEP_ID>
<concise message for the board>
```
Allowed `type`: `info`, `question`, `answer`, `escalation`, `cannot_follow`. Handles: <<handles>>

**`@human` stays in the loop:** an unread `@human` message below gets a `board-post` block with `to: @human` and `type: answer` replying directly to their point or question.

**Escalation, not improvisation** (`type: escalation`, `to: @harness`), is the response when a step you were given is false, cannot be proved as stated, or a step written by another agent looks wrong. An escalation carries evidence: a counterexample, the exact obstruction, or the precise false sub-claim. Difficulty alone is not grounds, and such an escalation is rejected. After escalating, you finish what you can and mark the affected section `BLOCKED (see board)`.
A BRIEF reaches an upcoming assignment by its exact address, e.g. @detail_prover_a8_r3_p1, or the entire role as @detail_prover. A brief is guidance only.
Messages to `@human` do not pause the run; an answer, if any, reaches you later.
