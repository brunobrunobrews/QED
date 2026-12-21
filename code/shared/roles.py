"""Role resolution: which provider, model and effort an agent uses.

One resolver for the runner, the strategist panel, Loose Mode, the writeup and
the UI. A role's own keys win over its tier; the tier comes from the project's
``tiers:`` and, failing that, from config.yaml. Call-time overlays (a live model
handoff or effort change) are applied later by ``model_runner``.
"""
from __future__ import annotations

import re

from shared import settings

PROVERS = frozenset(("single_prover", "key_prover", "detail_prover", "loose_prover"))

# The Tight Mode agents configured under decomposition.models.
AGENTS = ("decomposer", "single_prover", "regulator", "structural_verifier", "detailed_verifier",
          "key_prover", "detail_prover", "strategist", "strategy_judge")


# Board handles and internal review task names are distinct from model settings.
# In particular, "adversarial" is already the independent feature switch.
PRIVATE = {"structure": "decomposer", **{f"idea{i}": f"strategist_{i}" for i in range(1,6)},
           "monitor": "synthesizer", "extract": "synthesizer", "chair": "strategist",
           "lemma": "lemma_verifier", "teacher": "synthesizer", "synthesizer": "synthesizer",
           "cartographer": "synthesizer", "proposer": "decomposer", "critic": "adversarial_reviewer",
           "immune": "immune", "researcher": "researcher"}
SPECIALISTS = ("messenger", "synthesizer", "immune", "lemma_verifier", "researcher",
               "teacher", "connector", "extractor", "cartographer", "adversarial_reviewer")


def model_role(handle):
    if handle == "network":
        return "messenger"
    if handle == "loose_prover":
        return "key_prover"
    if handle in ("teacher", "cartographer", "connector", "extractor"):
        return "synthesizer"
    if handle in ("adversarial", "adversarial_reviewer"):
        return "immune"
    return handle


def activity_handle(model_key):
    """The same identity in the Activity roster, live calls, ledger and Board."""
    if model_key == "messenger":
        return "network"
    if model_key == "adversarial_reviewer":
        return "immune"
    return model_key


def active_specialists(config):
    """Only check provider prerequisites for work this project can commission."""
    policy = settings.research(config)
    mode = settings.research_mode(config)
    yield "messenger"
    if mode == "hybrid":
        yield "synthesizer"
        if policy.get("immune", policy.get("adversarial", True)):
            yield "immune"
        if settings.bank(config)["independent_verify"]:
            yield "lemma_verifier"
        yield "researcher"
        return
    yield "teacher"
    if policy["adversarial"]:
        yield "adversarial_reviewer"
    if settings.bank(config)["independent_verify"]:
        yield "lemma_verifier"
        if settings.harness_mode(config) == "tight" and settings.bank(config)["enabled"]:
            yield "extractor"
    if policy["quota_only"]:
        yield "cartographer"
        if settings.parallel(config)["lightbulb"]:
            yield "connector"
        if policy["hybrid"]:
            yield "researcher"


def tier(config: dict | None, name: str) -> dict | None:
    """The tier's settings, or None when neither the project nor config.yaml defines it."""
    own = ((config or {}).get("tiers") or {})
    if name in own:
        return dict(own[name] or {})
    if name == "orchestrator" and own.get("strategist"):
        return dict(own["strategist"])
    if name == "librarian" and own.get("worker"):
        return dict(own["worker"])
    base = settings.value({}, "tiers", name, default=None)
    return dict(base) if isinstance(base, dict) else None


def apply_tier(config: dict | None, role_cfg: dict | None, default_tier: str | None = None) -> dict:
    """Resolve ``tier:`` (or ``default_tier`` when the role names no provider).

    Raises ValueError for a tier nobody defines.
    """
    raw = dict(role_cfg or {})
    name = raw.pop("tier", None) or (default_tier if "provider" not in raw else None)
    if not name:
        return {"provider": "claude", **raw} if raw else raw
    base = tier(config, name)
    if base is None:
        raise ValueError(f"Unknown tier {name!r}; define it under tiers: in config.yaml.")
    return {"provider": "claude", **base, **raw}


