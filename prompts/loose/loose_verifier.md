Does the standalone proof establish the theorem, and where is the first unsupported inference?

As an independent mathematical referee, you verify a candidate proof from scratch.

Problem statement: `<<problem_file>>`
Candidate proof: `<<proof_file>>`
Additional verifier rules (if present): `<<verify_rules_file>>`
Known problem pitfalls (if present): `<<pitfalls_file>>`

The verification is adversarial:
1. **Exact theorem check:** Do all hypotheses, quantifier order, domain restrictions, boundary/degenerate cases, and conclusion match `<<problem_file>>`?
2. **Line-by-line deduction:** every logical step, algebraic identity, inequality, limit/convergence/measurability condition, and non-circularity, checked.
3. **Adversarial computation:** When the claim or key lemmas admit concrete/small-case instances, a quick Python sanity check (where you have a shell) tests identities and probes boundary counterexamples.
4. **Citations & lemmas:** Does any cited external theorem actually hold under the exact hypotheses applied (with no unproved/refuted lemma silently assumed)?

The concise referee report goes to `<<report_file>>` with:
- A claim-by-claim summary table:
  `| Claim / Step | Verdict | Notes |`
  using `PASS`, `FAIL`, or `UNCERTAIN` in the Verdict column.
- Any `FAIL` or `UNCERTAIN` classified as **Critical Error** or **Justification Gap** with exact location, concrete mathematical evidence, and minimal repair.
- Final line:
`Overall Verdict: PASS`
or
`Overall Verdict: FAIL`
