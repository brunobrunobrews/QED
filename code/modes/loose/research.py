"""Resumable, branch-local Tight work requested by the standalone Loose lead."""
from dataclasses import dataclass
import json
from pathlib import Path
import re

from shared import agent_runner
from shared import board
from shared import hitl
from modes.tight import investigations
from shared import research_projects as rp
from shared import knowledge
from shared import private_review
from shared import prompt_text
from shared import safe_stop
from shared import settings
from modes.tight import strategies
from shared import subprojects as sp

REQUEST = re.compile(r"```qed-tight[ \t]*\r?\n(.*?)\r?\n```", re.S)
STAGES = ("survey", "map", "plan", "prove", "verify", "regulate", "pipeline", "investigate", "subproject")


@dataclass
class Gate:
    kind: str
    key: str
    summary: str

    def pending(self, root, cfg):
        return hitl.should_pause(root, cfg, self.kind, self.key)


def returned(item):
    """One returned request as labelled text: what was asked, then each part of the result."""
    request = item["request"]
    lines = [f"### {request.get('stage', 'request').capitalize()}: {request.get('question', '')}".rstrip(": ")]
    result = item["result"] if isinstance(item["result"], dict) else dict(result=item["result"])
    for key, value in result.items():
        body = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, indent=1)
        lines.append(f"{key.replace('_', ' ').capitalize()}:\n{body}")
    return "\n".join(lines)


def parse(reply):
    if not reply.startswith("```qed-tight"):
        return None
    block = REQUEST.fullmatch(reply)
    try:
        req = json.loads(block[1]) if block else None
    except ValueError:
        req = None
    if not isinstance(req, dict) or req.get("stage") not in STAGES:
        return {"error": "Return a valid qed-tight request with a supported stage."}
    if req["stage"] == "subproject":
        return dict(stage="subproject", project=req.get("project"))
    if req["stage"] == "investigate":
        if not isinstance(req.get("orders"), list) or not req["orders"]:
            return {"error": "Include investigation orders."}
        return dict(stage="investigate", orders=req["orders"])
    fields = ("question","context","why","stop_if","draft","feedback")
    if any(not isinstance(req.get(k,""),str) for k in fields):
        return {"error": "Use strings for the research assignment."}
    if not all(req.get(k,"").strip() for k in ("question","why","stop_if")):
        return {"error": "Supply the question, why and stop_if."}
    if req["stage"] == "regulate" and not req.get("feedback","").strip():
        return {"error": "Include the verification report as feedback."}
    if req["stage"] in ("verify","regulate") and not req.get("draft","").strip():
        return {"error": "Include the candidate text as draft."}
    plan = req.get("plan")
    if plan is not None and (not isinstance(plan,dict) or not isinstance(plan.get("steps"),list)
                             or not plan["steps"] or not all(isinstance(s,dict) and
                             isinstance(s.get("id"),str) and re.fullmatch(r"STEP[0-9]+",s["id"])
                             and isinstance(s.get("statement"),str) for s in plan["steps"])):
        return {"error":"Provide a valid plan with STEP identifiers and statements, or omit it."}
    if plan:
        ids = {step["id"] for step in plan["steps"]}
        keys = plan.get("key_steps",[])
        if len(ids) != len(plan["steps"]) or not isinstance(keys,list) or any(
                not isinstance(k,str) or k not in ids for k in keys):
            return {"error":"Supply distinct step IDs and a list of key_steps drawn from them."}
    return {k:req[k] for k in ("stage","plan",*fields) if k in req}


