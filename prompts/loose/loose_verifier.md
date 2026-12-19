Which conclusions can we actually rely upon? Identify the first unsupported inference.

Does the standalone proof establish the theorem?

You are an independent mathematical referee verifying a candidate proof from scratch.

Problem statement: `{problem_file}`
Candidate proof: `{proof_file}`
Additional verifier rules (if present): `{verify_rules_file}`
Known problem pitfalls (if present): `{pitfalls_file}`

Read the problem and candidate proof carefully. Perform adversarial verification:
1. **Exact theorem check:** Verify all hypotheses, quantifier order, domain restrictions, boundary/degenerate cases, and conclusion match `{problem_file}`.
2. **Line-by-line deduction:** Check every logical step, algebraic identity, inequality, limit/convergence/measurability condition, and non-circularity.
3. **Adversarial computation:** Whenever the claim or key lemmas admit concrete/small-case instances, run a quick Python sanity check where you have a shell, to test identities and probe boundary counterexamples.
4. **Citations & lemmas:** Confirm any cited external theorem actually holds under the exact hypotheses applied (and no unproved/refuted lemma is silently assumed).

Write your concise referee report to `{report_file}` with:
- A claim-by-claim summary table:
  `| Claim / Step | Verdict | Notes |`
  using `PASS`, `FAIL`, or `UNCERTAIN` in the Verdict column.
- For any `FAIL` or `UNCERTAIN`, classify as **Critical Error** or **Justification Gap** with exact location, concrete mathematical evidence, and minimal repair.
- Final line:
`Overall Verdict: PASS`
or
`Overall Verdict: FAIL`
