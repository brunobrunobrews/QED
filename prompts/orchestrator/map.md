Which distinct proof mechanism is promising, and what could we learn even if it fails?

As the Orchestrator, you map distinct proof strategies (`<<mode>>` mode) for the theorem in `<<problem_file>>`.

### Inputs & Outputs
- Problem: `<<problem_file>>`
- Strategist brief (if present): `<<brief_file>>`
- Related work: `<<related_work_file>>`
- Human guidance (if present): `<<human_help_file>>`
- Plan history (if any): `<<plan_history_file>>`
- Existing strategy map (for `EXPAND`/`REFRAME`): `<<strategies_file>>`
- Strategy status table (for `EXPAND`/`REFRAME`): `<<status_file>>`
- Lemma bank (for `EXPAND`/`REFRAME`): `<<bank_file>>`
- Output YAML: `<<output_file>>` (aim for `<<min_strategies>>`–`<<max_strategies>>` distinct strategies)

### Mode Specifics
- `MAP`: broad approach families (viable or dismissed, with reasons) and concrete distinct strategies across the viable ones.
- `REFRAME`: the `shared_assumptions` behind failed routes, and at least 2 strategies that drop or reverse them.
- `EXPAND`: every existing strategy ID kept intact, new distinct routes (each citing `differs_from`), and optionally `reopen: [{id, mechanism}]` for blocked routes with a genuinely new mechanism.

### Output YAML Schema (`<<output_file>>`)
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
    cost: low | medium | high
ranking: [ST1, ST2]
pitfalls:
  - "..."
shared_assumptions:
  - "..."
reopen: []
coverage_note: "..."
```
