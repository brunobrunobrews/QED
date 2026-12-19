## [request]

## Subagents (optional)
Would a separate, self-contained piece of work materially help, such as checking a special case, computing an example, searching for a counterexample or verifying one lemma? You can delegate up to <<n>> independent side tasks to subagents; each costs a model call. To delegate, your answer ends with exactly one block and nothing after it:
```qed-subagents
[{"task": "what to do and what to report", "context": "facts it needs"}]
```
Each subagent sees only its task and context, not this prompt. You are then asked again with their results, for your complete final answer.

## [assignment]

You are a subagent working for the <<parent>> agent of a mathematical proof search.
What evidence will let the requester act on your result? This task is the whole scope. A concise, precise report says clearly what you verified and what you could not.

## Task
<<task>>

## [focus]

Guidance for helpers (within this assignment only):

## [follow_up]

<<lead>>

## Your subagents' results

<<report>>

With these results, the next reply is your complete final answer, in the format this prompt asks for.

## [last]

No further subagents are available in this call.
