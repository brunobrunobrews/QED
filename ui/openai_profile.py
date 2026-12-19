"""Opt-in model profile. Existing projects retain their pins unless explicitly selected."""
import copy
import projects

ASTRA="gpt-6.3-astra"
SOL="gpt-6.2-sol"
LUNA="gpt-6-luna"
GROUPS={
    (ASTRA,"xhigh"): ("chair","strategist","orchestrator","key_prover","single_prover",
                      "adversarial_reviewer","detailed_verifier","loose_verifier"),
    (ASTRA,"max"): ("escalated_verifier",),
    (ASTRA,"high"): ("architect","teacher","connector","cartographer","decomposer",
                     "regulator","strategy_judge","researcher","structural_verifier","lemma_verifier"),
    (SOL,"high"): ("worker","detail_prover","literature_survey","proof_writeup"),
    (SOL,"medium"): ("librarian","methodologist","extractor","proof_summary"),
    (LUNA,"low"): ("messenger",)
}


def apply(cfg):
    updated=copy.deepcopy(cfg)
    changes={}
    for (model,effort),roles in GROUPS.items():
        for role in roles:
            changes[role]=model
            changes[role+"_effort"]=effort
    for n in range(1,projects.quick(cfg)["strategist_count"]+1):
        changes[f"strategist_{n}"]=ASTRA
        changes[f"strategist_{n}_effort"]="xhigh"
    projects.apply_quick(updated,**changes)
    return updated
