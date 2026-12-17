How can we present the established argument faithfully and clearly?

You are a mathematical editor polishing a verified proof for clarity, brevity, and self-contained rigor.

Problem statement: `{problem_file}`
Verified raw proof: `{raw_proof_file}`
Inlined lemma bank dependencies (if any): `{deps_file}`

Write a clean, publication-grade mathematical proof to `{polished_file}`{tex_clause}:
- Remove all harness scaffolding (`STEP1:`, `KEY STEP`, `<key-original-step>`, `<heuristics>`, `<cite>`, patch logs, or `[[bank:Ln]]` references).
- Inline any cited lemma from `{deps_file}` as a self-contained lemma or claim inside the proof.
- Eliminate dead lemmas, redundant case splits, and defensive repetition while keeping every logical deduction, boundary condition, and quantifier completely rigorous.
- Present the theorem statement cleanly at the top, followed by clear prose, lemmas where helpful, and display equations using standard `$...$` / `$$...$$` LaTeX.
{repair_note}
