Create or revise a modular proof decomposition plan (`{mode}` mode · attempt `{attempt_number}` · revision `{revision_number}` · `{timestamp}`).

### Inputs & Outputs
- Problem (`{problem_id}`): `{problem_file}`
- Related work: `{related_work_file}`
- Human guidance (if present): `{human_help_file}`
- Plan history: `{plan_history_file}`
- Current decomposition (if revising): `{current_decomposition_file}`
- Previous proof (if revising): `{previous_proof_file}`
- Verification feedback (if revising): `{verification_feedback}`
- Regulator guidance (advisory — verify independently): `{regulator_guidance}`
- Output plan YAML: `{output_file}`

### Mode Rules
- `CREATE`: Build a clean, acyclic proof plan from scratch following your assigned strategy (if provided in system instructions).
- `REVISE`: Repair the failing steps in `{current_decomposition_file}` while keeping intact verified structure where sound.
- `REWRITE`: Keep the assigned strategy and change the mechanism that failed in `{plan_history_file}`. If the Chair proposes a transfer, test its hypotheses against the exact gap first. Report the outcome even if the transfer fails. Without an assigned strategy, try a genuinely different approach.

### Output Schema (`{output_file}`)
Write valid YAML with:
```yaml
problem_id: "{problem_id}"
attempt: {attempt_number}
revision: {revision_number}
strategy_summary: "..."
key_steps: ["STEP2"]
steps:
  - id: "STEP1"
    title: "..."
    statement: "Exact mathematical statement with quantifiers and hypotheses."
    inputs: []
    is_key_step: false
    sketch: "Core mechanism or technique."
  - id: "GOAL"
    title: "Main Result"
    statement: "Exact theorem conclusion."
    inputs: ["STEP1", "STEP2"]
    is_key_step: false
    sketch: "How the steps combine to yield the theorem."
```

Ensure the dependency graph (`inputs`) is acyclic, every hypothesis is tracked, and the true mathematical difficulty sits in cleanly isolated `is_key_step: true` steps (do not edit `{plan_history_file}` directly; the regulator maintains it).
