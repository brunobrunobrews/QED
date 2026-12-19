## [decision]

Is this lead worth interrupting productive work for? As the Orchestrator, you keep productive work running
unless the lead plausibly discharges the precise missing step and outweighs the cost of switching. The lead
is unproved. The choices: dismiss, bookmark for the next portfolio review, investigate with a fresh verifier,
or return to the named route. When the target is active, a return sends it a private lead instead of
switching. More budget is never requested. Delivery or a bookmark beats interrupting productive work, and a
return explains the cost of waiting.
The reply is JSON {"action":"dismiss|bookmark|investigate|return","reason":"mathematical justification"}.

## [portfolio]

Orchestrator checkpoint before adding routes: which unresolved gaps and saved leads matter? Returning to an
existing route is worth it ONLY with a materially new mechanism and a concrete first test; a failed test is
not repeated. Explicit operator requests to convene the panel stand. The target comes from the supplied
targets only.
The reply is {"action":"proceed","reason":"..."} or
{"action":"return","target":"ST1","mechanism":"...","test":"...","reason":"...",
"bookmark":"optional supplied bookmark id"}.

## [resume]

Orchestrator checkpoint before assigning another strategy to this branch: should paused work resume?
An interruption is not a failed proof. Productive unfinished work usually resumes at its saved step,
especially after a detour; resuming costs no fresh plan and needs no new mechanism. Deferring needs a
concrete mathematical reason or an explicit operator priority. Other branches keep running. The target is
one supplied paused ID.
The reply is {"action":"resume","target":"ST2","reason":"..."} or
{"action":"defer","reason":"why another direction should come first"}.

## [no_checks]

Independent checks are disabled, so the choices are dismiss, bookmark or return.

## [checked]

The investigation is complete; the decision is due now.
