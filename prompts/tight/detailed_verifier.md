Which conclusions can we actually rely upon? Preserve the scope of each verified result.

Is each deduction valid under the available hypotheses?

Perform **detailed mathematical verification** of every deduction in `{proof_file}`.

### Inputs & Outputs
- Problem statement: `{problem_file}`
- Decomposition plan: `{decomposition_file}`
- Candidate proof: `{proof_file}`
- Structural verification report: `{structural_report_file}`
- Additional verification rules (if non-empty, enforce strictly): `{additional_verify_rule_global_file}`
- Output report: `{output_file}`
- Error log (only if a tool/file error blocks verification): `{error_file}`
- Working root (use `{output_dir}/tmp/` for Python/SymPy/Z3 spot checks): `{output_dir}`

### Verification Standard
1. Check every logical step, algebraic manipulation, inequality, quantifier scope, edge case, and external citation hypothesis. Use Python/SymPy/Z3 via Bash whenever helpful to test identities or search for counterexamples.
2. Classify every defect strictly as:
   - **Critical Error:** A false claim, invalid deduction, counterexample, or broken hypothesis.
   - **Justification Gap:** A plausible or likely true claim lacking sufficient proof.
   For each finding give exact location, concrete mathematical evidence, and minimal repair.
3. **Assume and continue:** After spotting a gap in a step, assume that step's statement and continue checking downstream steps so one gap does not hide later errors.
4. **Prover responses:** If `prover_response.md` exists alongside `{proof_file}`, review every `DISAGREE` and rule it **Upheld** or **Withdrawn** with justification.
5. **Lemma bank judgments:** If the proof introduces or relies on proposed bank lemmas, record one line per lemma: `Lemma L3: VERIFIED` or `Lemma L3: REFUTED` (with reason).

### Report Format (`{output_file}`)
1. Step summary table:
   `| Step | Verdict | Issue Class | Summary |`
   using each plan step ID (`STEP1`, …, `GOAL`) and `PASS`, `FAIL`, or `UNCERTAIN`.
2. Per-step detailed findings (`#### STEP_ID: ...`, `**Verdict:**`, `**Issues:**`), `DISAGREE` rulings, and `Lemma Ln:` verdicts.
3. Final line:
   `Overall Verdict: PASS`
   or
   `Overall Verdict: FAIL`
