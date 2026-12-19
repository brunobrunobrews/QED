## [protocol]

Operator stop protocol for branch <<branch>>: the project file .qed-stop is worth checking between tool calls, before long computations, and before returning. A stop is active only if its contents equal the switch_run value in heartbeat.json; old requests do not count. On Safe Stop, exploring ends at once: partial work is saved in your branch workspace, and a complete proof is never overwritten with notes. The reply starts with QED_PAUSED on the first line, then a concise progress note with results, unverified claims, files, blockers, and the next concrete step. If the complete proof is already on disk and ready for independent verification, QED_READY replaces QED_PAUSED. The turn then ends.

## [save]

SAFE STOP requested by the operator for branch <<branch>>, round <<rnd>>. Save your progress and stop now: no more mathematics, tools or verification. The harness saves your reply in the branch workspace. The first line is QED_READY only if the proof is complete and ready for review, otherwise QED_PAUSED. Then a summary of verified results, provisional claims, saved files, open issues and the next concrete step, in at most 400 words, ends the turn.
Last response excerpt (context only):
