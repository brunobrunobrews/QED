# Editing QED prompts

## Where prompts live

| Folder | What it holds |
| --- | --- |
| `agents/` | One file per agent's own task, plus `roles.md` (each role's one-paragraph specialty, used in every mode) |
| `hybrid/` | Hybrid turns: standing questions, watcher jobs, help, opening and handbook |
| `orchestrator/` | Orchestrator decisions, maps and reviews |
| `tight/`, `loose/` | The Tight pipeline stages and the Loose proof loop |
| `shared/` | Text several agents and modes share: records, Bank, investigations, planning, private reviews |
| `collaboration/` | Addresses, the Board, messages, dialogue and seminars |
| `guides/` | Mathematical and strategy guides |
| `standalone/` | The separate verifier in `verify/verify.py` |

An agent's prompt is assembled from several of these. For example, a Hybrid Cartographer turn gets
`agents/roles#cartographer`, `hybrid/questions#cartographer` and `hybrid/watch#cartographer`; the Tight and
Loose Cartographer gets `agents/cartographer.md`.

## How a prompt is written

Every prompt follows the same shape, so an agent reads its goal first and its rules as facts:

1. **The question first.** A prompt or section opens with the question the agent answers
   ("Which relationships between claims are we getting wrong?"), not an order ("Map dependencies").
