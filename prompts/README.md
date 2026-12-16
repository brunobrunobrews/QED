# Editing QED prompts

Start with [Orchestrator](orchestrator.md) for Hybrid decisions. To change what
the Orchestrator knows about the team, edit [agent specialties](agent_roles.md)
or [how Tight works](orchestrator/tight_pipeline.md). For addressing and
communication, start with [dialogue](collaboration/dialogue.md). The
[live reply instructions](collaboration/live_reply.md) cover threaded answers
from working agents and the Hybrid Orchestrator.

For optional Tight work in a standalone Loose round, see the [lead's request
format](loose/research.md), [assignment context](loose/assignment.md) and
[instructions for returned evidence](loose/research_results.md).

[Methodologist](methodologist.md) governs retrospective reviews. [Observation guidance](shared/observe.md)
lets research agents submit process notes. Private JSON calls use the observation field in
[private reviews](shared/private_review.md). The Methodologist owns source inspection and proposals.

## What a Hybrid decision sees

1. [Workspace tools](shared/workspace.md), [Residency](shared/residency.md),
   [Teacher access](shared/knowledge.md) and [messaging](collaboration/dialogue.md)
   are assembled by [agent_workspace.call](../code/agent_workspace.py).
2. [The agenda and action schema](orchestrator.md) govern the decision.
   [Live guidance](orchestrator/intervention.md) covers operator requests and focus updates.
   Optional observations go to a separate [Methodologist](methodologist.md) review.
   [The Tight guide](orchestrator/tight_pipeline.md) includes the actual prover
   configuration, enabled specialists and each numbered Strategist's current lens.
3. [snapshot() in hybrid_chair.py](../code/hybrid_chair.py) supplies live data.
   The original theorem comes from the root project's `problem.tex`. The payload
   includes the human Brief, branches, routes, assignment descriptions, recent
   Teacher and Knowledge Bank records, the last eight Board posts, directed
   guidance, six recent decisions at most and the latest result.
4. The Harness adds [on-demand review instructions](shared/on_demand.md) and
   [helper instructions](shared/subagent.md) when enabled. A tool or consultation
   can return new evidence before the final decision.

A summon or independent branch uses [a bounded assignment](orchestrator/assignments.md)
and a specialty description. It does not implicitly run that agent's Tight stage.
A direct [Board question](collaboration/board.md) and a [family spending review](orchestrator/family.md)
use different prompts and output rules. Neither is a Hybrid decision.

## Which file to edit

| Work | Instructions |
| --- | --- |
| Family Orchestrator | [Family mandate](orchestrator/family.md), [review](orchestrator/research_review.md), [allowed actions](orchestrator/review_options.md), [supervision](orchestrator/supervise.md), [renewal](orchestrator/renewal.md), [pause challenge](orchestrator/reconsider.md) |
| Orchestrator decisions | [Route checkpoints](orchestrator/routes.md), [steering](orchestrator/steering.md), [operator controls](orchestrator/controls.md), [delegation](orchestrator/delegation.md), [child context](shared/subprojects.md) |
| Strategy map | [Solo map](orchestrator/map.md), [resume](orchestrator/map_context.md), [panel synthesis](orchestrator/synthesis.md), [strategy guide](guides/strategy.md) |
| Strategists | [Lenses](tight/strategist_lenses.md), [proposals](tight/strategist_ideate.md), [critique](tight/strategist_critique.md), [source packets](tight/panel_sources.md), [Loose ideas](loose/strategist.md) |
| Strategy Judge and Decomposer | [Judge](tight/strategy_judge.md), [Decomposer](tight/decomposer.md), [leads](tight/decomposer_context.md), [history](tight/route_history.md), [route exchange](tight/route_exchange.md) |
| Tight provers | [Mathematical guidance](guides/mathematics.md), [Key Prover](tight/key_prover.md), [Single Prover](tight/single_prover.md), [Detail Prover](tight/detail_prover.md), [repairs](tight/prover_patch.md), [key block integrity](tight/prover_context.md). The Detail Prover also receives the common single-proof format. |
| Tight review | [Structural](tight/structural_verifier.md), [Detailed](tight/detailed_verifier.md), [Escalation](tight/escalation_verifier.md), [screening](tight/verification.md), [pitfalls](tight/verifier_pitfalls.md), [Regulator](tight/regulator.md), [failure localization](tight/regulator_context.md) |
| Loose proof loop | [Loose Prover](loose/loose_prover.md), [methods](guides/loose_math.md), [revision](loose/revisions.md), [Safe Stop](loose/loose_prover_context.md), [Loose Verifier](loose/loose_verifier.md). The independent referee is also used for standalone candidates and polished drafts. |
| Family knowledge | [Teacher](teacher.md), [Cartographer](cartographer.md), [plan repairs](cartographer_repairs.md), [Connector](connector.md), [bank](shared/bank.md), [Evidence Extractor](evidence_extractor.md) |
| Private work | [Review rules](shared/private_review.md), [Lemma Verifier](lemma_verifier.md), [Adversarial Reviewer](adversarial_reviewer.md), [Loose Researcher](loose_researcher.md), [research output](shared/research_assignment.md) |
| Collaboration | [Addresses](collaboration/addresses.md), [Board replies](collaboration/board.md), [live inbox](collaboration/live_mail.md), [messages](collaboration/messages.md), [BRIEF, PING, INTERVIEW and POLLINATE](collaboration/dialogue.md), [SEMINAR](collaboration/seminar.md) |
| Survey and writing | [Literature Survey](literature_survey.md), [Proof Writeup](proof_writeup.md), [revision](proof_writeup_revision.md), [Proof Summary](proof_summary.md), [attachments](shared/attachments.md) |
| Shared behavior | [Residency on](shared/residency.md), [Prover Residency off](shared/focused_prover.md), [provider wrapper](shared/provider.md), [resume](shared/resume.md), [outgoing handoff](shared/handoff.md), [incoming handoff](shared/model_switch.md), [workspace check](shared/workspace_check.md) |
| Standalone verifier CLI | [Problem check](standalone/problem_check.md), [Judge](standalone/judge.md), [Structural](standalone/structural_verifier.md), [Detailed](standalone/detailed_verifier.md) |

The retired Verdict template lives in [archive](archive/). No agent loads it.

## Editing safely

- Save Markdown as UTF-8. A heading like `## [presentation]` marks a named
  section. Keep its key and the field names intact. The surrounding headings
  in each section are part of the prompt.
- `<<name>>` inserts one value through [prompt_text.py](../code/prompt_text.py).
  Keep JSON and LaTeX in these sections literal. The original task templates
  use Python format fields such as `{problem_file}` and doubled literal braces
  such as `{{` and `}}`. Preserve the convention of the section you edit.
- Keep action names, JSON fields, Markdown fences, verification verdicts and
  saved artifact paths consistent with their parsers. Changing prose cannot
  enable a disabled tool or change a permission.
- Changes affect newly assembled prompts. Running calls, cached decisions and
  recorded work retain their original inputs. The generated project files
  `strategist_brief.md` and `proof_effort_summary.md` retain their established names.
- From the repository root, run `python -m unittest discover -s code -p test_prompt_text.py`
  in the QED environment to check the editable sections and rendered assignments.

[Research ownership and Safe Stop Now](investigations.md) contains proposal, authority, team, promotion, review and live message sections. The runner injects them where the corresponding capability is enabled.
