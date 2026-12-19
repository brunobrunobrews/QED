# Research network

[Architecture](architecture.html) · [Network flowchart](network-map.svg) · [Design notebook](hybrid-institution.md) · [Agent commands](../prompts/hybrid/network.md)

Tight advances through its proof stages. Hybrid gives researchers initiative and the Orchestrator responsibility for competing priorities. Loose starts from one lead Key Prover. All three use the same dispatcher for conversations, calls and linked work.

## Start and return

On a fresh Hybrid root the configured Strategists read a frozen problem and Brief alongside the Orchestrator. They can finish in any order. The family call limit still applies. Disable **Independent opening perspectives** before starting to skip the panel. Continue preserves completed readings. A child defaults to zero readers. Use `--panel inherit` or a number up to the configured panel size. In project YAML, `network.readings: [original, evidence, history]` adds established statements to the second seat and earlier Board material to the third. Text attachments are included in the original packet. If an attachment contains a proposed solution, that exposure remains.

The shared Board keeps open questions in their original discussions. A receipt describes delivery. A verified mathematical result needs a separate review. Use **Overview → Research Map** to follow claims, people, work, subscriptions, practices and gaps. Select a node to see its neighbours. The outline includes matches beyond the local drawing. Evidence history displays recorded revisions. Flow remains the live call view.

## Communication and initiative

- `ask @teacher` reaches an existing person. `invite family/IDENTITY` brings an eligible colleague from a linked project into the current discussion. The family directory supplies identities. The originating project stays in its current state.
- `summon key_prover` with a `question:` creates a new colleague. Add `specialty:` to describe a custom perspective. HITL gates the investigation. A retry reuses the original request.
- `community`, `practice` and `specialize` record a description. Supply `--replaces REVISION` to revise your entry. A community can request a local specialist via `--scope COMMUNITY_ID`. A local coordinator has ordinary researcher permissions.
- Ask `@network` in the Board. Messenger can translate a map query, forward the question to one colleague or register a passive reminder. A forwarding receipt leaves the original question open. Explicit commands avoid an interpretation call.
- `listen claim L2 --repeat` follows changes. `listen reply M41 --wake` requests a return turn. Dates need an explicit time zone. Finding subscriptions match literal text. Use Connector for conceptual matches. A stopped project processes overdue notices on Continue.
- The default communication setting adds at most one Messenger call and one specialist reply across the family. Disable **Separate communication slots** at the family root to share the normal research limit. Apply changes before launching. Neither lane bypasses brakes or provider limits.

## Conditional work

A researcher can request a blind reproduction of a disputed count from the original definitions.

```qed
start project --mode hybrid --independent --panel 2
question: How many equivalence classes satisfy the supplied boundary conditions?
context: [Include the definitions, inputs and binding human constraints.]
success: A reproducible enumeration with its normalization justified.
```

Keep expected answers out of the supplied text. QED omits automatic transfer of earlier discussions, checkpoints and recent findings for this option. The child remains linked for stop handling, approval and quota. This is evidence filtering. Shell access, shared disks and provider permissions still determine what a process can read. Use isolated review for a verdict.

```qed
argument L1 L2 L3 --confidence medium
conditions: none
proof: [Explain why L1 and L2 jointly imply L3, including the application to the actual objects.]
```

The returned R identifier can be checked via `verify R…`. Use `conditions: none` only if every assumption is already explicit in the referenced claims. A checked implication with additional free conditions stays out of conservative propagation. Changes to cited versions invalidate the application. A cycle needs an externally supported premise. A proposed alternative can be surveyed using `what-if L1 --exploratory`. Cartographer suggestions, similarity and historical links alone confer no proof status.

`what-if --all-active-succeed` uses explicit `--objective L…` links and lists unmapped investigations separately. `without L1` withdraws support in the scenario. Neither writes a verdict. `submit --depends L1,L2` pins dependencies to the submitted manuscript. A later revision puts this acceptance under review. Withdrawal retains the original report. Older proofs without recorded dependencies need a manual audit.

## Migration

Stop the project family. In the Research Map, expand **Upgrade an existing project family** and preview before applying. The offline equivalent from the checkout is

```powershell
.venv/Scripts/python.exe code/migrate_hybrid.py PATH_TO_PROJECT
.venv/Scripts/python.exe code/migrate_hybrid.py PATH_TO_PROJECT --apply
```

The migration follows reciprocal family links, preserves journal numbers, indexes earlier evidence and recovers named contributors from existing records. An old address recovers provenance, never an invented provider conversation. No model calls or project starts occur. The optional `--retrospective` flag with `--apply` queues additional extraction on the next run of each project. That can consume substantial quota. Closed children stay closed. Review model pins and quota brakes before Continue.

## OpenAI research profile

Use **Apply profile** in Research and quota while stopped. This overrides category and role choices and the current panel seats. The model setting is called **reasoning effort**. These are QED recommendations based on the [OpenAI model catalogue](https://developers.openai.com/api/docs/models), not measured performance on a particular theorem.

| Model | Effort | Roles |
|---|---|---|
| GPT-6.3 Astra | Extra High | Orchestrator, Strategists, Key Prover, Single Prover, Detailed Verifier, Adversarial Reviewer, Loose / Writeup Verifier |
| GPT-6.3 Astra | Max | Escalation Verifier |
| GPT-6.3 Astra | High | Teacher, Connector, Cartographer, Decomposer, Regulator, Strategy Judge, Researcher, Structural Verifier, Lemma Verifier |
| GPT-6.2 Sol | High | Detail Prover, Literature Survey, Proof Writeup |
| GPT-6.2 Sol | Medium | Evidence Extractor, Methodologist, Proof Summary |
| GPT-6 Luna | Low | Messenger |

## Implementation boundaries

The [notebook](hybrid-institution.md) includes longer-term design goals. Current network records remain in the project workspace. There is no separate OS-protected supervisor store. Community records and subscriptions do not execute arbitrary code. The map exposes local evidence revisions and a family directory. It does not reconstruct a full historical topology. The scenario engine follows recorded premises and checked applications. It does not prove that the records cover every route or infer mathematical equivalence from prose.
