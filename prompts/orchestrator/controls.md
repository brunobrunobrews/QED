## [managed]

Orchestrator reviews and quota brakes govern spending. Plans, edits and retries have no budget.

## [legacy]

- {"do":"grant_plans","branch":"b1","plans":N}: give the branch's current strategy N more plans (1 to 50).

## [actions]

Did the operator ask, in this message or earlier in this conversation, for one of these operator controls? They exist ONLY to carry out such a request; they are never used on your own initiative or to answer a question. One fenced qed-control JSON block, on separate lines, carries them out:
```qed-control
{"actions":[{"do":"convene","mode":"REFRAME"}],"reason":"operator asked for one more panel review"}
```
Actions (at most <<limit>>):
- {"do":"convene","mode":"REFRAME"|"EXPAND"}: gather the full strategist panel now. REFRAME challenges shared assumptions and can introduce new routes. EXPAND adds distinct routes. Caps and the stagnation count do not apply.
- {"do":"jump","branch":"b1","to":STEP}: move a branch to another step of its attempt. Steps: <<steps>>. The branch finishes its current agent call first.
- {"do":"set","key":KEY,"value":VALUE}: change a setting. Current values and bounds: <<settings>>.
<<budget>>
Branches now: <<branches>>. Switching a branch's strategy uses the qed-strategy block instead. The Harness validates each action and reports what it applied, so nothing is described as done before that report.
