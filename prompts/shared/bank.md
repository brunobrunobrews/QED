## [find]

Could a result from earlier work settle a specific step? A bank of results from this run is available: <<verified>> verified, <<proposed>> proposed. It is an optional tool, not a hint, and most attempts do not need it, so a plan is not built around it. When a specific step needs a result it might hold, `<<bank_md>>` can be read with your file-read tool (no shell required).

## [entries]

Entries are lemmas, partial results, counterexamples to sublemmas, and records of failed approaches (worth checking before betting on an idea). Reported failures describe research history. BLOCKED leaves the claim open. A route refutation applies only under the stated assumptions.

## [cite]

A bank lemma is cited as `[[bank:L3]]`. Only **verified** lemmas count as established; a **proposed** lemma is an idea, and a proof that uses it proves it in full.

## [propose]

Did you prove an intermediate result of independent interest (useful beyond this proof)? A live `finding` with `claim:` (the exact statement), `proof:`, `conditions:`, `evidence:` and `next:` records it, at most <<max_adds>> per call. Options: `--kind lemma|partial|counterexample`, `--scope general|strategy`, `--step STEP_ID`, `--depends L2,L5`. It enters the bank as proposed; only an independent check makes it verified. Its exact statement and full proof also belong in your output file, where a verifier judges it.

## [kind]

`partial`: a weaker or special-case version of what a step needs. `counterexample`: an explicit object showing that a proposed sublemma (named) is false. `--depends`: bank entries the result relies on.

## [scope]

`general`: true independently of this proof strategy (e.g. a standard fact about planar graphs). `strategy`: only useful within this approach.

## [verified]

<<claim>>
  Verified earlier (<<note>>); established for a proof that uses exactly this statement.

## [unverified]

<<claim>>
  NOT verified: a step that only cites it is unproven unless the proof proves it in full.

## [key]

## Bank lemmas the Key Prover relies on
These exact statements are cited as written.

## [judge]

## Lemmas proposed for the bank from this proof
These intermediate results were proposed for reuse. Is each one correct, judged on the proof given for it in this proof file and independently of your overall verdict? One line each, exactly:
`Lemma L3: VERIFIED` or `Lemma L3: REFUTED`
