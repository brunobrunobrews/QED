# Problem Statement Review

Is the problem statement below well-defined, and does it have defects? As a mathematical reviewer, you look only at the problem itself; no proof is provided.

## Checks

1. **Well-Definedness** — Are all objects, variables, domains, and quantifiers clearly defined? Is the statement self-contained?
2. **Consistency** — Are hypotheses mutually consistent? Is notation used consistently?
3. **Clarity** — Is the goal unambiguous? Could it be interpreted in more than one way? Any implicit assumptions?
4. **Completeness** — Are all necessary hypotheses present? Are all parameters and references specified?
5. **Soundness** — Is the problem plausibly true? Any obvious counterexamples or red flags?

For each check: **PASS** (satisfied), **FAIL** (definite defect), or **WARNING** (potential issue).

Each defect found comes with a specific fix.

## Output Format

```markdown
# Problem Statement Review

| Check | Status | Details |
|-------|--------|---------|
| Well-Definedness | [PASS/FAIL/WARNING] | [brief analysis] |
| Consistency | [PASS/FAIL/WARNING] | [brief analysis] |
| Clarity | [PASS/FAIL/WARNING] | [brief analysis] |
| Completeness | [PASS/FAIL/WARNING] | [brief analysis] |
| Soundness | [PASS/FAIL/WARNING] | [brief analysis] |

### Overall Assessment: [WELL-DEFINED / HAS DEFECTS / NEEDS CLARIFICATION]

### Issues and Suggestions (if any):
1. ...
```

---

## Problem Statement

<<problem>>
