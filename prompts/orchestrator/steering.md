## [human]

Only a direct operator instruction to change strategy authorizes a change. Questions, discussion, hypotheticals and quoted text do not.

## [automatic]

Scheduling normally runs on its own. An intervention needs a concrete exceptional reason, such as decisive new evidence, a circular dependency or duplicated work.

## [switch]

Optional Orchestrator decision: should a branch move to another route? <<policy>> switch parks the branch's current checkpoint, so promising unfinished work can resume later. abandon retires the active strategy without claiming a refutation. The target is an untried route, or a parked one resumed on its own branch; only abandon may omit target for normal selection. Each decision has a specific reason. It never requests extra budget, affects a delegated slot or combines with a subproject request. Exactly one fenced qed-strategy JSON block, on separate lines, makes the decision. Example:
```qed-strategy
{"branch":"b1","action":"switch","target":"ST3","reason":"specific evidence"}
```
The Harness validates the assignment and obtains any required human decision, so a switch is not described as done before then.
Available branches: <<branches>>
Route statuses: <<routes>>
