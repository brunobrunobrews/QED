Which conclusions can we actually rely upon, each within the scope it was verified for?

Is each deduction valid under the available hypotheses? This is the **detailed mathematical verification** of every deduction in `<<proof_file>>`.

### Inputs & Outputs
- Problem statement: `<<problem_file>>`
- Decomposition plan: `<<decomposition_file>>`
- Candidate proof: `<<proof_file>>`
- Structural verification report: `<<structural_report_file>>`
- Additional verification rules (if non-empty, they are strict): `<<additional_verify_rule_global_file>>`
- Output report: `<<output_file>>`
- Error log (only if a tool/file error blocks verification): `<<error_file>>`
- Working root (scratch files in `<<output_dir>>/tmp/`): `<<output_dir>>`

### Verification Standard
1. Every logical step, algebraic manipulation, inequality, quantifier scope, edge case and external citation hypothesis is checked. With a shell, Python can test identities or search for counterexamples.
2. Every defect is classified strictly as:
   - **Critical Error:** A false claim, invalid deduction, counterexample, or broken hypothesis.
   - **Justification Gap:** A plausible or likely true claim lacking sufficient proof.
   Each finding gives exact location, concrete mathematical evidence, and minimal repair.
3. **Assume and continue:** After a gap in a step, that step's statement is assumed and downstream steps are still checked, so one gap does not hide later errors.
4. **Prover responses:** If `prover_response.md` exists alongside `<<proof_file>>`, every `DISAGREE` in it is ruled **Upheld** or **Withdrawn** with justification.
5. **Lemma bank judgments:** If the proof introduces or relies on proposed bank lemmas, one line per lemma: `Lemma L3: VERIFIED` or `Lemma L3: REFUTED` (with reason).

### Report Format (`<<output_file>>`)
1. Step summary table:
   `| Step | Verdict | Issue Class | Summary |`
   using each plan step ID (`STEP1`, …, `GOAL`) and `PASS`, `FAIL`, or `UNCERTAIN`.
2. Per-step detailed findings (`#### STEP_ID: ...`, `**Verdict:**`, `**Issues:**`), `DISAGREE` rulings, and `Lemma Ln:` verdicts.
3. Final line:
   `Overall Verdict: PASS`
   or
   `Overall Verdict: FAIL`
