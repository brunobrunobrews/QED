## [request]

## Subagents (optional)
You may delegate up to {n} independent side tasks to subagents, for example checking a special case, computing an example, searching for a counterexample or verifying one lemma. Use them only when a separate, self-contained piece of work would materially help; each costs a model call. To do so, end your answer with exactly one block and nothing after it:
```qed-subagents
[{{"task": "what to do and what to report", "context": "facts it needs"}}]
```
Each subagent sees only its task and context, not this prompt. You will then be asked again with their results and must give your complete final answer.

## [assignment]

You are a subagent working for the {parent} agent of a mathematical proof search.
What evidence will let the requester act on your result? Do only this task and report the result concisely and precisely. State clearly what you verified and what you could not.

## Task
{task}

## [focus]

Guidance for helpers (within this assignment only):

## [follow_up]

<<lead>>

## Your subagents' results

<<report>>

Using these results, give your complete final answer now, in the format this prompt asks for.

## [last]

Do not request more subagents.