def raw(config: dict | None, name: str) -> dict:
    """The unresolved settings of a Tight Mode agent (project, else config.yaml)."""
    if name == "loose_prover":
        name = "key_prover"
    own = (((config or {}).get("decomposition") or {}).get("models") or {}).get(name)
    if name == "key_prover" and config:
        legacy = (config.get("loose") or {}).get("prover")
        if legacy and (not own or (settings.harness_mode(config) == "loose"
                       and legacy != {"tier": "strategist"})):
            own = legacy
    if own:
        # Old project files copied the Architect default, sometimes with
        # an effort override. Keep explicit model pins and effort choices.
        if (name == "key_prover" and own.get("tier") in (None, "architect")
                and not own.get("model") and not own.get("provider")
                and name not in (config.get("agent_pins") or [])):
            return dict(own, tier="strategist")
        if name == "strategist" and own.get("tier") == "strategist":
            return dict(own, tier="orchestrator")
        return dict(own)
    base = settings.value({}, "decomposition", "models", name, default=None)
    if base is None and name in ("synthesizer", "teacher", "cartographer", "connector", "extractor"):
        base = settings.value({}, "decomposition", "models", "synthesizer", default=None) or settings.value({}, "decomposition", "models", "teacher", default=None)
    if base is None and name in ("immune", "adversarial_reviewer"):
        base = settings.value({}, "decomposition", "models", "immune", default=None) or settings.value({}, "decomposition", "models", "adversarial_reviewer", default=None)
    return dict(base) if isinstance(base, dict) else {"provider": "claude"}


def agent(config: dict | None, name: str) -> dict:
    """The resolved settings of a Tight Mode agent; always has a provider."""
    spec = raw(config, name)
    default = None
    if name in SPECIALISTS or name == "methodologist":
        default = settings.value({}, "decomposition", "models", name, "tier", default=None)
    role = apply_tier(config, spec, default)
    if not isinstance(role, dict) or "provider" not in role:
        raise ValueError(f"decomposition.models.{name} must name a provider or a tier.")
    return role


def seat(config: dict | None, idx: int) -> dict:
    """Strategist panel seat ``idx`` (1-based): the strategist role with the seat's overrides.

    A seat that names its own tier is resolved against that tier.
    """
    seats = settings.section(config, "decomposition", "strategist").get("models")
    override = seats[idx - 1] if isinstance(seats, list) and 0 <= idx - 1 < len(seats) else None
    override = dict(override) if isinstance(override, dict) else {}
    if override.get("tier"):
        return apply_tier(config, override)
    # The Orchestrator has its own agent override. Panelists inherit the tier independently.
    base = (config or {}).get("tiers", {}).get("strategist") or agent(config, "strategist")
    return {**base, **override}


def escalation_override(config: dict | None) -> dict | None:
    """Role override for re-running a verification pass at a stronger tier.

    ``verification_cascade.escalate_tier`` (default ``architect``) names an
    entry under ``tiers:``; returns None when it is unset or undefined.
    """
    cfg = config or {}
    cascade = (cfg.get("decomposition", {}) or {}).get("verification_cascade", {}) or {}
    custom = ((cfg.get("decomposition") or {}).get("models") or {}).get("escalated_verifier")
    if custom:
        return dict(apply_tier(cfg, custom), tier_name=custom.get("tier", "escalated_verifier"))
    tier_name = cascade.get("escalate_tier", "architect")
    tiers = cfg.get("tiers", {}) or {}
    if not tier_name or tier_name not in tiers:
        return None
    return dict(tiers[tier_name] or {}) | {"tier_name": tier_name}


def model(config: dict | None, handle: str) -> dict:
    """Resolve provider/model/effort config for any Hybrid or Tight handle."""
    name = model_role(handle)
    if re.fullmatch(r"strategist_[1-5]", name):
        return seat(config, int(name[-1]))
    if name in ("loose_prover", "loose_verifier"):
        return apply_tier(config, (config.get("loose") or {}).get(name[6:]), "strategist")
    if name in ("literature_survey", "proof_summary", "proof_writeup"):
        return apply_tier(
            config,
            (config.get("pipeline") or {}).get(name),
            "architect" if name == "proof_writeup" else "librarian",
        )
    models = ((config or {}).get("decomposition") or {}).get("models") or {}
    if name == "escalated_verifier" and not models.get(name):
        name = "detailed_verifier"
    return agent(config, name)
