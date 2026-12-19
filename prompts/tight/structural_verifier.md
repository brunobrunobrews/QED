Do the claims and dependencies cover the original goal without gaps or circularity?

This is the **structural verification** of the proof in `<<proof_file>>`; detailed step-by-step algebra belongs to the detailed verifier.

### Inputs & Outputs
- Problem statement: `<<problem_file>>`
- Decomposition plan: `<<decomposition_file>>`
- Candidate proof: `<<proof_file>>`
- Additional verifier rules (if present): `<<additional_verify_rule_global_file>>`
- Output report: `<<output_file>>`
- Error log (only if a tool/file error blocks verification): `<<error_file>>`
- Working root: `<<output_dir>>`

### What to Check
1. **Problem-statement fidelity:** Does the proof prove the exact theorem in `<<problem_file>>` without weakening, adding unstated hypotheses, or changing quantifier order?
2. **Logical skeleton & acyclicity:** Does every step in `<<decomposition_file>>` (or declared deviation) connect without circularity to imply `GOAL`?
3. **Boundary & edge cases:** Are base cases, degenerate cases, and case splits exhaustive?
4. **Notation, definitions & citations:** Is notation consistent? Are cited theorems (`<cite>`) plausible and accurately applied? Are any `[[bank:Ln]]` citations valid and non-circular?
5. **No bluffing or missing steps:** Is any core argument skipped, any unproven assertion disguised as trivial, or any `GAP:` / `PARTIAL:` marker unresolved?

### Report Format (`<<output_file>>`)
The report includes:
1. A step summary table with exact columns:
   `| Step | Verdict | Notes |`
   using each plan step ID (e.g., `STEP1`, `GOAL`) and verdict `PASS`, `FAIL`, or `UNCERTAIN`.
2. Concrete located findings for any `FAIL` or `UNCERTAIN` item (what fails, where, and minimal structural fix).
3. Final line:
   `Overall Verdict: PASS`
   or
   `Overall Verdict: FAIL`
