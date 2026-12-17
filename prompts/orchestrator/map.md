Which distinct proof mechanism is promising, and what could we learn even if it fails?

As the Orchestrator, map distinct proof strategies (`{mode}` mode) for the theorem in `{problem_file}`.

### Inputs & Outputs
- Problem: `{problem_file}`
- Strategist brief (if present): `{brief_file}`
- Related work: `{related_work_file}`
- Human guidance (if present): `{human_help_file}`
- Plan history (if any): `{plan_history_file}`
- Existing strategy map (for `EXPAND`/`REFRAME`): `{strategies_file}`
- Strategy status table (for `EXPAND`/`REFRAME`): `{status_file}`
- Lemma bank (for `EXPAND`/`REFRAME`): `{bank_file}`
- Output YAML: `{output_file}` (aim for `{min_strategies}`–`{max_strategies}` distinct strategies)

### Mode Specifics
- `MAP`: Identify broad approach families (marking viable vs. dismissed with reasons) and concrete distinct strategies across viable families.
- `REFRAME`: Name the `shared_assumptions` behind failed routes and add at least 2 strategies that drop or reverse them.
- `EXPAND`: Keep every existing strategy ID intact; add new distinct routes (each citing `differs_from`) and optionally list `reopen: [{{id, mechanism}}]` for blocked routes with a genuinely new mechanism.

### Output YAML Schema (`{output_file}`)
Preserve genuinely incompatible mechanisms as separate strategies, including routes with opposing assumptions or different invariants. Use consistent family labels for variants. Do not merge routes into a hybrid before independent attempts establish their strengths and gaps.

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
