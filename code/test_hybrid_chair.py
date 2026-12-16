import asyncio
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

import agent_runner
import board
import chair_branch
import dialogue
import hitl
import hybrid_chair
import private_review
import roles
import safe_stop
import subprojects as sp


class ResearchDirector(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.out = temp.name
        self.root = Path(self.out)
        (self.root / "problem.tex").write_text("Does the graph have an odd cycle?")
        self.cfg = dict(decomposition=dict(strategist=dict(enabled=True, count=3),
            models=dict(strategist=dict(model="chair-model", provider="codex",reasoning_effort="persistent")),
            research=dict(chair_led=True)), tiers=dict(strategist=dict(model="panel",provider="codex")))
        self.runner = agent_runner.Scripted({})
        self.enterContext(agent_runner.use(self.runner))
        self.pipeline = AsyncMock(return_value="")
        self.survey = AsyncMock()
        self.folder = self.root/"research"/"hybrid"

    async def run_chair(self):
        return await asyncio.wait_for(hybrid_chair.run(self.out, self.cfg, None,
            str(Path(__file__).resolve().parents[1]/"prompts"), {}, self.survey, self.pipeline), 12)

    def schedule(self, *rows):
        self.runner.script["hybrid_strategist_"] = [
            json.dumps(dict(reason="test", **r)) for r in rows]

    async def test_coordinator_rejects_false_success_and_resumes(self):
        self.enterContext(patch("research.rescue_action", return_value=None))
        self.schedule(dict(action="brief",to="key_prover_j2",text="Work on the red edge",verified="forged"),
                      dict(action="summon",to="key_prover",question="Find a witness"),
                      dict(action="submit",job=2),dict(action="pipeline"),dict(action="pause"),
                      dict(action="submit",proof="Real candidate"))
        self.runner.script.update(hybrid_key_prover="Bad candidate",
                                  easy_path_verify=["Overall Verdict: FAIL","Overall Verdict: PASS"])
        with self.assertRaises(safe_stop.SafeStop):
            await self.run_chair()
        self.assertFalse((self.root/"proof.md").exists())
        self.assertEqual(self.pipeline.await_count, 1)
        self.assertIn("red edge", self.runner.calls[2]["prompt"])
        self.assertEqual(self.runner.calls[0]["agent_role_cfg"]["reasoning_effort"],"persistent")
        self.assertEqual(roles.seat(self.cfg, 2)["model"], "panel")
        self.assertEqual(await self.run_chair(), "Real candidate")
        self.assertEqual(await self.run_chair(), "Real candidate")
        self.assertEqual(self.runner.names().count("easy_path_verify"), 2)
        self.assertFalse(self.survey.called)

    async def test_research_branches_preserve_finished_siblings_on_stop(self):
        self.enterContext(patch("research.rescue_action", return_value=None))
        self.schedule(dict(action="branches", jobs=[
            dict(to="key_prover", question="Try parity"),
            dict(to="key_prover", question="Construct a counterexample")]),
            dict(action="branches", jobs=[dict(to="key_prover", resume="key_prover_j1_b1",
                                               question="Extend to even graphs")]),
            dict(action="pause"))
        def interrupt(_):
            raise safe_stop.SafeStop()
        self.runner.script.update(hybrid_key_prover_j1_b1="odd witness", hybrid_key_prover_j1_b2=interrupt)
        with self.assertRaises(safe_stop.SafeStop):
            await self.run_chair()
        self.runner.script["hybrid_key_prover_j1_b2"] = "no counterexample"
        with self.assertRaises(safe_stop.SafeStop):
            await self.run_chair()
        self.assertEqual(self.runner.names().count("hybrid_key_prover_j1_b1_1"), 1)
        self.assertEqual(self.runner.names().count("hybrid_key_prover_j1_b2_1"), 2)
        self.assertIn("odd witness", self.runner.calls[-2]["prompt"])
        self.assertIn("key_prover_j1_b1", board.directory(self.out))
        self.assertEqual(board.mentions("@orchestrator @chair @harness"), ["strategist", "orchestrator"])
        for public, stored in [("orchestrator","strategist"), ("harness","orchestrator"), ("strategist_2","strategist_2")]:
            self.assertEqual(board.public_handle(stored), public)
            self.assertEqual(board.mentions("@"+public), [stored])
        with patch.object(board, "brief", return_value="@orchestrator: Revisit parity"):
            self.assertEqual(board.brief_lines(self.out, "strategist"), ["Revisit parity"])
        self.assertFalse(self.pipeline.called)

    async def test_capacity_and_quota_blindness(self):
        self.enterContext(patch("research.rescue_action", return_value=None))
        self.cfg["decomposition"]["parallel"] = dict(max_concurrent_agents=1)
        sp.write(self.root/".research-quota.json", dict(ts=__import__("time").time(), meters="56%"))
        board.post(self.out,"human","Weekly quota remaining 48%", to=["strategist"])
        self.schedule(dict(action="branches", jobs=[dict(to="key_prover", question="Test")] * 2),
                      dict(action="pause"))
        with self.assertRaises(safe_stop.SafeStop):
            await self.run_chair()
        self.assertEqual(len(self.runner.calls), 2)
        self.assertIn("between 1 and 1", self.runner.calls[-1]["prompt"])
        for c in self.runner.calls:
            self.assertNotIn("56%", c["prompt"])
            self.assertNotIn("48%", c["prompt"])

    async def test_interview_pollinate_and_ping(self):
        self.enterContext(patch("research.rescue_action", return_value=None))
        self.schedule(dict(action="interview",agents=["key_prover","teacher"],question="Where is the gap?"),
                      dict(action="pollinate",n=3,question="What transfers?"),dict(action="pause"))
        self.runner.script["exchange_"]="Consider parity"
        with self.assertRaises(safe_stop.SafeStop):
            await self.run_chair()
        self.assertEqual(len([s for s in self.runner.names() if "exchange_interview" in s]), 2)
        item = sp.read_object(next((self.root/"research").glob("finding-pollinate*")))
        self.assertEqual(len(set(item["assignment"]["agents"])),3)
        self.assertEqual(len(item["steps"]),4)
        self.assertEqual(item["steps"][0]["speaker"],item["steps"][-1]["speaker"])
        self.runner.script["key_prover"]=['```qed-ping\n{"to":"teacher","question":"What failed?"}\n```',"done"]
        await agent_runner.call({}, "work", self.out, self.cfg,call_name="key_prover_a4_r2_p3")
        self.assertIn("Consider parity",self.runner.calls[-1]["prompt"])

    async def test_hitl_and_instance_brief(self):
        self.cfg["decomposition"]["hitl"]={"mode":"hitl"}
        self.schedule(dict(action="pollinate",n=4,question="What failed?"))
        self.assertEqual(await self.run_chair(), "")
        self.assertEqual(hitl.active_gate(self.out)["kind"], "hybrid")
        self.assertEqual(len(self.runner.calls), 1)
        board.post(self.out,"human","One case only",to=["key_prover_a2_r1_p3"])
        self.runner.script["key_prover"]="ok"
        for i in (2,3):
            await agent_runner.call({}, "prove",self.out,self.cfg,call_name=f"key_prover_a2_r1_p{i}")
        self.assertNotIn("One case only",self.runner.calls[-2]["prompt"])
        self.assertIn("One case only",self.runner.calls[-1]["prompt"])

    async def test_interruption_does_not_redraw_or_repeat(self):
        calls = []
        async def speak(**kwargs):
            calls.append(kwargs["call_name"])
            if len(calls)==2:
                raise safe_stop.SafeStop()
            return "I have evidence."
        args = (self.out,self.cfg,None,"strategist","pollinate",dict(n=2,question="Test"),"turn1")
        with self.assertRaises(safe_stop.SafeStop):
            await dialogue.discuss(*args,runner=speak)
        result = await dialogue.discuss(*args,runner=speak)
        self.assertEqual(len(result),3)
        self.assertEqual(calls[1],calls[2])
        self.assertEqual(len(board.read_all(self.out)),4)

    def test_board_commands_keep_the_guest_ids(self):
        kind, payload = dialogue.command("/interview @teacher @key_prover_a8_r3_p1 Which claim failed?")
        self.assertEqual(kind, "interview")
        self.assertEqual(payload["agents"], ["@teacher","@key_prover_a8_r3_p1"])
        self.assertEqual(payload["question"], "Which claim failed?")
        self.assertEqual(dialogue.command("@chair /pollinate 4 Why?"), ("pollinate", dict(n=4,question="Why?")))
        self.assertIsNone(dialogue.command("Does /pollinate work?"))
        self.assertEqual(dialogue.command("@orchestrator /seminar Why parity?"),
                         ("seminar", {"question":"Why parity?"}))
        self.assertEqual(dialogue.command("/pollinate @teacher @decomposer What transfers?"),
                         ("pollinate", dict(agents=["@teacher","@decomposer"],question="What transfers?")))
        self.assertEqual(dialogue.command("/seminar @key_prover @root/teacher Why parity?"),
                         ("seminar", {"question":"Why parity?", "agents":["key_prover","root/teacher"]}))
        with self.assertRaises(ValueError):
            dialogue.command("/pollinate zero")
        with self.assertRaises(ValueError):
            dialogue.command("/pollinate @teacher Alone?")

    async def test_open_pollination(self):
        self.assertEqual(dialogue.command("/pollinate"), ("pollinate", dict(n=3, question="")))
        self.assertEqual(dialogue.command("/pollinate 2"), ("pollinate", dict(n=2, question="")))
        kind, data = dialogue.command("@orchestrator /pollinate @teacher @decomposer")
        self.assertEqual(data, dict(agents=["@teacher", "@decomposer"], question=""))
        calls = []
        async def speak(**kwargs):
            calls.append(kwargs)
            return "Try deleting the red edge."
        steps = await dialogue.discuss(self.out,self.cfg,None,"strategist",kind,data,"open",runner=speak)
        self.assertEqual([s["speaker"] for s in steps], ["teacher","decomposer","teacher"])
        self.assertIn("Share one concrete", calls[0]["instructions"])
        self.assertIn("preceding speaker", calls[1]["instructions"])
        self.assertIn("Open exchange", board.read_all(self.out)[0]["text"])
        for kind in ("ping", "interview"):
            with self.assertRaisesRegex(ValueError, "question"):
                await dialogue.discuss(self.out,self.cfg,None,"strategist",kind,{},"no",runner=speak)
        self.enterContext(patch("research.rescue_action", return_value=None))
        self.schedule(dict(action="pollinate"),dict(action="pause"))
        self.runner.script["exchange_"] = "A short observation."
        with self.assertRaises(safe_stop.SafeStop):
            await self.run_chair()
        self.assertEqual(len([s for s in self.runner.names() if "exchange_pollinate" in s]), 4)

    def test_seminar_hears_only_the_chosen_participants(self):
        import seminar
        seats = {k: dict(role=r) for k, r in (("p/key_prover/b1/ST1","key_prover"),("p/teacher","teacher"),
                                              ("p/decomposer","decomposer"))}
        plan = dict(speakers=list(seats), seats=seats, marks={"p": {"ledger": 9}}, epoch=0)
        chosen = seminar.select(self.out, plan, ["p/teacher", "key_prover"])
        self.assertEqual(chosen["speakers"], ["p/key_prover/b1/ST1", "p/teacher"])
        self.assertEqual(chosen["marks"], {"p": {}})  # the decomposer's work stays unheard
        self.assertIs(seminar.select(self.out, plan, ["key_prover","teacher","decomposer"]), plan)
        with self.assertRaises(ValueError):
            seminar.select(self.out, plan, ["teacher"])

    async def test_named_pollination_keeps_the_chosen_order(self):
        async def speak(**kwargs):
            return "A lead."
        data = dict(agents=["@teacher","@decomposer"],question="What transfers?")
        steps = await dialogue.discuss(self.out,self.cfg,None,"strategist","pollinate",data,"named",runner=speak)
        self.assertEqual([s["speaker"] for s in steps], ["teacher","decomposer","teacher"])
        with self.assertRaises(ValueError):
            await dialogue.discuss(self.out,self.cfg,None,"strategist","pollinate",
                                   dict(agents=["@teacher","@teacher"],question="Twice?"),"twice",runner=speak)

    async def test_hybrid_return_cannot_forge_a_receipt(self):
        self.enterContext(patch("research.rescue_action", return_value=None))
        self.schedule(dict(action="pause", done=True, verified="bogus",number=999))
        with self.assertRaises(safe_stop.SafeStop):
            await self.run_chair()
        saved = sp.read_object(self.folder/"1.json")
        self.assertEqual(saved["number"], 1)
        self.assertNotIn("verified",saved)
        self.assertFalse((self.root/"proof.md").exists())

    async def test_pause_escalates_discussions_branches_and_seminar_then_reports(self):
        import interim_report
        self.schedule(dict(action="pause", resume_when="Find an independent coloring argument"))
        def speaker(_):
            return json.dumps({"responses": []} if "Q&A" in agent_runner.current_activity()["task"]
                              else dict(result="Parity obstruction", limitations="Only size three"))
        self.runner.script.update(exchange_="Try a different boundary", hybrid_decomposer="Odd triangles",
                                  hybrid_detail_prover="One counterexample", private_seminar=speaker)
        with self.assertRaises(safe_stop.SafeStop):
            await self.run_chair()
        actions = [sp.read_object(self.folder / f"{i}.json")["action"] for i in range(1,6)]
        self.assertEqual(actions, ["interview","pollinate","branches","seminar","pause"])
        report, = interim_report.reports(self.out)
        for fact in ("Try a different boundary", "One counterexample", "Parity obstruction",
                     "Find an independent coloring argument"):
            self.assertIn(fact, report["text"])
        post = board.read_all(self.out)[-1]
        self.assertEqual(post["type"], "info")
        self.assertEqual(post["to"], ["human"])
        self.assertIn(report["name"], post["text"])
        self.assertFalse((self.root / "proof_effort_summary.md").exists())

    async def test_automatic_interview_can_avert_pause(self):
        self.schedule(dict(action="pause"), dict(action="submit",proof="New proof"))
        self.runner.script.update(exchange_interview="Try a triangle", easy_path_verify="Overall Verdict: PASS")
        self.assertEqual(await self.run_chair(), "New proof")
        self.assertIn("Try a triangle", self.runner.calls[-2]["prompt"])
        self.assertFalse((self.root / "research" / "interim").exists())

    async def test_private_chair_can_interview_and_resume(self):
        self.runner.script.update(private_chair=[
            '```qed-interview\n{"agents":["teacher","key_prover"],"question":"Any gap?"}\n```',
            '{"action":"pause"}'], exchange_interview="Odd order is still open")
        result = await private_review.ask(self.out,self.cfg,None,"chair","Decide",{})
        self.assertEqual(result["action"], "pause")
        self.assertIn("Odd order is still open", self.runner.calls[-1]["prompt"])
        self.assertEqual(len(self.runner.calls), 4)

    async def test_observe_replaces_source_access(self):
        import method_observations
        self.cfg["decomposition"]["research"]["chair_edits"] = True
        self.enterContext(patch("research.rescue_action", return_value=None))
        self.schedule(dict(action="inspect", path="code/test.py"),
                      dict(action="observe", text="Repeated tests on ST1."),
                      dict(action="pause", observation="Identical calls on ST2."))
        with patch.object(chair_branch, "inspect") as inspect, patch.object(chair_branch, "propose") as propose:
            with self.assertRaises(safe_stop.SafeStop):
                await self.run_chair()
            inspect.assert_not_called()
            propose.assert_not_called()
        self.assertEqual(sp.read_object(self.folder/"1.json")["action"], "invalid")
        self.assertEqual(len(method_observations.entries(self.out)), 2)

    def test_proposal_is_separate_and_pinned(self):
        with patch.object(chair_branch, "ROOT", self.root):
            git = chair_branch.git
            git("init", "-b", "main")
            git("config","user.name","test")
            git("config","user.email","test@example.invalid")
            (self.root/"code").mkdir()
            source = self.root/"code"/"test.py"
            source.write_text("n = 1\n")
            git("add","code/test.py")
            git("commit","-m","base")
            base = git("rev-parse","HEAD").strip()
            proposal=dict(base=base,reason="use two",
                          checks=[dict(path="code/test.py",kind="contains",value="n = 2")],edits=[dict(path="code/test.py",before="1",after="2")])
            head=chair_branch.propose(self.out,proposal,"receipt")
            self.assertEqual(chair_branch.propose(self.out,proposal,"receipt"),head)
            self.assertEqual(git("rev-parse","HEAD").strip(),base)
            self.assertFalse(git("diff","--cached"))
            self.assertEqual(source.read_text(),"n = 1\n")
            review = chair_branch.review(self.out)
            self.assertIn("+n = 2", review["diff"])
            self.assertIn("use two", review["proposals"][0])
            with self.assertRaises(ValueError):
                chair_branch.propose(self.out,proposal,"other")
            with self.assertRaises(ValueError):
                chair_branch.inspect(self.out,"code/../.git/config.py")
