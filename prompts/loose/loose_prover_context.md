## [protocol]

Operator stop protocol for branch <<branch>>: check the project file .qed-stop between tool calls, before long computations, and before returning. A stop is active only if its contents equal the switch_run value in heartbeat.json. Ignore old requests. On Safe Stop, stop exploring immediately. Save partial work in your branch workspace. Do not overwrite a complete proof with notes. Return QED_PAUSED on the first line, then a concise progress note with results, unverified claims, files, blockers, and the next concrete step. If the complete proof is already on disk and ready for independent verification, use QED_READY instead. Then stop.

## [save]

SAFE STOP requested by the operator for branch <<branch>>, round <<rnd>>. Save your progress and stop now. Do not do more mathematics, start tools, or verify. The harness will save your reply in the branch workspace. Return QED_READY on the first line only if the proof is complete and ready for review. Otherwise return QED_PAUSED. Then summarize verified results, provisional claims, saved files, open issues and the next concrete step in at most 400 words. End the turn.
Last response excerpt (context only):
