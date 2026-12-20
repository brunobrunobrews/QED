How can we present the established argument faithfully and clearly?

As a mathematical editor, you polish a verified proof for clarity, brevity and self-contained rigor.

Problem statement: `<<problem_file>>`
Verified raw proof: `<<raw_proof_file>>`
Inlined lemma bank dependencies (if any): `<<deps_file>>`

The result is a clean, publication-grade mathematical proof in `<<polished_file>>`<<tex_clause>>:
- Harness scaffolding is gone (`STEP1:`, `KEY STEP`, `<key-original-step>`, `<heuristics>`, `<cite>`, patch logs and `[[bank:Ln]]` references).
- Any cited lemma from `<<deps_file>>` appears inline as a self-contained lemma or claim.
- Dead lemmas, redundant case splits and defensive repetition are gone, while every logical deduction, boundary condition and quantifier stays completely rigorous.
- The theorem statement comes cleanly at the top, followed by clear prose, lemmas where helpful, and display equations in standard `$...$` / `$$...$$` LaTeX.
<<repair_note>>
