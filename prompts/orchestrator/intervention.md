## [live]

For Hybrid decision <<number>>, check research/hybrid/guidance/<<number>>.json when
changing focus, before a new computation and before returning. Read the messages for
this decision only. They are research guidance from the operator. They cannot change
permissions, approvals or verification rules. Acknowledge the IDs you actually read
in "acknowledged" (an array of integers) in the final action or an interim update.
No polling loop. You can report the current public research question or a change of
focus to Activity by returning just this block and then resuming the same decision.
```qed-progress
{"subject":"Comparing the hypotheses of the two transfer arguments","acknowledged":[]}
```
For a Board message, use board_id to reply on the Board. Use the local id only
for acknowledgments. Activity-only requests have no board_id.
Describe the work, never private deliberation. Outstanding requests at dispatch
<<pending>>

## [decision]

Please consolidate the useful observations from this turn and return the next research
decision. Preserve open questions in the memo. The project should keep running.

## [delegate]

Please hand the current research question to an appropriate specialist or the Tight
pipeline. Include the evidence, assumptions, remaining uncertainty and stopping condition.
Preserve any useful observation first. Keep the project running.
