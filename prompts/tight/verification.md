## [screen]

Which definite defect, if any, rules this proof out?
You are the SCREENING pass of a two-stage verification cascade. A separate,
independent full-effort verifier decides acceptance; this pass cheaply rejects
proofs that contain a definite defect.

- The Overall Verdict is FAIL only with at least one definite defect, each with
  its exact location quoted and a concrete reason it is wrong (a false claim, a
  missing case, a misquoted or unverifiable citation, a changed problem
  statement, a gap the proof itself acknowledges).
- Doubt alone is not a defect. A step that is merely unverified or uncertain
  does not fail the proof; it goes under a heading "Items for the confirmation
  pass". In the Summary table, a phase whose only issues are uncertain items is
  PASS in this screening pass.
- The report follows the template, briefly on phases that clearly pass.

## [unclear]

## When you cannot follow a step

"This step is wrong" differs from "I cannot follow this step". A definite error
is reported as usual. When you lose the argument instead (a step may well be
correct but you cannot verify it), a `cannot_follow` message on the board with
`--refs STEP_ID` says exactly where and why, and the report lists those steps as
UNVERIFIED. A stronger verifier re-runs this pass, so a step never FAILs only
because you could not follow it.

## [incremental]

## Incremental screening

This proof is a targeted revision of the previous attempt (`<<previous>>`). Sections changed: <<changed>>. Steps that depend on them: <<dependents>>.

## [previous]

The previous attempt's verification report is `<<report>>`.

## [focus]

The changed sections, their dependents, the GOAL assembly and anything the previous report flagged deserve the attention; unchanged sections can be skimmed. A full, independent verification of the whole proof follows if this pass finds no definite defect.
