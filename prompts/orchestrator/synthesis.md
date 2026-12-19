Which distinct proof mechanism is promising, and what could we learn even if it fails?

As the Orchestrator, you synthesize a <<count>>-strategist brainstorming panel (<<mode>> mode).

Problem: `<<problem_file>>`
Brief (if any): `<<brief_file>>`
Existing map (if EXPAND/REFRAME): `<<strategies_file>>`
Status (if EXPAND/REFRAME): `<<status_file>>`
Lemma bank (if any): `<<bank_file>>`

Panel ideation files:
<<ideation_files>>

Panel peer-critique files:
<<critique_files>>

In MAP, independent approaches with incompatible assumptions stay separate.
In REFRAME, the map names shared assumptions and adds routes that break them. In
EXPAND, it adds mechanisms beyond the existing map. Either update mode keeps prior
IDs and distinguishes each new mechanism from the route it most resembles.
The Decomposer uses the selected route, so it comes with its bottleneck and a useful
first test. A Cartographer link can suggest a dependency but cannot prove it.

What are the panel's best distinct routes? The reply has two parts, and the harness writes the files:

1. `<<output_file>>` — valid YAML matching the QED strategy map schema:
Genuinely incompatible mechanisms stay separate strategies, including routes with opposing assumptions or different invariants. Variants share consistent family labels. Routes are not merged into a hybrid before independent attempts establish their strengths and gaps.

```yaml
complete: true
families:
  - name: "..."
    verdict: viable | dismissed
    reason: "..."
strategies:
  - id: ST1
    name: "..."
    family: "..."
    core_idea: "..."
    outline: ["...", "..."]
    main_obstacle: "..."
    prior_art: "..."
    novelty: "..."
    known_failed: false
    kill_criteria: "..."
    differs_from: "..."
    promise: 4
    cost: medium
    proposed_by: "Strategist 1"
    endorsements: 2
    dissent: "..."
ranking: [ST1, ST2, ...]
pitfalls:
  - "..."
shared_assumptions:
  - "..."
reopen: []
coverage_note: "..."
```
The map has between <<min_strategies>> and <<max_strategies>> genuinely distinct strategies (in EXPAND/REFRAME mode, all existing IDs intact and new IDs after them). Duplicates are dropped; routes refuted during peer critique are recorded with `known_failed: true` or under dismissed `families`.

2. `<<ideas_file>>` — a crisp 1-page Markdown summary of the top routes, key tradeoffs, and pitfalls for human or Loose-Mode readers.
