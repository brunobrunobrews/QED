"""Integration tests use disposable project families and scripted providers."""
import asyncio
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from shared import agent_runner
from shared import board
from shared import family_capacity
from modes.tight import hybrid_chair
from modes.tight import investigations as inv
from shared import knowledge
from shared import safe_stop
from shared import subagents


def question(test="find a selector"):
    return dict(claim="For every G there exists e", assumptions="simple planar G", test=test,
                success="use in STEP5", failure="rule out a method", why="needed for ST1",
                stop_if="witness or counterexample")


def grant(qid, **extra):
    return dict(dict(id=qid, op="authorize", reason="cheapest test", scope="ST1 selection"), **extra)


class Ownership(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out = str(self.root)
        (self.root/"problem.tex").write_text("test theorem")
        self.cfg = dict(decomposition=dict(strategist=dict(enabled=True, count=3),
            parallel=dict(max_concurrent_agents=2), research=dict(chair_led=True)))
        self.runner = agent_runner.Scripted({})
        self.enterContext(agent_runner.use(self.runner))

    def propose(self, **kw):
        return inv.propose(self.out, "key_prover_a1_r1_p1", dict(question(), **kw), "attempt-1")

    async def test_question_is_a_note_until_a_reviewed_order(self):
        from modes.tight import research_landscape
        note = dict(question="Why do all witnesses contain twins?", conditions="odd cycles",
                    evidence="graphs 8 and 12", why="possible alternative reduction",
                    challenge="unique selector", test="remove one twin", interested=True,
                    actor="forged", address="forged", status="verified", owner="teacher")
        block = chr(96)*3 + "qed-finding\n" + json.dumps(note) + "\n" + chr(96)*3
        self.runner.script["(?:investigation|turn)_key_prover"] = "No proof.\n" + block
        for _ in range(2):
            answer = await hybrid_chair.work(self.out, self.cfg, None, "key_prover",
                "key_prover_j1_b1", 1, "test", "check the selector", assignment="research_branch")
            self.assertEqual(answer, "No proof.")
        self.assertEqual(len(self.runner.calls), 2)
        item, = knowledge.search(self.out, "twins")
        self.assertEqual(item["kind"], "question")
        self.assertEqual(item["status"], "advisory")
        self.assertEqual(item["statement"]["address"], "key_prover_j1_b1")
        self.assertNotIn("owner", item["statement"])
        self.assertFalse(inv.portfolio(self.out))
        summary = knowledge.question_brief(self.out)
        self.assertEqual(summary["unassigned"], 1)
        self.assertTrue(summary["recent"][0]["interested"])
        evidence, targets, recipients = research_landscape.inputs(self.out)
        key = item["id"]
        self.assertIn(key, targets)
        self.assertNotIn(key, evidence)
        self.assertEqual(recipients[key][1], "key_prover_j1_b1")
        order = dict(question(), op="authorize", owner="adversarial", scope="odd cycles",
                     from_question=key, reason="test the exception")
        with self.assertRaises(ValueError):
            inv.decide(self.out, self.cfg, "bad", [order, dict(order, from_question="../forged")])
        self.assertFalse(inv.portfolio(self.out))
        with self.assertRaises(ValueError):
            inv.decide(self.out, self.cfg, "incomplete", [dict(order, stop_if="")])
        qid, = inv.decide(self.out, self.cfg, "order", [order])
        self.assertEqual(inv.decide(self.out, self.cfg, "order", [order]), [qid])
        self.assertEqual(knowledge.question_brief(self.out)["unassigned"], 0)
        self.assertEqual(knowledge.linked_tests(self.out)[key][0]["id"], self.root.name + "/" + qid)
        self.assertNotIn(key, research_landscape.inputs(self.out)[1])
        self.assertEqual(inv.portfolio(self.out)[0]["owner"], "adversarial")
        self.assertEqual(len(self.runner.calls), 2)

    def test_incomplete_question_can_preserve_a_valid_legacy_finding(self):
        self.assertIsNone(knowledge.save_note(self.out, "teacher", dict(question="speculation")))
        data = dict(claim="odd", conditions="integer", evidence="n=3", next="count", question="why?")
        knowledge.save_note(self.out, "teacher", data)
        item, = knowledge.records(self.out)
        self.assertEqual(item["kind"], "finding")
        self.assertNotIn("question", item["statement"])

    def test_custom_specialty_retains_assigned_role(self):
        q = self.propose()
        inv.decide(self.out, self.cfg, "custom", [grant(q,custom="parity specialist")])
        job = inv.read(self.out)["tasks"][q]
        self.assertEqual(job["custom"], "parity specialist")
        self.assertEqual(job["owner"], "key_prover_a1_r1_p1")

    async def test_one_claim_different_tests_no_spending_and_no_verdict(self):
        q = self.propose()
        self.assertEqual(q,self.propose())
        self.assertNotEqual(q,self.propose(test="challenge parity"))
        self.assertNotEqual(q,self.propose(assumptions="nonplanar G"))
        items = list(knowledge.records(self.out))
        self.assertEqual(len([r for r in items if r["kind"]=="claim"]),2)
        self.assertFalse(self.runner.calls)
        self.assertTrue(all(t["state"]=="proposed" for t in inv.portfolio(self.out)))
        self.assertFalse(any(r["status"]=="verified" for r in knowledge.records(self.out)))

    async def test_autonomous_delegation_and_integration(self):
        q=self.propose()
        child=dict(question("check odd path"),owner="detail_prover",support_for=q,
                   dependency="test parity",scope="ST1 selection",speculative=False)
        self.runner.script["investigation_key_prover"] = [json.dumps(dict(report="initial finding",
            integration="need path",children=[child,dict(child,test="tangent",scope="different")])),
            '{"report":"we can exclude odd cycles"}']
        self.runner.script["investigation_detail_prover"] = "odd witness"
        result=await inv.run(self.out,self.cfg,None,"x",[grant(q,authority="autonomous")])
        self.assertIn("exclude",result[0]["report"])
        self.assertIn("odd witness", self.runner.calls[-1]["prompt"])
        self.assertEqual(len(self.runner.calls),3)
        self.assertEqual(sorted(r["state"] for r in inv.portfolio(self.out)),["proposed","review","review"])
        self.assertEqual(len(board.read_all(self.out)),1)
        self.assertIn("error",await inv.run(self.out,self.cfg,None,"y",[grant(q)]))
        self.assertEqual(len(self.runner.calls),3)

    async def test_stop_replay_preserves_completed_owners(self):
        a=self.propose()
        b=self.propose(test="B")
        orders=[grant(a),grant(b,owner="decomposer")]
        self.runner.script["investigation_key_prover"]="complete"
        def interrupt(call):
            raise safe_stop.SafeStop()
        self.runner.script["investigation_decomposer"]=interrupt
        with self.assertRaises(safe_stop.SafeStop):
            await inv.run(self.out,self.cfg,None,"x",orders)
        self.runner.script["investigation_decomposer"]="done"
        await inv.run(self.out,self.cfg,None,"x",orders)
        self.assertEqual(len([n for n in self.runner.names() if "key_prover" in n]),1)
        self.assertTrue(all(t["state"]=="review" for t in inv.portfolio(self.out)))

    async def test_expired_owner_cannot_commit_or_expand(self):
        q=self.propose()
        inv.decide(self.out,self.cfg,"x",[grant(q,authority="autonomous")])
        row=inv._claim(self.out,"x","launch-1")
        self.assertIsNone(inv._claim(self.out,"x","launch-1"))
        inv.decide(self.out,self.cfg,"y",[dict(id=q,op="pause",reason="lost relevance")])
        inv._finish(self.out,row,"late",{})
        data=inv.read(self.out)["tasks"][q]
        self.assertEqual(data["state"],"paused")
        self.assertTrue(data["returns"][0]["superseded"])

    async def test_retiring_one_route_preserves_shared_work(self):
        q=self.propose()
        with patch("modes.tight.strategies.statuses",return_value={"ST1":{"status":"abandoned"},"ST2":{"status":"active"}}):
            inv.decide(self.out,self.cfg,"a",[grant(q,routes=["ST1","ST2"])])
            inv.reconcile(self.out)
        self.assertEqual(inv.portfolio(self.out)[0]["state"],"authorized")
        with patch("modes.tight.strategies.statuses",return_value={"ST1":{"status":"abandoned"},"ST2":{"status":"failed"}}):
            inv.reconcile(self.out)
        self.assertEqual(inv.portfolio(self.out)[0]["state"],"paused")

    async def test_proposals_strip_and_reject_unauthorized_spending(self):
        payload = dict(question(), authority="autonomous",state="active",verified=True)
        block="\x60\x60\x60qed-question\n"+json.dumps(payload)+"\n\x60\x60\x60"
        self.runner.script["key_prover"]="answer\n"+block
        result = await agent_runner.call({}, "work", self.out, self.cfg, call_name="key_prover_a1_r1_p1")
        self.assertEqual(result.strip(),"answer")
        row=inv.portfolio(self.out)[0]
        self.assertEqual((row["state"],row["authority"]),("proposed","direct"))
        self.assertNotIn("verified",row)
        self.assertIn("error",await inv.run(self.out,self.cfg,None,"a",[grant(row["id"]),{}]))
        self.assertEqual(inv.portfolio(self.out)[0]["state"],"proposed")

    async def test_followup_requires_distinct_evidence_and_preserves_full_return(self):
        q=self.propose()
        def helper(test,integration=""):
            return "\x60\x60\x60qed-subagents\n"+json.dumps([dict(question(),task=test,
                         integration=integration)])+"\n\x60\x60\x60"
        self.runner.script["investigation_key_prover.*_subagent"]="a"*7000+"tail"
        self.runner.script["investigation_key_prover"]=[helper("odd"), helper("even","odd failed"),
                                                helper("even","duplicate"), "done"]
        await inv.run(self.out,self.cfg,None,"x",[grant(q,authority="delegated")])
        self.assertEqual(len(subagents.records(self.out)),2)
        self.assertTrue(all(r["result"].endswith("tail") for r in subagents.records(self.out)))
        self.assertIn("tail",self.runner.calls[2]["prompt"])

    async def test_conditional_report_and_exact_promotion(self):
        q = self.propose()
        self.runner.script["investigation_key_prover"] = json.dumps(dict(report="conditional result",
            unresolved=["odd case"], blocked=True, verified=True))
        await inv.run(self.out, self.cfg, None, "x", [grant(q)])
        claim, = (r for r in knowledge.records(self.out) if r["kind"] == "claim")
        self.assertEqual(claim["status"], "conditional")
        self.assertEqual(claim["statement"]["unresolved_by_test"][q], ["odd case"])
        payload = dict(investigation=q, theorem=question()["claim"])
        history = inv.promotion(self.out, payload, "ST1", "STEP3")
        self.assertEqual(history["research_history"]["reports"], ["conditional result"])
        with self.assertRaises(ValueError):
            inv.promotion(self.out, dict(payload, theorem="stronger"), "ST1", "STEP3")

    async def test_mapped_agent_cannot_commission_unjustified_helper(self):
        self.runner.script["decomposer_initial"] = [
            '\x60\x60\x60qed-subagents\n[{"task":"unrelated tangent"}]\n\x60\x60\x60', "done"]
        result = await agent_runner.call({}, "work", self.out, self.cfg, call_name="decomposer_initial")
        self.assertEqual(result, "done")
        self.assertFalse(subagents.records(self.out))
        self.assertIn("stop_if", self.runner.calls[0]["instructions"])

    async def test_resume_gets_fresh_mailbox_and_private_reviews_are_isolated(self):
        from shared import model_runner
        args = (self.out, "launch", self.cfg, self.root)
        async with family_capacity.turn(*args, "private_review") as private:
            self.assertEqual(private, "")
        async with family_capacity.turn(*args, "agent") as first:
            async with family_capacity.turn(*args, "agent") as second:
                self.assertNotEqual(first, second)
                self.assertEqual(model_runner._resume_key("agent", first, None),
                                 model_runner._resume_key("agent", second, None))
                text = model_runner._resume_text(first + second, False, "provider-session", None)
                self.assertTrue(text.endswith(second.strip()))
                self.assertNotIn(first.strip(), text)

    @unittest.skipUnless(shutil.which("pwsh"), "requires PowerShell")
    async def test_optional_notice_powershell_check(self):
        async with family_capacity.turn(self.out, "test-launch", self.cfg, self.root, "agent") as hint:
            command = re.search(r"`(\$note = [^`]+)`", hint)[1]
            name = re.search(r"\.qed-message-[0-9a-f]{32}\.md", hint)[0]
            for expected in ("", "WRAP_UP", "CONTINUE"):
                if expected:
                    (self.root / name).write_text(expected, encoding="utf8")
                result = await asyncio.to_thread(
                    subprocess.run, ["pwsh", "-NoProfile", "-NonInteractive", "-Command", command],
                    cwd=self.root, capture_output=True, text=True, timeout=15)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.strip(), expected)

    async def test_notice_is_scoped_and_retractable(self):
        run="test-launch"
        args=(self.out,run,self.cfg,self.root,"hybrid_strategist_3")
        async with family_capacity.turn(*args) as hint:
            self.assertIn(".qed-message-",hint)
            safe_stop.request_tree(self.out,{self.out:dict(switch_run=run,abort_safe_stop=True)})
            await asyncio.sleep(.46)
            self.assertFalse(list(self.root.glob(".qed-message-*")))
            safe_stop.request_tree(self.out,{self.out:dict(switch_run=run,abort_safe_stop=True)},wrap_up=True)
            await asyncio.sleep(.46)
            file,=self.root.glob(".qed-message-*")
            self.assertIn("Safe Stop Now",file.read_text("utf8"))
            self.assertTrue(safe_stop.abort(self.out,run,safe_stop.pending_id(self.out,run)))
            await asyncio.sleep(.46)
            self.assertEqual(file.read_text("utf8").splitlines()[0], "CONTINUE")
            self.assertIn("cancelled", file.read_text("utf8"))
            async with family_capacity.turn(*args) as new_call:
                await asyncio.sleep(.5)
                self.assertEqual(list(self.root.glob(".qed-message-*.md")), [file])
                self.assertNotIn(file.name, new_call)
            safe_stop.request_tree(self.out,{self.out:dict(switch_run=run,abort_safe_stop=True)},wrap_up=True)
            await asyncio.sleep(.5)
            self.assertEqual(file.read_text("utf8").splitlines()[0], "WRAP_UP")
        self.assertFalse(file.exists())

    async def test_linked_test_can_leave_a_question_open_and_teacher_gets_both(self):
        from modes.tight import research_landscape
        knowledge.save_note(self.out, "teacher", dict(question="Which pairing?", conditions="cycles",
            evidence="two examples", why="test reduction"))
        ref = knowledge.question_brief(self.out)["recent"][0]["id"]
        order = dict(question(), op="authorize", from_question=ref, reason="test reduction",
                     scope="two examples", owner="key_prover")
        self.runner.script["investigation_key_prover"] = json.dumps(dict(report="conditional",
            unresolved=["boundary parity"], blocked=True))
        await inv.run(self.out, self.cfg, None, "run", [order])
        brief = knowledge.question_brief(self.out)
        self.assertEqual(brief["unassigned"], 0)
        self.assertEqual(brief["revisit"][0]["tests"][0]["unresolved"], ["boundary parity"])
        self.assertIn("boundary parity", research_landscape.inputs(self.out)[1][ref]["gap"])
        self.runner.script["private_teacher"] = json.dumps(dict(answer="Still conditional"))
        answer = await knowledge.consult(self.out, self.cfg, None, ref)
        self.assertIn("boundary parity", answer)
        self.assertIn("Which pairing?", answer)

    async def test_older_observations_reach_the_map_and_recall_batch(self):
        from modes.tight import research_landscape
        knowledge.save_note(self.out, "decomposer", dict(claim="reversible monodromy",
            conditions="torus", evidence="transport", next="try conjugation"))
        old, = knowledge.records(self.out)
        for i in range(32):
            knowledge.save_note(self.out, "worker", dict(claim=f"unrelated {i}",
                conditions="x", evidence="none", next="try y"))
        knowledge.save_note(self.out, "teacher", dict(question="Which invariant?",
            conditions="cycle", evidence="sample", why="reduction"))
        edge = {"from":old["id"],"to":"ST1","relation":"suggests","confidence":"low","why":"transport"}
        self.runner.script["private_cartographer"] = json.dumps(dict(edges=[
            edge, dict(edge, relation="requires"), dict(edge, to="unlinked/note-forged")]))
        await knowledge.map_event(self.out,self.cfg,None,"plan-1","monodromy on the torus")
        self.assertIn(old["id"], self.runner.calls[-1]["prompt"])
        graph = inv.graph(self.out)
        only, = graph["edges"]
        self.assertEqual(only["source"], old["id"])
        self.assertEqual(only["relation"], "suggests")
        self.runner.script.update(private_teacher="{}", private_monitor='{"leads":[]}')
        await research_landscape.refresh(self.out, self.cfg, None)
        for call in self.runner.calls[-2:]:
            self.assertIn("reversible monodromy", call["prompt"])
            self.assertIn("transport", call["prompt"])
        self.assertIn(old["id"], research_landscape.portfolio(self.out)["related_sources"])

    async def test_historical_map_versions_do_not_alias_steps(self):
        e = {"from":"STEP1","to":"ST1","confidence":"high","relation":"requires","why":"test"}
        self.runner.script["private_cartographer"] = json.dumps(dict(edges=[e]))
        for r in (1,2):
            await knowledge.map_event(self.out,self.cfg,None,"plan-1",
                dict(revision=r,route="ST1",plan=dict(steps=[dict(id="STEP1",statement=f"claim {r}")])))
        graph=inv.graph(self.out)
        self.assertEqual(len({edge["source"] for edge in graph["edges"]}),2)
        self.assertEqual(len(graph["claims"]),2)

    def test_call_capacity_is_shared_and_released(self):
        folder=self.root/"slots"
        with family_capacity.reserve(folder,1):
            self.assertIsNone(family_capacity.reserve(folder,1))
        with family_capacity.reserve(folder,1):
            pass
