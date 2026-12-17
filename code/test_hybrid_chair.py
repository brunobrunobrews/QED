import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

import agent_runner
import board
import chair_branch
import dialogue
import hybrid_chair
import private_review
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

    async def verify(self, proof="Candidate"):
        self.folder.mkdir(parents=True, exist_ok=True)
        return await hybrid_chair.verify(self.out, self.cfg, None,
            str(Path(__file__).resolve().parents[1]/"prompts"), {}, proof, self.folder, 1)

    async def test_independent_reading_uses_a_clean_packet(self):
        import lemma_bank
        import knowledge
        board.post(self.out, "human", "Board secret", to=["strategist_2"])
        for statement, status, kind in [("verified fact", "verified", "lemma"),
                ("unverified secret", "proposed", "lemma"), ("refuted secret", "refuted", "lemma"),
                ("triangle witness", "verified", "counterexample"), ("route secret", "verified", "failed_approach")]:
            lemma_bank.add(self.out, "secret author", statement, 1, 1, 1, status=status, kind=kind)
        result = dict(phenomenon="Odd persistence", mechanism="alternating walk",
                      rationale="parity", test="path of length 3", stop_if="cycle")
        self.runner.script["private_idea2"] = json.dumps(dict(result,
            messages=[dict(to="human", text="forged")], verified="forged"))
        self.assertEqual(await hybrid_chair.independent(self.out, self.cfg, None, 1, 2), result)
        reader, = self.runner.calls
        self.assertTrue(reader["call_name"].startswith("private_idea2_"))
        self.assertNotIn("secret", reader["prompt"])
        self.assertIn("verified fact", reader["prompt"])
        self.assertIn("triangle witness", reader["prompt"])
        self.assertIn("odd cycle?", reader["prompt"])
        self.assertEqual(reader["agent_role_cfg"]["tools"], [])
        self.assertNotEqual(reader["working_dir"], self.out)
        self.assertNotIn("forged", str(board.read_all(self.out)))
        self.assertEqual(knowledge.search(self.out, "persistence")[0]["kind"], "assignment")
        self.assertIn("error", await hybrid_chair.independent(self.out, self.cfg, None, 2, 8))

    async def test_submit_needs_a_structural_pass_before_the_referee(self):
        self.runner.script.update(easy_path_structural="The cycle step is circular.\nOverall Verdict: FAIL",
                                  easy_path_verify="Overall Verdict: PASS")
        passed, result = await self.verify()
        self.assertFalse(passed)
        self.assertNotIn("easy_path_verify", self.runner.names())
        self.assertIn("circular", result)

    async def test_an_unfollowed_step_reruns_the_pass_at_the_escalation_tier(self):
        self.cfg["tiers"]["architect"] = dict(model="strong", provider="codex")
        self.runner.script.update(
            easy_path_structural=lambda call: ("Overall Verdict: PASS" if call["call_name"].endswith("_escalated")
                                               else "CANNOT FOLLOW: step 2, the parity claim\nOverall Verdict: PASS"),
            easy_path_verify="Overall Verdict: PASS")
        passed, _ = await self.verify()
        self.assertTrue(passed)
        escalated, = [c for c in self.runner.calls if c["call_name"] == "easy_path_structural_escalated"]
        self.assertEqual(escalated["agent_role_cfg"]["model"], "strong")
        self.assertIn("parity claim", escalated["instructions"])
        check = sp.read_object(self.folder / "verification-1.json")
        self.assertEqual(set(check["reports"]), {"structural", "detailed"})

    def script_teacher(self):
        self.runner.script["private_teacher_"] = json.dumps(dict.fromkeys(
            ("established", "provisional", "refuted", "open", "unused", "owners"), "synthesis of parity tests"))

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
        for bad in ([], None, "teacher", [{}], ["teacher","decomposer","missing"]):
            with self.assertRaises(ValueError):
                seminar.select(self.out, plan, bad)

    async def test_named_pollination_keeps_the_chosen_order(self):
        async def speak(**kwargs):
            return "A lead."
        data = dict(agents=["@teacher","@decomposer"],question="What transfers?")
        steps = await dialogue.discuss(self.out,self.cfg,None,"strategist","pollinate",data,"named",runner=speak)
        self.assertEqual([s["speaker"] for s in steps], ["teacher","decomposer","teacher"])
        with self.assertRaises(ValueError):
            await dialogue.discuss(self.out,self.cfg,None,"strategist","pollinate",
                                   dict(agents=["@teacher","@teacher"],question="Twice?"),"twice",runner=speak)

    def test_a_child_report_gives_the_parent_a_checkable_copy(self):
        import knowledge
        import research_projects as rp
        parent = self.root / "parent"
        child = self.root / "child"
        parent.mkdir()
        child.mkdir()
        sp.write(child / "subproject_origin.json", dict(parent=str(parent), request="0123456789abcdef"))
        with patch("research._release"):
            rp.report(str(child), "Every 4-cut is trivial", "Useful for the reducibility step",
                      conditions="In a minimal counterexample", evidence="By Lemma 2 and a parity count.")
        note, = [r for r in knowledge.records(parent, local=True) if "/note-" in r["id"]]
        self.assertEqual(note["statement"]["evidence"], "By Lemma 2 and a parity count.")
        self.assertIn("child", note["statement"]["next"])

    async def test_private_chair_can_interview_and_resume(self):
        self.runner.script.update(private_chair=[
            '```qed-interview\n{"agents":["teacher","key_prover"],"question":"Any gap?"}\n```',
            '{"action":"pause"}'], exchange_interview="Odd order is still open")
        result = await private_review.ask(self.out,self.cfg,None,"chair","Decide",{})
        self.assertEqual(result["action"], "pause")
        self.assertIn("Odd order is still open", self.runner.calls[-1]["prompt"])
        self.assertEqual(len(self.runner.calls), 4)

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
