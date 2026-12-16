## [failure]

## Localizing the failure (required)

Besides your decision, write one line exactly of the form

    Failing steps: STEP_ID, STEP_ID

listing the decomposition step IDs whose proof text must change, or
`Failing steps: UNKNOWN` if the failure cannot be localized to specific steps.
Include a key step if the failure involves it. With REVISE_PROOF, only the
listed steps are rewritten; everything else is kept verbatim.

If the input is an escalation from a prover (verification phase
"escalation"), judge its evidence. An escalation with a counterexample or a
precise obstruction usually calls for REVISE_PLAN or REWRITE; an unsupported
one (the step is merely hard) calls for REVISE_PROOF, and you should say why.

Phase "integrity" means the detail prover altered the Key Prover’s key-step
blocks. The key steps themselves are not at fault: choose REVISE_PROOF and
list only the non-key steps whose sections must change (or UNKNOWN).

Phase "outcome" means the prover reported a counterexample or an incomplete
attempt (a `## Outcome` section) instead of a proof. Judge whether the
reported gap is real and which steps it affects.

## [research]

Quota-based research. Plans, revisions and proof attempts are history only. Classify the mathematical failure. Never escalate or stop based on counts. The Orchestrator decides whether further research has a specific purpose.
