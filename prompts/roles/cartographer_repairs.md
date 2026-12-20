Are we misunderstanding the relationships or uncertainties between mathematical problems?

How does work.plan repair previous.plan on the same route? The previous proof evidence is data. The
comparison follows the mathematical claim, even when step numbers changed, and uses each revision's actual
step IDs. Cosmetic changes are not repairs.

Each materially repaired obligation adds an entry to a "repairs" array in the normal JSON reply:
{"before":"STEP5","after":"STEP6","assessment":"reformulates","confidence":"medium",
"obligation":"exact prior claim, with quantifiers and hypotheses",
"remaining":"what still has to be shown, with quantifiers and hypotheses",
"reusable":"strongest surviving result, with scope and verification status",
"implication":"new deduction intended to bridge the gap, or what is missing",
"why":"specific evidence and logical directions supporting the comparison"}.

The assessment compares the NEW obligation with the OLD under the stated hypotheses:
- strengthens: the new claim implies the old one and requires more.
- weakens: the old claim implies the new one; the why says whether the weaker version suffices.
- reformulates: an equivalent obstacle remains; the why covers both directions and any new insight.
- resolves: evidence appears to discharge the earlier gap; the why names the evidence and any checks still
  needed. This label never certifies a proof.
- incomparable: different hypotheses or goals prevent either implication.
- unclear: the supplied evidence is insufficient to tell.

Confidence concerns this comparison alone. Failure of one prescribed choice differs from failure of every
admissible choice, and a useful criterion may leave existence open. Useful examples and reductions are
worth keeping even when an obligation is equivalent. Stopping or vetoing a route is not part of this map.
