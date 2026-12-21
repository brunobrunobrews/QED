"""Scripted integration checks. No provider calls or live projects."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, AsyncMock

from shared import agent_runner
from shared import decision_inbox as inbox
from shared import hitl
from modes.tight import investigations
from modes.loose import prover as loose_prover
from modes.loose import research as lr
from shared import safe_stop
from shared import settings


def block(kind, data):
    return "```qed-" + kind + "\n" + json.dumps(data) + "\n```"


class Team(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.out = temp.name
        self.problem = self.root/"problem.tex"
        self.problem.write_text("Test theorem.")
        cfg = settings.defaults()
        cfg["prover"]["mode"] = "loose"
        cfg["loose"].update(brainstorm=False,max_verify_rounds=1)
        d = cfg["decomposition"]
        d.update(prover_mode="single",hitl={"mode":"auto"})
        d["strategist"].update(count=3,route_brief=False,min_strategies=1)
        d["parallel"]["branches"] = 1
        self.cfg = cfg
        self.prompts = str(Path(__file__).resolve().parents[2]/"prompts")
        self.runner = agent_runner.Scripted({})
        self.enterContext(agent_runner.use(self.runner))
        self.params = dict(problem_file=str(self.problem), output_dir=self.out, prompts_dir=self.prompts,
                           config=self.cfg, claude_opts={})
        self.referee = self.enterContext(patch("shared.proof_writeup.run_independent_verifier",
                                                AsyncMock(return_value=(True,"PASS"))))
        self.question = dict(question="Try parity",why="Choose a route",stop_if="Gap or witness")
        self.plan = dict(steps=[dict(id="STEP1",statement="Parity")],key_steps=[])
        self.runner.script.update(decomposer_create=json.dumps(self.plan),private_cartographer="{}",
              strategist_chair_map="```yaml\nstrategies:\n  - id: ST1\n    name: Parity\n```\n# Ideas",
              strategist_="independent route", single_prover="Team draft",
              proof_verify_structural="Overall Verdict: FAIL\nMissing parity",
              proof_verify_detailed="Overall Verdict: FAIL",
              private_monitor="{}")

    async def test_real_pipeline_returns_to_same_round_for_final_referee(self):
        self.runner.script["loose_prover_main_r1"] = [block("tight",dict(self.question,stage="pipeline")),
                                                       "Lead solution"]
        answer = await loose_prover.run_loose_prover(**self.params)
        self.assertEqual(answer,"Lead solution")
        self.referee.assert_awaited_once()
        self.assertTrue(any("proof_verify_structural" in s for s in self.runner.names()))
        self.assertIn("Team draft", self.runner.calls[-1]["prompt"])
        self.assertIn("Missing parity", self.runner.calls[-1]["prompt"])
        self.assertEqual(self.runner.names().count("loose_prover_main_r1"),2)
        self.assertFalse((self.root/"decomposition/attempt_1").exists())
        self.assertEqual(self.problem.read_text(),"Test theorem.")

    async def test_hitl_and_stop_resume_same_request(self):
        self.cfg["decomposition"]["hitl"] = {"mode":"hitl"}
        self.runner.script["loose_prover_main_r1"] = [block("tight",dict(self.question,stage="prove")),"Final"]
        async def lead():
            return await loose_prover.run_loose_prover(**self.params)
        self.assertIsNone(await lead())
        self.assertEqual(hitl.active_gate(self.out)["kind"],"loose_research")
        self.assertEqual(len(self.runner.calls),1)
        hitl.approve(self.out)
        self.assertIsNone(await lead())
        self.assertEqual(hitl.active_gate(self.out)["kind"],"plan")
        hitl.approve(self.out)
        with patch("modes.tight.prover.run_proof_writers",side_effect=safe_stop.SafeStop):
            with self.assertRaises(safe_stop.SafeStop):
                await lead()
        self.assertEqual(await lead(),"Final")
        self.assertEqual(self.runner.names().count("decomposer_create"),1)
        self.assertEqual(self.runner.names().count("loose_prover_main_r1"),2)

    async def test_loose_owner_report(self):
        order = dict(self.question,op="authorize",owner="key_prover",reason="stalled",scope="parity",
                     claim="Odd",assumptions="n=3",test="count",success="use",failure="move on")
        self.runner.script["loose_prover_main_r1"] = [block("tight",dict(stage="investigate",orders=[order])),"Final"]
        self.runner.script["investigation_key_prover"] = "A witness"
        await loose_prover.run_loose_prover(**self.params)
        self.assertEqual(investigations.portfolio(self.out)[0]["latest"],"A witness")
        self.assertIn("A witness",self.runner.calls[-1]["prompt"])

    async def test_draft_check_isolated_and_deduplicated(self):
        original = self.root/"proof.md"
        original.write_text("Lead draft")
        request = dict(self.question,stage="verify",draft="Peer draft",plan=self.plan)
        for b in ("main","b2"):
            r = lr.Round(self.out,b,1)
            self.assertFalse(r.submit(request))
            await r.execute(self.cfg,self.prompts,{},None)
            self.assertIn("already returned",r.submit(request))
            self.assertEqual(original.read_text(),"Lead draft")
            self.assertEqual(r.data["results"][0]["result"]["draft"],"Peer draft")
        self.assertFalse(self.referee.called)

    async def test_regulator_can_advise_without_moving_the_branch(self):
        self.runner.script["regulator_decide"]="Decision: REVISE_PROOF\\n\\nAdd a parity argument."
        r = lr.Round(self.out,"main",1)
        req = dict(self.question,stage="regulate",feedback="Missing parity",draft="Attempt",plan=self.plan)
        self.assertFalse(r.submit(req))
        await r.execute(self.cfg,self.prompts,{},None)
        self.assertIn("parity",r.data["results"][0]["result"]["report"])
        self.assertFalse((self.root/"proof.md").exists())
        self.assertFalse(self.referee.called)

    async def test_malformed_request_never_becomes_a_proof(self):
        self.runner.script["loose_prover_main_r1"]=["```qed-tight\n{}\n```","Good draft"]
        self.assertEqual(await loose_prover.run_loose_prover(**self.params),"Good draft")
        self.assertIn("valid qed-tight",self.runner.calls[-1]["prompt"])

    def test_stale_and_legacy_guidance(self):
        inbox.start(self.out,1,"launch")
        beat=dict(switch_run="launch",active=[dict(call="hybrid_strategist_1",activity=dict(mode="hybrid"))])
        self.assertIsNone(inbox.active(self.out,beat))
        beat["decision_guidance"]=True
        for kind in ("delegate","decision"):
            inbox.send(self.out,1,"launch",kind,"")
        self.assertEqual(len(inbox.active(self.out,beat)["messages"]),2)
        with self.assertRaises(ValueError):
            inbox.send(self.out,1,"old","decision","")
        inbox.finish(self.out,1,[2])
        self.assertIsNone(inbox.active(self.out,beat))
        self.assertFalse(inbox.view(self.out,1)["messages"][0]["acknowledged"])


class Referee(unittest.IsolatedAsyncioTestCase):
    async def test_concurrent_drafts_never_share_a_report(self):
        import asyncio
        from shared import qed_tool
        async def verifier(*, report_file, proof_file, **_):
            await asyncio.sleep(0.05)  # both checks are in flight together
            Path(report_file).write_text("Overall Verdict: " + Path(proof_file).read_text(), "utf8")
            return Path(proof_file).read_text() == "PASS", Path(report_file).read_text()
        with tempfile.TemporaryDirectory() as out:
            for name in ("good", "bad"):
                Path(out, name).write_text("PASS" if name == "good" else "FAIL", "utf8")
            with patch("shared.proof_writeup.run_independent_verifier", verifier), \
                    patch.object(qed_tool, "record_milestone"):
                good, bad = await asyncio.gather(qed_tool.referee(out, str(Path(out, "good")), {}, None),
                                                 qed_tool.referee(out, str(Path(out, "bad")), {}, None))
        self.assertEqual((good["verdict"], bad["verdict"]), ("PASS", "FAIL"))
        self.assertNotEqual(good["report_file"], bad["report_file"])