class Round:
    """Only the originating branch advances its request journal."""
    def __init__(self, out, branch, number):
        self.root = Path(out).resolve()
        self.branch = branch
        self.folder = self.root/"loose"/branch/"tight"
        self.file = self.folder/f"round-{number}.json"
        if self.file.resolve() != self.file:
            raise ValueError("Invalid Loose research directory.")
        self.data = json.loads(self.file.read_text("utf8")) if self.file.exists() else {"results":[]}

    def save(self):
        self.folder.mkdir(parents=True, exist_ok=True)
        sp.write(self.file, self.data)

    def submit(self, request):
        if request.get("error"):
            return request["error"]
        key = private_review.digest([self.branch,self.file.name,sp.read(self.root/"problem.tex"),request])[:20]
        if any(x["id"] == key for x in self.data["results"]):
            return "This request already returned. Integrate the existing report or explain a different test."
        self.data["pending"] = dict(id=key,request=request,goal=sp.lineage(self.root)[-1])
        self.save()
        return ""

    def instructions(self):
        # The Orchestrator's order rules arrive on request (help investigate), not in every round.
        text = prompt_text.load("loose/research")
        text += "\n" + json.dumps(dict(investigations=investigations.portfolio(self.root),projects=rp.portfolio(self.root),
                                    questions=knowledge.question_brief(self.root)), ensure_ascii=False)
        if self.data["results"]:
            text += "\n\n" + prompt_text.load("loose/research_results") + "\n\n" + "\n\n".join(map(returned, self.data["results"]))
        return text

    async def execute(self, cfg, prompts, opts, tracker):
        pending = self.data.get("pending")
        if not pending:
            return
        req, key = pending["request"], pending["id"]
        stage = req["stage"]
        if pending["goal"] != sp.lineage(self.root)[-1]:
            raise ValueError("The theorem changed during this research assignment.")
        root = str(self.root)
        await safe_stop.checkpoint()
        gate = Gate("loose_research", "loose-request-"+key,
                    f"Loose {self.branch} requests {stage}\n"+json.dumps(req,ensure_ascii=False,indent=2))
        if stage != "subproject" and gate.pending(root,cfg):
            return gate
        board.post(root, "orchestrator", f"Loose {self.branch} · {stage} · "+req.get("question","Research orders"),
                   to=["human"],type="event",parse_mentions=False,context={"chair_dispatch":"loose-start/"+key})
        if stage == "subproject":
            result = await rp.commission(root,cfg,tracker,req.get("project"),"loose/"+key,self.branch)
        elif stage == "investigate":
            result = await investigations.run(root,cfg,tracker,"loose/"+key,req["orders"])
        else:
            result = await self.tight(pending,cfg,prompts,opts,tracker)
            if isinstance(result,Gate):
                return result
        self.data["results"].append(dict(id=key,request=req,result=result))
        del self.data["pending"]
        self.save()
        board.post(root,"orchestrator",f"Loose {self.branch} · {stage} returned to the lead. Record in "
                   +self.file.relative_to(self.root).as_posix(), to=["human"], type="event",
                   parse_mentions=False, context={"chair_dispatch":"loose-return/"+key})

    async def tight(self, pending, cfg, prompts, opts, tracker):
        from modes.tight import prover as dp
        from shared import model_runner
        key, req = pending["id"], pending["request"]
        stage = req["stage"]
        root = self.root
        path = self.folder/key
        if not re.fullmatch("[0-9a-f]{20}",key) or path.resolve()!=path:
            raise ValueError("Invalid Tight request directory.")
        path.mkdir(parents=True,exist_ok=True)
        out = str(path)
        problem = path/"problem.tex"
        original = sp.read(root/"problem.tex")
        if not original or (problem.exists() and sp.read(problem)!=original):
            raise ValueError("The theorem changed during a Tight request.")
        if not problem.exists():
            dp.write_file(str(problem),original)
        help_dir = path/"human_help"
        help_dir.mkdir(exist_ok=True)
        focus = json.dumps({k:req[k] for k in ("question","context","why","stop_if") if k in req},ensure_ascii=False)
        for name in ("additional_prove_human_help_global.md","strategist_brief.md","additional_verify_rule_global.md"):
            target = help_dir/name
            if not target.exists():
                text = sp.read(root/"human_help"/name)
                if name!="additional_verify_rule_global.md":
                    text += "\n" + prompt_text.load("loose/assignment") + "\n" + focus
                dp.write_file(str(target),text)
        related = path/"related_info"/"related_work.md"
        if stage != "survey" and not related.exists():
            related.parent.mkdir(exist_ok=True)
            dp.write_file(str(related),sp.read(root/"related_info"/"related_work.md"))
        mapped = stage in ("map","pipeline")
        dc = cfg.get("decomposition") or {}
        tight = {**cfg, "prover":{**(cfg.get("prover") or {}),"mode":"tight"},
                 "decomposition":{**dc, "strategist":{**(dc.get("strategist") or {}),"enabled":mapped},
                    "research":{**(dc.get("research") or {}),"chair_led":False},
                    "subprojects":{"enabled":False}, "hitl":{"mode":"auto"}}}
        state = dp.DecompositionState(out)
        dp.configure_bank(out,tight)
        common = dict(state=state,problem_file=str(problem),config=tight,prompts_dir=prompts,
                      claude_opts=opts,tracker=tracker,decomp_logger=dp.DecompositionLogger(out))
        planning = dict(common,related_work_file=str(related))
        proof = Path(state.get_proof_dir())/"proof.md"
        result = dict(directory=path.relative_to(root).as_posix())
        context = dp.CURRENT_STATE.set(state)
        branch = dp.CURRENT_BRANCH.set(self.branch)
        recorded = dp.with_ledger(agent_runner.current(),str(root))
        async def dispatch(*a,**kw):
            await safe_stop.checkpoint()
            job = agent_runner.current_activity()
            with agent_runner.activity(**{**job,"mode":"tight","task":f"Loose {self.branch} · Tight {stage} · "
                                        + (job.get("task") or kw.get("call_name",""))}):
                return await recorded(*a,**kw)
        async def run():
            model_runner.set_stage(f"Loose {self.branch} · Tight {stage}")
            if stage=="survey":
                import pipeline
                if not pipeline.literature_survey_complete(out):
                    await pipeline.run_literature_survey(out,str(problem),opts,prompts,tight,tracker=tracker)
                return dict(result,survey=sp.read(related))
            if mapped:
                if not strategies.map_ready(out):
                    await dp.run_strategist(mode="MAP",**planning)
                result["map"] = strategies.load_map(out)
                if stage=="map":
                    return result
                gate = Gate("map","loose-map-"+key, "Review the Tight strategy map for Loose "+self.branch+
                            "\n"+json.dumps(result["map"],ensure_ascii=False))
                if gate.pending(str(root),cfg):
                    return gate
                if not strategies.assigned(out,1) and not strategies.assign(out,1):
                    return dict(result,blocked="No available strategy.")
                result["strategy"] = strategies.assigned(out,1)
            if not pending.get("planned"):
                if req.get("plan") and stage in ("prove","verify","regulate"):
                    state.save_decomposition(req["plan"])
                else:
                    await dp.run_decomposer(**planning)
                pending["planned"] = True
                self.save()
            state.decomposition = state.load_decomposition()
            result["plan"] = state.decomposition
            if stage=="plan":
                return result
            if stage not in ("verify","regulate"):
                gate = Gate("plan","loose-plan-"+key,"Review the Tight plan for Loose "+self.branch+
                            "\n"+json.dumps(result["plan"],ensure_ascii=False))
                if gate.pending(str(root),cfg):
                    return gate
            if mapped:
                await knowledge.map_event(out,tight,tracker,"plan-1",
                    dict(route=result["strategy"],revision=1,plan=state.decomposition))
            proof.parent.mkdir(parents=True,exist_ok=True)
            if not pending.get("written"):
                if stage in ("verify","regulate"):
                    dp.write_file(str(proof),req["draft"])
                else:
                    writers = await dp.run_proof_writers(**planning)
                    phase, blocked = dp.blocked_report(writers)
                    if blocked:
                        return dict(result,blocked=blocked,phase=phase)
                pending["written"] = private_review.digest(sp.read(proof))
                self.save()
            result["draft"] = sp.read(proof)
            if not result["draft"] or pending["written"]!=private_review.digest(result["draft"]):
                return dict(result,blocked="The draft is missing or changed. Request a fresh check.")
            if stage=="prove":
                return result
            if stage=="regulate":
                common.pop("problem_file")
                decision = await dp.run_regulator(verification_report=req["feedback"],proof_file=str(proof),**common)
                return dict(result,recommendation=decision,report=sp.read(proof.parent/"regulator_decision.md"))
            check = await dp.run_verification_cascade(proof_file=str(proof),**common)
            if sp.read(proof)!=result["draft"] or sp.read(problem)!=original:
                return dict(result,blocked="Verification inputs changed. Request a fresh check.")
            return dict(result,check=check,reports={p.name:sp.read(p) for p in proof.parent.glob("*verification.md")
                                                   if p.is_file() and p.resolve().is_relative_to(path)})
        try:
            with agent_runner.use(dispatch):
                returned = await run()
            if isinstance(returned,dict):
                for note in (path/"research").glob("note-*.json"):
                    knowledge.save_note(str(root),f"loose/{self.branch}/{key}",sp.read_object(note))
            return returned
        finally:
            dp.CURRENT_BRANCH.reset(branch)
            dp.CURRENT_STATE.reset(context)
