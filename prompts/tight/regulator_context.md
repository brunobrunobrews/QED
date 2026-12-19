## [failure]

## Localizing the failure (required)

Besides your decision, the reply has one line exactly of the form

    Failing steps: STEP_ID, STEP_ID

listing the decomposition step IDs whose proof text must change, or
`Failing steps: UNKNOWN` if the failure cannot be localized to specific steps.
A key step belongs on the list if the failure involves it. With REVISE_PROOF, only the
listed steps are rewritten; everything else is kept verbatim.

An escalation from a prover (verification phase "escalation") is judged on its
evidence. One with a counterexample or a precise obstruction usually calls for
REVISE_PLAN or REWRITE; an unsupported one (the step is merely hard) calls for
REVISE_PROOF, with the reason stated.

Phase "integrity" means the detail prover altered the Key Prover's key-step
blocks. The key steps themselves are not at fault: the decision is REVISE_PROOF,
listing only the non-key steps whose sections must change (or UNKNOWN).

Phase "outcome" means the prover reported a counterexample or an incomplete
attempt (a `## Outcome` section) instead of a proof. Is the reported gap real,
and which steps does it affect?

## [research]

Quota-based research. Plans, revisions and proof attempts are history only. What is the mathematical failure? Counts are never a reason to escalate or stop. The Orchestrator decides whether further research has a specific purpose.
