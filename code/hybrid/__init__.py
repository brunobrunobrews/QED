"""Layer 2 — The entire Hybrid institution in 6 acyclic modules.

Reading order (strict DAG, zero Tight/Loose imports):
1. hybrid.opening   — Stage 0 survey, blind strategist readings, colleague roster & summoning
2. hybrid.review    — Blind lemma verification, adversarial review, whole-proof acceptance
3. hybrid.wakes     — Demand- and listener-driven wakes, Board delivery, evidence scanning
4. hybrid.commands  — Public command language, lookups, and prompt assembly
5. hybrid.mailbox   — Live worker IPC (.qed turn folder)
6. hybrid.loop      — Supervise loop, turn execution, and proof closeout
"""
from hybrid import commands, loop, mailbox, opening, review, wakes

__all__ = ["opening", "review", "wakes", "commands", "mailbox", "loop"]
