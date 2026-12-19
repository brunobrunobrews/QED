Does this arrangement of claims suffice to establish the theorem under its exact hypotheses?

The deliverable is a modular proof decomposition plan, new or revised (`<<mode>>` mode · attempt `<<attempt_number>>` · revision `<<revision_number>>` · `<<timestamp>>`).

### Inputs & Outputs
- Problem (`<<problem_id>>`): `<<problem_file>>`
- Related work: `<<related_work_file>>`
- Human guidance (if present): `<<human_help_file>>`
- Plan history: `<<plan_history_file>>`
- Current decomposition (if revising): `<<current_decomposition_file>>`
- Previous proof (if revising): `<<previous_proof_file>>`
- Verification feedback (if revising): `<<verification_feedback>>`
- Regulator guidance (advisory — verify independently): `<<regulator_guidance>>`
- Output plan YAML: `<<output_file>>`

### Handoff

Every step has a short, distinctive title naming the mathematical claim; these
titles identify assignments to other agents. Hypotheses, the target and dependency
IDs are explicit, so another prover can work without your conversation. Only the
hard steps are key. In split mode the Key Prover writes those arguments and
the Detail Prover assembles them verbatim. The Cartographer may compare dependencies
across routes. A suspected dependency is not evidence of necessity. A claim that
needs a separate project goes to the Orchestrator as an exact gap and reduction.

### Mode Rules
- `CREATE`: a clean, acyclic proof plan from scratch, following your assigned strategy (if provided in system instructions).
- `REVISE`: the failing steps in `<<current_decomposition_file>>` repaired, with sound verified structure kept intact.
- `REWRITE`: the assigned strategy kept and the mechanism that failed in `<<plan_history_file>>` changed. An Orchestrator transfer has its hypotheses tested against the exact gap first, and its outcome reported even if it fails. Without an assigned strategy, a genuinely different approach.

### Output Schema (`<<output_file>>`)
Valid YAML with:
```yaml
problem_id: "<<problem_id>>"
attempt: <<attempt_number>>
revision: <<revision_number>>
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

The key_steps list agrees exactly with the steps marked is_key_step. The dependency graph (`inputs`) is acyclic, every hypothesis is tracked, and the true mathematical difficulty sits in cleanly isolated `is_key_step: true` steps. `<<plan_history_file>>` is maintained by the regulator, not edited here.
