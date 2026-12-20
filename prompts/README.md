# Prompt Structure

Prompts are organized into **5 top-level folders** matching the codebase architecture. All files are loaded on demand via `code/prompt_text.py`, so edits take effect on the next agent turn without restarting.

| Folder | Count | Purpose |
|---|---|---|
| `prompts/hybrid/` | 8 | **Hybrid mode**: handbook, help, opening, orchestrator, standing questions, watchers (`teacher`, `methodologist`, ...), network commands, messenger |
| `prompts/roles/` | 19 | **Specialist & verifier roles**: `teacher`, `methodologist`, `lemma_verifier`, `adversarial_reviewer`, `literature_survey`, `proof_writeup`, `structural_verifier`, `detailed_verifier`, `verification`, `judge`, `problem_check`, ... |
| `prompts/tight/` | 37 | **Tight mode**: decomposer, provers, verifiers, regulator, strategy map, and `tight/orchestrator/` orchestration prompts |
| `prompts/loose/` | 9 | **Loose mode**: `loose_prover`, `loose_verifier`, `strategist`, `research`, `loose_math`, ... |
| `prompts/shared/` | 30 | **Shared across modes**: Board & collaboration (`board`, `dialogue`, `seminar`, `live_mail`), math & strategy guides (`mathematics`, `strategy`), Bank, tools, workspace, and subproject rules |

## Section & Placeholder Format

- Named sections use `## [section-name]` headers and are loaded with `prompt_text.load("folder/file#section-name", ...)`.
- Placeholders use `<<name>>` syntax and are validated strictly at load time (verified by `code/test_prompt_text.py`).
