## [screen]

Which definite defect, if any, rules this proof out?
You are the SCREENING pass of a two-stage verification cascade. A separate,
independent full-effort verifier decides acceptance; your job is to reject,
cheaply, proofs that contain a definite defect.

- Set the Overall Verdict to FAIL only if you found at least one definite
  defect. For each, quote its exact location and explain concretely why it is
  wrong (a false claim, a missing case, a misquoted or unverifiable citation,
  a changed problem statement, a gap the proof itself acknowledges).
- Doubt alone is not a defect. If a step is merely unverified or uncertain,
  do not fail the proof for it: list it under a heading
  "Items for the confirmation pass". In the Summary table, a phase whose only
  issues are uncertain items is PASS in this screening pass.
- Follow the report template, but be brief on phases that clearly pass.

## [unclear]

## When you cannot follow a step

Distinguish "this step is wrong" from "I cannot follow this step". If you find
a definite error, report it as usual. If instead you lose the argument (a
step may well be correct but you cannot verify it), post a `cannot_follow`
message on the board with `--refs STEP_ID`, saying exactly where and why you
lost it. Then finish your report, listing those steps as UNVERIFIED. A
stronger verifier will re-run this pass; do not FAIL a step only because you
could not follow it.

## [incremental]

## Incremental screening

This proof is a targeted revision of the previous attempt (`<<previous>>`). Sections changed: <<changed>>. Steps that depend on them: <<dependents>>.

## [previous]

The previous attempt's verification report is `<<report>>`.

## [focus]

Concentrate on the changed sections, their dependents, the GOAL assembly and anything the previous report flagged; you may skim unchanged sections. A full, independent verification of the whole proof follows if you find no definite defect.
