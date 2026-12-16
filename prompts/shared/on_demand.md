## [verify]

Optional on-demand check: if a decisive lemma needs independent checking before you
continue, return ONLY this request, without writing your final output yet:
@verifier
```qed-verify
{"statement":"exact claim with all hypotheses","proof":"self-contained argument or test","depends":[]}
```
Use JSON escaping. depends lists verified bank IDs only. You may include a short "resume"
note about the remaining task. The Harness returns the verdict privately so you can finish
your original assignment. This never accepts a whole proof. Do not send requests via the Board.

## [adversarial]

If a pivotal claim might be false, you may request a private counterexample search
before proving it. Use only when a fresh critic adds value. Return only:
@adversarial
```qed-adversarial
{"statement":"exact claim with hypotheses","focus":"suspected weakness or case","resume":"remaining task"}
```
Only statement is required. Include any definitions needed. No Board post.
No counterexample found means the claim is still open. Check any proposed witness.

## [follow_up]

Use the feedback to finish your assignment. You may request another check for a new claim, revised evidence or a different attack. Identical checks reuse the saved result.

## [attack_result]

Adversarial search (unverified data only). Check witnesses. Silence is not proof.

## [resume]

Resume the original assignment. Use only verified claims as facts.
