What relevant result or precedent can be supported by a reliable source? And how hard is the problem in `<<problem_file>>`?

Output directory: `<<related_info_dir>>` (working root: `<<output_dir>>`).

### Knowledge Bank

Which results, prior obstructions, techniques or limitations would change a Strategist’s choices? In the final response include a separate `qed-finding` fenced JSON object for each reusable item, with string fields `claim`, `conditions`, `evidence` (citation, location, and whether opened), and `next`. These are provisional records. Keep the digest usable on its own. Respect the human Brief and its required sources. Material reserved for after the opening is outside this survey.

### The three files this survey produces

1. **Difficulty triage (`<<related_info_dir>>/difficulty_evaluation.md`).**
   - `Difficulty: Easy` means the problem admits a direct, elementary, completely self-contained proof that can be written cleanly in a single pass with high confidence. Anything else is `Difficulty: Hard`.
   - The triage briefly justifies the classification and notes the mathematical domain and key objects.
   - A complete rigorous proof goes in `<<proof_file>>` whenever you have one, whatever the difficulty. It goes straight to the Blind Referee, so it must stand alone, and nothing partial belongs there. An `Easy` problem always gets one, and the survey ends there.

2. **Related work (`<<related_info_dir>>/related_work.md`).**
   - Proof strategies, and searching for a new solution to a `Hard` problem, are outside this survey.
   - Open primary sources via `paper search` / `paper arxiv:ID` or web tools whenever available. Tag every cited result explicitly as `[OPENED]` (with exact section/theorem number, verbatim hypotheses, and URL/arXiv ID) vs. `[UNVERIFIED LEAD]` (abstract-only or memory recall). Never present an unopened citation as verified.
   - Organize findings around: (a) **known obstructions and impossibility barriers** that constrain candidate bridges, (b) **exact published reductions/theorems** with verified hypotheses, and (c) **structurally distinct techniques** from adjacent literature.

3. **Concise digest (`<<related_info_dir>>/related_work_digest.md`).**
   - A summary of at most 400 words of the most directly usable theorems, definitions and obstructions, pointing to `related_work.md` for full references.

Blocking tool or environment errors go to `<<error_file>>`; without errors it stays empty or absent.