2. **What answers it, as description.** Context, constraints and evidence standards are statements of
   fact ("Similar wording is no evidence of necessity", "A failed search proves nothing"). What the agent
   may do is an option ("You can ask @teacher…"). A hard limit is still stated plainly ("Scheduling is
   outside this map"); it just isn't phrased as a command.
3. **The reply as an interface.** Output formats are described ("The reply is a JSON object with…",
   "The report ends with the line `Overall Verdict: PASS` or `Overall Verdict: FAIL`").
4. **Reference last.** Paths, field lists and examples come after the question and its answer.

Identity is a description ("As the family Cartographer, you…"), and there is no second identity in the same
call. Each sentence carries one rule; a rule appears once per assembled prompt.


Start with [the Hybrid Orchestrator](hybrid/orchestrator.md) and [the handbook](hybrid/handbook.md) for Hybrid. To change what
the Orchestrator knows about the team, edit [agent specialties](agents/roles.md)
or [how Tight works](orchestrator/tight_pipeline.md). For addressing and
communication, start with [dialogue](collaboration/dialogue.md). The
[live reply instructions](collaboration/live_reply.md) cover threaded answers
from working agents and the Hybrid Orchestrator.

For optional Tight work in a standalone Loose round, see the [lead's request
format](loose/research.md), [assignment context](loose/assignment.md) and
[instructions for returned evidence](loose/research_results.md).

[Methodologist](agents/methodologist.md) governs retrospective reviews. [Observation guidance](shared/observe.md)
lets research agents submit process notes. Private JSON calls use the observation field in
[private reviews](shared/private_review.md). The Methodologist reports avoidable work and trade-offs.

Working calls in Tight and Loose get one line per capability from the
[capability index](shared/index.md). Each line names the block and its fields. The
full section is returned when an agent sends a `qed-help` block with the topic
(`code/agent_workspace.py`, `HELP`). Edit the full sections for detailed rules and the
index for what every call sees. Private calls without tools still receive the full text.

For questions arising outside an assignment, edit [Residency](shared/residency.md) and
[private reviews](shared/private_review.md). The [investigation instructions](shared/investigations.md)
cover commissioning a test with a source ID. See the [Hybrid map](../docs/hybrid-map.svg).

An optional independent reading uses the isolated [independent Strategist](shared/planning.md)
section. The Harness builds the input from the theorem and verified local Bank statements.
The commissioned reader receives no question supplied by the Orchestrator.

## What a Hybrid turn sees

Public research turns use `prompt` and `assemble` in [hybrid_commands.py](../code/hybrid_commands.py).

1. **The question.** The role’s standing question from [questions](hybrid/questions.md), the current work, theorem, Brief and relevant inputs. A specific incoming question travels with its turn even when it has left the latest mail page. Continuations include the recent exchange and replies. The Orchestrator also sees current work and Tight’s position.
2. **What would count as progress?** The `return` section describes possible conclusions. Independent reviews have their own evidence and response format.
3. **Reference.** [Opening](hybrid/opening.md) introduces capabilities, the seat, leadership and prover latitude. Watchers also receive their [specialty](hybrid/watch.md). The full [handbook](hybrid/handbook.md) is available through `help`. The Orchestrator can use `help orchestrator` and `context` to find detailed records such as `context tight`, `context child_briefs` and `context previous`. All public research colleagues have `context teacher`, `context recent` and `history`.

### Provider continuity

The runner distinguishes a new question for a returning agent from retrying an interrupted call. [Provider sessions](../code/provider_sessions.py) scopes conversations by project and agent, verifies the model and permissions, and serializes access. For a warm Hybrid conversation, the opening question and new evidence still travel with the current mailbox. The same theorem, Brief, prior exchanges and reference can be omitted. Changing the orientation or losing the session restores the full prompt. Independent checks always receive their own evidence packet.

### Live files and earlier mail

[Hybrid help](hybrid/help.md) describes `inbox.json`, which every working call has in every mode (verifiers, the Regulator and private checks stay isolated). An agent asks by writing one `qed` command to `requests/NAME.qed` in its turn folder; the Harness answers under `answers.NAME` while the call runs, so lookups, calculations and checks cost no extra turn. `new` lists every message since the turn began, with its delivery receipt. Agents are asked to check it at the start, regularly and before replying, but choose when to read it. Such calls get no `qed-python`, `qed-help` or similar fence instructions; old fences are still answered. The inbox line itself is written by `qed_mailbox.py` (`INBOX`), because compact turns and retries look for it. The file goes away after that call. Reading the file does not acknowledge a message or resume a provider session.

Every mode records work with the same four `qed` records: `finding` (with `proof:` it is proposed to the Bank; only `verify` makes it verified), `checkpoint`, `note` and `observe`. Order rules (`investigations#orders`) and experiment rules (`orchestrator/research_review#experiments`) are sent only when they apply; otherwise `help investigate` in the live inbox, or a `qed-help` block in a decision call, returns them.

The latest page contains up to 30 Board posts addressed to the seat or its role. The `earlier` count and `older` lookup lead to older pages, for example `mail before M52`. Each page excludes the given ID, so a new arrival cannot shift the boundary. Earlier pages are available on demand. The Harness does not automatically send another batch. Public research agents without shell access can use the same lookup in a `qed` fence. Native Tight and Loose calls also receive unread guidance through their existing cursors.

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
| Family knowledge | [Teacher](agents/teacher.md), [Cartographer](agents/cartographer.md), [plan repairs](agents/cartographer_repairs.md), [Connector](agents/connector.md), [bank](shared/bank.md), [Evidence Extractor](agents/evidence_extractor.md) |
| Private work | [Review rules](shared/private_review.md), [Lemma Verifier](agents/lemma_verifier.md), [Adversarial Reviewer](agents/adversarial_reviewer.md), [Loose Researcher](agents/loose_researcher.md), [research output](shared/research_assignment.md) |
| Collaboration | [Addresses](collaboration/addresses.md), [Board replies](collaboration/board.md), [live inbox](collaboration/live_mail.md), [messages](collaboration/messages.md), [BRIEF, PING, INTERVIEW and POLLINATE](collaboration/dialogue.md), [SEMINAR](collaboration/seminar.md) |
| Survey and writing | [Literature Survey](agents/literature_survey.md), [Proof Writeup](agents/proof_writeup.md), [revision](agents/proof_writeup_revision.md), [Proof Summary](agents/proof_summary.md), [attachments](shared/attachments.md) |
| Shared behavior | [Residency on](shared/residency.md), [Prover Residency off](shared/focused_prover.md), [provider wrapper](shared/provider.md), [resume](shared/resume.md), [outgoing handoff](shared/handoff.md), [incoming handoff](shared/model_switch.md), [workspace check](shared/workspace_check.md) |
| Standalone verifier CLI | [Problem check](standalone/problem_check.md), [Judge](standalone/judge.md), [Structural](standalone/structural_verifier.md), [Detailed](standalone/detailed_verifier.md) |

## Editing safely

- Save Markdown as UTF-8. A heading like `## [presentation]` marks a named
  section. Keep its key and the field names intact. The surrounding headings
  in each section are part of the prompt.
- `<<name>>` inserts one value through [prompt_text.py](../code/prompt_text.py); every prompt uses it,
  including the Tight and Loose task templates. Braces, JSON and LaTeX are always literal text.
- Keep action names, JSON fields, Markdown fences, verification verdicts and
  saved artifact paths consistent with their parsers. Changing prose cannot
  enable a disabled tool or change a permission.
- Changes affect newly assembled prompts. Running calls, cached decisions and
  recorded work retain their original inputs. The generated project files
  `strategist_brief.md` and `proof_effort_summary.md` retain their established names.
- From the repository root, run `python -m unittest discover -s code -p test_prompt_text.py`
  in the QED environment to check the editable sections and rendered assignments.

[Research ownership and Safe Stop Now](shared/investigations.md) contains proposal, authority, team, promotion, review and live message sections. The runner injects them where the corresponding capability is enabled.

## Research delegation

[Shared project instructions](shared/research_projects.md) define proposals, checkpoints,
funding, transitions and Connector review. In Hybrid, colleagues start
consultations, investigations and child projects with `qed` commands ([handbook](hybrid/handbook.md)). [Loose execution](loose/loose_prover.md)
is the Key Prover in a persistent session. Its filename is retained for compatibility.


## Hybrid institution

Public Hybrid turns combine [questions](hybrid/questions.md), current evidence and the short [opening reference](hybrid/opening.md). [Watchers](hybrid/watch.md) also receive their specialty. The [handbook](hybrid/handbook.md), [Orchestrator reference](hybrid/orchestrator.md) and [command help](hybrid/help.md) are available on demand. Private review gets only the mathematical packet and its answer format. Tight and Loose keep their own prompts.

## Research network

[Network help](hybrid/network.md) supplies the live inbox reminder and the command reference.
[Messenger](hybrid/messenger.md) translates Board questions into a constrained read, reminder,
clarification or one forward. [Role questions](hybrid/questions.md) introduce intellectual
perspectives. The [network guide](../docs/research-network.md) describes exposure and migration.
