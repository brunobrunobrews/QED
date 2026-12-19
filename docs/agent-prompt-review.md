# Agent prompt review

16 December 2026 · Tight, Hybrid and Loose · Findings and proposed changes

The central problem is what gets an agent's attention. The Hybrid Orchestrator repeatedly sees the state of one optional proof method, yet an agent can miss a colleague's correction while working. The shared prompt should make one behavior explicit and leave the research choices to the agent.

## 1. Make checking the inbox the only standing instruction

**Current behavior.** The Harness refreshes a temporary `inbox.json` roughly every 650 ms during supported calls. The Hybrid and guided prompts give its location and ask “What changed between substantial steps…?” A file update cannot make a running model read it. The separate operator prompt explicitly says to check `board/live/…` and to use only that inbox. A pipeline participant can receive both sets of guidance.

**Proposed wording for agents with live access**

> Check your inbox at the start of this turn, regularly as you work, before and after long computations, and before replying or handing off.

The current inbox path belongs beside that sentence on every turn, including retries. Regular checks happen during useful work. A busy polling loop would waste calls. Where shell access is unavailable, the Harness should deliver pending changes at the next turn and make that limitation clear.

- Give each agent one authoritative view of human direction, colleague messages, replies and applicable checkpoint notices. Preserve recipient and access boundaries.
- Distinguish new messages from previously read ones. An updated file, a read, an acknowledgement and a reply are four different events.
- The newest 30 addressed posts form one page. `older` points to `mail before M…`. Older pages are available on request and never arrive automatically. A burst of messages can bury an unread instruction.
- Keep independent readings isolated. A reviewer's inbox must respect its evidence restrictions.

The shared prompt can express research goals as questions, capabilities as options, and required output formats as interface descriptions. Stage-specific evidence and verification requirements still apply.

Sources · [Live inbox](../code/hybrid_tool.py) · [Hybrid and guided wording](../prompts/hybrid/help.md) · [Operator inbox](../prompts/collaboration/live_mail.md) · [Mailbox paging](../code/hybrid_commands.py)

## 2. Make Tight context available on demand in Hybrid

**Current behavior.** The Hybrid Orchestrator automatically receives `tight` on opening and subsequent turns. It describes whether a strategy map exists, whether progress has stagnated, what is waiting, and each slot's status, strategy and resume point. This helps the Orchestrator decide whether a Tight pipeline could start or resume. It also gives Tight recurring attention even when the current question has nothing to do with it. Ordinary Hybrid colleagues do not receive this field.

**Desired behavior.** Keep `context tight` available to the Orchestrator. Omit the automatic snapshot and avoid computing it merely to assemble the default prompt. A real event such as a blocked pipeline, a human request or a returned result can carry the relevant change and a link to details. The current work list can still identify a running pipeline. Tight's own stages retain their required inputs.

Sources · [Prompt and lookups](../code/hybrid_commands.py) · [Pipeline snapshot](../code/pipeline_advice.py)

## 3. Explain what the Teacher knows

**Current behavior.** `teacher_account` refers to the Teacher's written account of the family's research. `available` means an account exists with no stale flag. It says nothing about whether the Teacher is online, whether the account covers every recent finding, or whether its claims are verified. The field is absent before an account exists. A refutation or a change to a previously verified Bank entry can mark it `stale`.

The Orchestrator receives the label without the substance. Colleagues with access to `context teacher` can retrieve the account, including its sources and creation time.

**Recommendation.** Make the account discoverable through `context teacher`. When a finding changes a decision, surface the change, its evidence and the affected question. Warn when a previously relied-on account may be stale. Repeating `available` contributes little. A returning Orchestrator would benefit more from a short account of what changed since its last sitting.

Sources · [Teacher publication and invalidation](../code/hybrid_evidence.py) · [Account lookup](../code/hybrid_commands.py)

## 4. Reduce repetition without losing continuity

| Area | Current deficiency | Proposed direction |
|---|---|---|
| First turn | The command list tells agents what they can invoke, with little guidance on which colleague could help. | Lead with the research question, relevant evidence, identity and a short explanation of nearby expertise. Keep detailed syntax in help. |
| Later turns | Hybrid can omit unchanged orientation. Tight reconstructs stage instructions and Loose repeats the Brief and ideas references during revisions. | Send the current question, changed evidence, applicable constraints and inbox path. Restore the complete context after a session loss or model change. |
| Session boundaries | Workspace research, restricted consultations and standalone Board replies can have separate histories for the same colleague. | Carry permitted findings and unresolved questions through a notebook or explicit handoff. Keep private transcripts and blind reviews separate. |
| Prompt maintenance | Compact turns and interrupted-call recovery recognize literal headings and inbox wording. Editing the prose can silently disable compression or lose the current inbox path. | Track stable context, changes and the mailbox as separate fields before rendering the prompt. |

Sources · [Session handling](../code/provider_sessions.py) · [Interrupted calls](../code/model_runner.py) · [Tight stage guidance](../code/decomposition_prover.py) · [Loose revisions](../code/loose_prover.py)

## Checks for a future implementation

- Open and resume a Hybrid sitting with an existing Tight map. The default prompt contains no Tight snapshot. An explicit `context tight` still returns it.
- Compare a missing, available and stale Teacher account. The recipient can tell what changed and how to inspect the evidence.
- Send 35 messages during one turn, including an early correction. Every unread message remains discoverable without duplicate replies.
- Resume a call after its temporary inbox has been replaced. Check that only the active path appears in the new instructions.
- Compare a returning prover, a model replacement and an independent verifier. Each receives the evidence appropriate to its session and permissions.
