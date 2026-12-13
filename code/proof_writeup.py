"""Post-verification Proof Writeup & Simplification pipeline (Stage 1.5).

Runs after a proof is verified (in either Tight or Loose mode) and before the
Stage 2 Proof Effort Summary:
  1. Preserves the verified raw proof immutably at ``<out>/proof_verified_raw.md``.
  2. Resolves and inlines any ``[[bank:Ln]]`` lemma bank citations into a
     reference bundle for the editor.
  3. Runs a Proof Editor / Simplifier agent to strip harness scaffolding and
     produce a self-contained, publication-grade ``<out>/proof_polished.md``
     (and optional ``<out>/proof.tex``).
  4. Gates promotion through an independent fresh-context verifier
     (with 1 repair pass if simplification introduces a gap).
  5. Safely promotes ``proof_polished.md`` -> ``<out>/proof.md`` only on PASS;
     otherwise keeps ``proof_verified_raw.md`` authoritative.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import time
from typing import Any

from model_runner import (
    make_claude_options,
    resolve_agent_provider_config,
    run_model_for_agent,
    set_stage,
)


def resolve_role_cfg(config: dict, role_cfg: dict | None, default_tier: str = "architect") -> dict:
    """Resolve a role dict (which may specify ``tier: strategist|architect|worker``) against ``config['tiers']``."""
    raw = dict(role_cfg or {})
    tier = raw.pop("tier", None) or (default_tier if "provider" not in raw else None)
    base = dict(((config.get("tiers") or {}).get(tier) or {})) if tier else {}
    merged = {**base, **raw}
    merged.setdefault("provider", "claude")
    return merged


def claude_opts_for_role(config: dict, role_cfg: dict, cwd: str) -> dict:
    """Build per-role Claude CLI options from merged provider config."""
    _, merged = resolve_agent_provider_config(config, role_cfg)
    return make_claude_options(merged, cwd)


def _read(path: str) -> str:
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return ""


def _write(path: str, text: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def _load_prompt(prompts_dir: str, rel: str, **kwargs: Any) -> str:
    with open(os.path.join(prompts_dir, rel), encoding="utf-8") as f:
        return f.read().format(**kwargs)


def parse_verdict(report_text: str) -> bool:
    """Return True iff the referee report ends with Overall Verdict: PASS and no table row contradicts it."""
    text = report_text or ""
    matches = re.findall(r"Overall\s+Verdict\s*:?\**\s*:?\s*\**\s*(PASS|FAIL)\b", text, re.I)
    if not (matches and matches[-1].upper() == "PASS"):
        return False
    # Reject contradictory PASS when any markdown verification table row reports FAIL/UNCERTAIN.
    for line in text.splitlines():
        s = line.strip()
        if not s.startswith("|") or set(s.replace("|", "").replace("-", "").replace(":", "").strip()) == set():
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if len(cells) < 2:
            continue
        if "verdict" in cells[1].lower() or "status" in cells[1].lower():
            continue
        if re.search(r"\b(FAIL|UNCERTAIN|UNABLE_TO_VERIFY|CRITICAL)\b", cells[1].upper()):
            return False
    return True


def _build_bank_deps(output_dir: str, raw_proof: str, deps_path: str) -> str:
    """Resolve all [[bank:Ln]] citations into a single reference markdown file."""
    try:
        import lemma_bank
        ids = sorted(set(lemma_bank.cited_ids(raw_proof)))
    except Exception:
        ids = []
    if not ids:
        return ""
    blocks: list[str] = ["# Cited Lemma Bank Entries\n"]
    for lid in ids:
        entry = lemma_bank.get(output_dir, lid)
        if not entry:
            continue
        blocks.append(f"## {lid} ({entry.get('kind', 'lemma')}, status: {entry.get('status', 'unknown')})\n")
        blocks.append(f"**Statement:** {entry.get('statement', '')}\n")
        src = lemma_bank.source_file(output_dir, entry)
        if src and os.path.isfile(src):
            blocks.append(f"**Source proof file:** `{src}`\n")
            src_text = _read(src)
            if len(src_text) > 24_000:
                blocks.append(
                    src_text[:24_000]
                    + f"\n\n> [TRUNCATED at 24,000 chars of {len(src_text):,} — read `{src}` directly for the remainder.]\n"
                )
            else:
                blocks.append(src_text + "\n")
    _write(deps_path, "\n".join(blocks))
    return deps_path


async def run_independent_verifier(
    *,
    output_dir: str,
    problem_file: str,
    proof_file: str,
    report_file: str,
    prompts_dir: str,
    config: dict,
    claude_opts: dict,
    role_cfg: dict,
    tracker=None,
    call_name: str = "independent_verifier",
) -> tuple[bool, str]:
    """Run one fresh-context adversarial verification pass on *proof_file*."""
    verify_rules = os.path.join(output_dir, "human_help", "additional_verify_rule_global.md")
    pitfalls = os.path.join(output_dir, "strategies", "pitfalls.md")
    prompt = _load_prompt(
        prompts_dir,
        "independent_verify.md",
        problem_file=problem_file,
        proof_file=proof_file,
        verify_rules_file=verify_rules if os.path.isfile(verify_rules) else "(none)",
        pitfalls_file=pitfalls if os.path.isfile(pitfalls) else "(none)",
        report_file=report_file,
    )
    opts = claude_opts_for_role(config, role_cfg, output_dir) if role_cfg.get("provider") == "claude" else claude_opts
    reply = await run_model_for_agent(
        agent_role_cfg=role_cfg,
        prompt=prompt,
        working_dir=output_dir,
        config=config,
        claude_opts=opts,
        tracker=tracker,
        call_name=call_name,
    )
    text = _read(report_file)
    if not text.strip() and (reply or "").strip():
        _write(report_file, reply)
        text = reply
    return parse_verdict(text), text


async def run_proof_writeup(
    *,
    output_dir: str,
    problem_file: str,
    verified_proof_text: str,
    prompts_dir: str,
    config: dict,
    claude_opts: dict,
    tracker=None,
) -> dict[str, Any]:
    """Polish and simplify a verified proof with an independent verification gate."""
    wcfg = (config.get("pipeline") or {}).get("proof_writeup") or {}
    if not wcfg.get("enabled", True):
        return {"status": "disabled"}

    raw_file = os.path.join(output_dir, "proof_verified_raw.md")
    polished_file = os.path.join(output_dir, "proof_polished.md")
    tex_file = os.path.join(output_dir, "proof.tex")
    log_dir = os.path.join(output_dir, "writeup_log")
    status_file = os.path.join(log_dir, "writeup_status.json")
    os.makedirs(log_dir, exist_ok=True)

    # Idempotent on resume if already completed
    if os.path.isfile(status_file) and _read(polished_file).strip():
        try:
            prev = json.loads(_read(status_file))
            if prev.get("status") in ("promoted", "kept_raw"):
                return prev
        except ValueError:
            pass

    # 1. Preserve immutable verified raw proof
    if not _read(raw_file).strip():
        _write(raw_file, verified_proof_text)

    # 2. Inline cited lemma bank entries
    deps_file = _build_bank_deps(output_dir, _read(raw_file), os.path.join(log_dir, "bank_dependencies.md"))

    role_cfg = resolve_role_cfg(config, wcfg, default_tier="architect")
    opts = claude_opts_for_role(config, role_cfg, output_dir) if role_cfg.get("provider") == "claude" else claude_opts
    verify_enabled = bool(wcfg.get("verify_polished", True))
    export_tex = bool(wcfg.get("export_tex", True))

    set_stage("proof writeup")
    print()
    print("=" * 60)
    print("STAGE 1.5: Proof Writeup & Simplification")
    print("=" * 60)

    repair_note = ""
    passed = False
    last_report = ""

    for attempt in (1, 2):
        tex_clause = (
            f" and a matching standalone LaTeX version to `{tex_file}`"
            if export_tex
            else ""
        )
        prompt = _load_prompt(
            prompts_dir,
            "proof_writeup.md",
            problem_file=problem_file,
            raw_proof_file=raw_file,
            deps_file=deps_file or "(none)",
            polished_file=polished_file,
            tex_clause=tex_clause,
            repair_note=repair_note,
        )
        reply = await run_model_for_agent(
            agent_role_cfg=role_cfg,
            prompt=prompt,
            working_dir=output_dir,
            config=config,
            claude_opts=opts,
            tracker=tracker,
            call_name=f"proof_writeup_{attempt}",
        )
        if not _read(polished_file).strip() and (reply or "").strip():
            _write(polished_file, reply)
        if not _read(polished_file).strip():
            break

        if not verify_enabled:
            passed = True
            break

        report_file = os.path.join(log_dir, f"verify_writeup_{attempt}.md")
        ver_role = resolve_role_cfg(config, (config.get("loose") or {}).get("verifier") or {}, default_tier="architect")
        passed, last_report = await run_independent_verifier(
            output_dir=output_dir,
            problem_file=problem_file,
            proof_file=polished_file,
            report_file=report_file,
            prompts_dir=prompts_dir,
            config=config,
            claude_opts=claude_opts,
            role_cfg=ver_role,
            tracker=tracker,
            call_name=f"verify_writeup_{attempt}",
        )
        if passed:
            break
        repair_note = (
            f"\nAn independent referee found issues in your previous draft (`{report_file}`). "
            "Fix every gap while preserving clarity and re-save the polished proof.\n"
        )

    proof_out = os.path.join(output_dir, "proof.md")
    if passed and _read(polished_file).strip():
        shutil.copy2(polished_file, proof_out)
        result = {
            "status": "promoted",
            "verified": verify_enabled,
            "polished_file": "proof_polished.md",
            "raw_file": "proof_verified_raw.md",
            "tex_file": "proof.tex" if os.path.isfile(tex_file) else "",
            "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
        }
        print(f"  Polished proof verified and promoted to: {proof_out}")
    else:
        shutil.copy2(raw_file, proof_out)
        result = {
            "status": "kept_raw",
            "verified": False,
            "polished_file": "proof_polished.md" if os.path.isfile(polished_file) else "",
            "raw_file": "proof_verified_raw.md",
            "tex_file": "",
            "note": "Polished draft did not pass independent verification; kept verified raw proof.",
            "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
        }
        print("  Polished draft did not pass verification; kept verified raw proof at proof.md")

    _write(status_file, json.dumps(result, indent=2))
    return result
