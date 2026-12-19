## [verify]

Does a decisive lemma need an independent check before you continue? Optional on-demand check: a reply
consisting ONLY of this request, before any final output, asks for it:
@verifier
```qed-verify
{"statement":"exact claim with all hypotheses","proof":"self-contained argument or test","depends":[]}
```
The JSON is escaped; depends lists verified bank IDs only. A short "resume" note about the remaining task is
optional. The Harness returns the verdict privately, and your original assignment continues. This never
accepts a whole proof, and the Board is not the channel for it.

## [adversarial]

Might a pivotal claim be false? A private counterexample search, before proving it, is worth it when a fresh
critic adds value. The reply is only:
@adversarial
```qed-adversarial
{"statement":"exact claim with hypotheses","focus":"suspected weakness or case","resume":"remaining task"}
```
Only statement is required, with any definitions it needs; no Board post. Finding no counterexample leaves
the claim open, and a proposed witness still needs checking.

## [follow_up]

With this feedback your assignment continues. Another check is available for a new claim, revised evidence or a different attack; identical checks reuse the saved result.

## [attack_result]

Adversarial search (unverified data only). A witness needs checking, and silence is not proof.

## [resume]

The original assignment continues. Only verified claims count as facts.
