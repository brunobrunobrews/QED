# Editing QED prompts

Start with [the Hybrid Orchestrator](hybrid/orchestrator.md) and [the handbook](hybrid/handbook.md) for Hybrid. To change what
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

For questions arising outside an assignment, edit [Residency](shared/residency.md) and
[private reviews](shared/private_review.md). The [investigation instructions](investigations.md)
cover commissioning a test with a source ID. See the [Hybrid map](../docs/hybrid-map.svg).

An optional independent reading uses the isolated [independent Strategist](shared/planning.md)
section. The Harness builds the input from the theorem and verified local Bank statements.
The commissioned reader receives no question supplied by the Orchestrator.

## What a Hybrid turn sees

Every Hybrid turn, the Orchestrator's included, is one prompt in three parts, built by
`prompt` and `assemble` in [hybrid_commands.py](../code/hybrid_commands.py):

1. **The question.** The role's standing question from [questions](hybrid/questions.md),
   the turn's own question and its material: the theorem, the Brief, the inputs, the
   latest answers, the last four exchanges, recent notebook pages, the 30 latest Board
   messages to the seat's address or role, the human's availability, the Teacher's
   account, capacity and recent family results. The Orchestrator also receives the
   programme snapshot ([hybrid_chair.snapshot](../code/hybrid_chair.py), with Tight's live
   state from [pipeline_advice](../code/pipeline_advice.py)) and the family's open work.
2. **What answers it.** The return rules in [questions](hybrid/questions.md): `return`,
   or `review` for a private check.
3. **Reference.** The [handbook](hybrid/handbook.md), [human help](hybrid/help.md) when a
   human is available, the residency or focused-prover note for provers, the seat's
   address, and the [Orchestrator](hybrid/orchestrator.md) or a [watch](hybrid/watch.md)
   section by role.

While the turn runs, the `live` section of [help](hybrid/help.md) explains the mailbox.
Nothing else is appended. Every Hybrid call goes through `hybrid_engine.ask`.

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
| Loose proof loop | [Key Prover in Loose mode](loose/loose_prover.md), [methods](guides/loose_math.md), [revision](loose/revisions.md), [Safe Stop](loose/loose_prover_context.md), [Loose Verifier](loose/loose_verifier.md). The independent referee is also used for standalone candidates and polished drafts. |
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

## Research delegation

[Shared project instructions](shared/research_projects.md) define proposals, checkpoints,
funding, transitions and Connector review. In Hybrid, colleagues start
consultations, investigations and child projects with `qed` commands ([handbook](hybrid/handbook.md)). [Loose execution](loose/loose_prover.md)
is the Key Prover in a persistent session. Its filename is retained for compatibility.


## Hybrid institution

Public Hybrid turns combine the standing question in [questions](hybrid/questions.md), the current evidence and stopping condition, and the [handbook](hybrid/handbook.md). The [Orchestrator](hybrid/orchestrator.md), [watchers](hybrid/watch.md) and [command help](hybrid/help.md) supply role-specific material. Private review gets only the mathematical packet and its answer format. Tight and Loose keep their own prompts.
