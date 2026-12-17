Does this arrangement of claims suffice to establish the theorem under its exact hypotheses?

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

### Handoff

Give every step a short, distinctive title naming the mathematical claim. These
titles identify assignments to other agents. Specify hypotheses, the target and
dependency IDs so another prover can work without your conversation. Mark only
the hard steps as key. In split mode the Key Prover writes those arguments and
the Detail Prover assembles them verbatim. The Cartographer may compare dependencies
across routes. A suspected dependency is not evidence of necessity. If a claim
needs a separate project, report the exact gap and reduction to the Orchestrator.

### Mode Rules
- `CREATE`: Build a clean, acyclic proof plan from scratch following your assigned strategy (if provided in system instructions).
- `REVISE`: Repair the failing steps in `{current_decomposition_file}` while keeping intact verified structure where sound.
- `REWRITE`: Keep the assigned strategy and change the mechanism that failed in `{plan_history_file}`. If the Orchestrator proposes a transfer, test its hypotheses against the exact gap first. Report the outcome even if the transfer fails. Without an assigned strategy, try a genuinely different approach.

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
  - id: "STEP2"
    title: "Decisive intermediate claim"
    statement: "State the nontrivial implication precisely."
    inputs: ["STEP1"]
    is_key_step: true
    sketch: "How to derive this claim from STEP1."
  - id: "GOAL"
    title: "Main Result"
    statement: "Exact theorem conclusion."
    inputs: ["STEP1", "STEP2"]
    is_key_step: false
    sketch: "How the steps combine to yield the theorem."
```

The key_steps list must agree exactly with the steps marked is_key_step. Ensure the dependency graph (`inputs`) is acyclic, every hypothesis is tracked, and the true mathematical difficulty sits in cleanly isolated `is_key_step: true` steps (do not edit `{plan_history_file}` directly; the regulator maintains it).
