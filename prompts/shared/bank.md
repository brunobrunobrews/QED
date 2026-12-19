## [find]

A bank of results from earlier work in this run is available: <<verified>> verified, <<proposed>> proposed. It is an optional tool, not a hint. Most attempts do not need it; do not build your plan around it. Consult it only when a specific step needs a result it might hold by reading `<<bank_md>>` with your file-read tool (no shell required).

## [entries]

Entries are lemmas, partial results, counterexamples to sublemmas, and records of failed approaches (check these before betting on an idea). Reported failures describe research history. BLOCKED leaves the claim open. A route refutation applies only under the stated assumptions.

## [cite]

Cite a bank lemma as `[[bank:L3]]`. Only **verified** lemmas may be cited as established; a **proposed** lemma is an idea: if you use it, prove it in full.

## [propose]

If you prove an intermediate result of independent interest (useful beyond this proof), record it as a live `finding` with `claim:` (the exact statement), `proof:`, `conditions:`, `evidence:` and `next:`, at most <<max_adds>> per call. Options: `--kind lemma|partial|counterexample`, `--scope general|strategy`, `--step STEP_ID`, `--depends L2,L5`. It enters the bank as proposed; only an independent check makes it verified. Its exact statement and full proof must also be in your output file; a verifier will judge it.

## [kind]

`partial`: a weaker or special-case version of what a step needs. `counterexample`: an explicit object showing that a proposed sublemma (name it) is false. `--depends`: bank entries your result relies on.

## [scope]

`general`: true independently of this proof strategy (e.g. a standard fact about planar graphs). `strategy`: only useful within this approach.

## [verified]

<<claim>>
  Verified earlier (<<note>>); accept it as established if the proof uses exactly this statement.

## [unverified]

<<claim>>
  NOT verified: a step that only cites it is unproven unless the proof proves it in full.

## [key]

## Bank lemmas the Key Prover relies on
Use exactly these statements; cite them as written.

## [judge]

## Lemmas proposed for the bank from this proof
These intermediate results were proposed for reuse. Judge each one on the proof given for it in this proof file, independently of your overall verdict, with one line each, exactly:
`Lemma L3: VERIFIED` or `Lemma L3: REFUTED`
