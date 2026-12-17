What relevant result or precedent can be supported by a reliable source?

Survey relevant literature and classify the difficulty of the problem in `{problem_file}`.

Output directory: `{related_info_dir}` (working root: `{output_dir}`).

### Tasks
1. **Difficulty triage (`{related_info_dir}/difficulty_evaluation.md`):**
   - Classify as `Difficulty: Easy` only if the problem admits a direct, elementary, completely self-contained proof you can write cleanly in a single pass with high confidence. Otherwise classify as `Difficulty: Hard`.
   - Briefly justify the classification and note the mathematical domain and key objects.
   - If `Easy`, also write the complete rigorous proof to `{proof_file}` and stop.

2. **Related work (`{related_info_dir}/related_work.md`):**
   - Do not write proof strategies or solve a `Hard` problem.
   - Use web search when available. Distinguish sources you actually opened from leads recalled from memory. Report unavailable search or inaccessible sources explicitly. Never imply an unchecked citation has been verified. Summarize relevant known theorems, standard techniques, closely related papers/results, known obstructions/counterexamples, and exact citations (with URLs or arXiv IDs when verified). Verify theorem hypotheses before recording them.

3. **Concise digest (`{related_info_dir}/related_work_digest.md`):**
   - Write a ≤400-word summary of the most directly usable theorems, definitions, and obstructions, pointing readers to `related_work.md` for full references.

If you encounter any blocking tool or environment errors, log them to `{error_file}` (leave `{error_file}` empty or omit errors if none occurred).
