"""Offline integration checks for Chair guidance, family records and live assignments."""
import asyncio
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

import server
import agent_runner
import board
import knowledge
import lemma_bank
import model_runner
import private_review
import projects
import roles
import seminar
import subprojects


class KnowledgeActivity(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name, "project").resolve()
        self.root.mkdir()
        self.out = str(self.root)
        (self.root / "problem.tex").write_text("Test the pentagon.")
        (self.root / "human_help").mkdir()
        (self.root / "human_help/strategist_brief.md").write_text("a" * 1250 + "\nAvoid duplicated searches.")
        self.cfg = {"decomposition": {"strategist": {"enabled": True}, "research": {"quota_only": True}}}

    def test_activity_has_specialists_before_first_call(self):
        projects.apply_quick(self.cfg, architect="gpt-architect", worker="gpt-worker",
                             librarian="gpt-librarian", strategist="gpt-strategist",
                             adversarial_reviewer="gpt-pinned", adversarial=False)
        view = server._build_activity(self.out, self.cfg, {"active": []})
        rows = {r["role"]: r for r in view["agents"]}
        for key in roles.SPECIALISTS:
            row = rows[roles.activity_handle(key)]
            self.assertEqual(row["calls"], 0)
            self.assertFalse(row["active"])
            self.assertIn(roles.agent(self.cfg, key)["model"], row["model"])
        self.assertTrue(rows["researcher"]["disabled"])
        self.assertTrue(rows["adversarial"]["disabled"])
        projects.apply_quick(self.cfg, adversarial=True, hybrid=True)
        active = server._build_activity(self.out, self.cfg, {"active": [{"call": "private_critic_test"}]})
        critics = [r for r in active["agents"] if r["role"] == "adversarial"]
        self.assertEqual(len(critics), 1)
        self.assertTrue(critics[0]["active"])
        self.assertFalse(critics[0]["disabled"])
        self.assertIn("gpt-pinned", critics[0]["model"])
        self.assertFalse(next(r for r in active["agents"] if r["role"] == "researcher")["disabled"])

    async def test_specialist_models_and_efforts_reach_private_calls(self):
        runner = agent_runner.Scripted({"private_": "{}"})
        self.enterContext(agent_runner.use(runner))
        projects.apply_quick(self.cfg, architect="gpt-architect", worker="gpt-worker",
                             librarian="gpt-librarian", strategist="gpt-strategist")
        agents = {row["id"]: row for row in server._quick_controls(self.cfg)["agents"]}
        for actor, key in roles.PRIVATE.items():
            if key not in roles.SPECIALISTS:
                continue
            with self.subTest(key=key):
                tier = agents[key]["source"].lower()
                self.assertEqual(agents[key]["model_id"], "gpt-" + tier)
                projects.apply_quick(self.cfg, **{key: "gpt-special", key + "_effort": "high"})
                await private_review.ask(self.out, self.cfg, None, actor, "Review.", {})
                actual = runner.calls[-1]["agent_role_cfg"]
                self.assertEqual((actual["model"], actual["reasoning_effort"]), ("gpt-special", "high"))
                handle = private_review.assignment(actor, {})["handle"]
                self.assertEqual(seminar.model(self.cfg, handle)["model"], "gpt-special")
                projects.apply_quick(self.cfg, **{key: "inherit"})
                self.assertEqual(roles.agent(self.cfg, key)["model"], "gpt-" + tier)

    async def test_adversarial_and_old_budget_setting_round_trip(self):
        self.enterContext(patch.object(projects, "DEFAULTS_PATH", str(self.root / "defaults.yaml")))
        self.cfg["decomposition"]["research"] = {"quota_only": False}
        projects.save_defaults(self.cfg)
        for enabled in (False, True):
            req = AsyncMock()
            req.json.return_value = {"quick": {"quota_only": False, "adversarial": enabled,
                                              "adversarial_reviewer": "gpt-custom"}}
            response = await server.api_put_defaults(req)
            self.assertEqual(response.status_code, 200)
            for q in (json.loads(response.body)["quick"], server._quick_controls(projects.defaults())):
                self.assertTrue(q["quota_only"])
                self.assertIs(q["adversarial"], enabled)
                self.assertEqual(next(r for r in q["agents"] if r["id"] == "adversarial_reviewer")["model_id"],
                                 "gpt-custom")

    async def test_chair_dispatch_is_scoped_cached_and_inert(self):
        response = {"action": "stay", "messages": [
            {"to": "@teacher", "text": "Check overlap with @regulator."},
            {"to": "@strategist_5", "text": "Compare the two cycles."},
            {"to": "@garbage", "text": "Bad address."}]}
        runner = agent_runner.Scripted({"private_chair": json.dumps(response), "private_teacher": "{}"})
        self.enterContext(agent_runner.use(runner))
        board.post(self.out, "human", "Unrelated traffic", to=["all"])
        for _ in range(2):
            result = await private_review.ask(self.out, self.cfg, None, "chair", "Decide.", {})
            self.assertEqual(result, {"action": "stay"})
        self.assertEqual(len(runner.calls), 1)
        self.assertIn("Avoid duplicated searches.", runner.calls[0]["prompt"])
        self.assertEqual(len(board.read_all(self.out)), 3)
        self.assertEqual(board.read_all(self.out)[1]["to"], ["teacher"])
        await private_review.ask(self.out, self.cfg, None, "teacher", "Answer.", {"question": "Parity?"})
        self.assertIn("Check overlap", runner.calls[-1]["prompt"])
        self.assertNotIn("Unrelated traffic", runner.calls[-1]["prompt"])
        self.assertNotIn("Compare the two cycles", runner.calls[-1]["prompt"])

    async def test_board_reply_dispatch(self):
        answer = AsyncMock(return_value="I will relay it.\n```board-post\nto: @loose_prover\nCheck parity.\n```")
        with patch.object(server, "_board_agent", answer), patch.object(server.projects, "config", return_value=self.cfg):
            await server._run_board_chat(self.out, "strategist", 12, "Relay this.")
        self.assertIn("Avoid duplicated searches", answer.await_args.args[3])
        self.assertEqual(board.messages_for(self.out, "loose_prover")[0]["text"], "Check parity.")
        self.assertNotIn("board-post", board.messages_for(self.out, "human")[-1]["text"])

    async def test_pipeline_inbox(self):
        cases = {"Literature Survey": "literature_survey", "Proof Effort Summary": "proof_summary",
                 "loose_prover_main_r1": "loose_prover", "verify_writeup_2": "loose_verifier",
                 "proof_writeup_2": "proof_writeup", "easy_path_verify": "detailed_verifier"}
        runner = agent_runner.Scripted({".*": "OK"})
        self.enterContext(agent_runner.use(runner))
        for name, handle in cases.items():
            board.post(self.out, "strategist", "Check parity.", to=[handle])
            await agent_runner.call({}, "Test", self.out, self.cfg, call_name=name)
            self.assertIn("Check parity.", runner.calls[-1]["instructions"])

    async def test_warm_loose_prompt_carries_dispatch(self):
        runner = agent_runner.Scripted({".*": "OK"})
        self.enterContext(agent_runner.use(runner))
        board.post(self.out, "strategist", "Revisit the disjoint cycles.", to=["loose_prover"])
        await agent_runner.call({}, "Proof", self.out, self.cfg, call_name="loose_prover_main_r2",
                                instructions="Prior session", loose_session={"session_started": True})
        self.assertIn("Revisit the disjoint cycles.", runner.calls[0]["prompt"])

    async def test_parallel_seminar_loose_and_board(self):
        ready = asyncio.Event()
        finish = asyncio.Event()

        async def fake(**kw):
            key = model_runner._call_started("codex", {"model": "test"}, kw["call_name"])
            try:
                if len(model_runner._ACTIVE) == 2:
                    ready.set()
                await finish.wait()
            finally:
                model_runner._ACTIVE.pop(key)
            return "{}"

        self.enterContext(patch.object(model_runner, "write_heartbeat"))
        self.enterContext(patch.object(model_runner, "_ACTIVE", {}))
        self.enterContext(agent_runner.use(fake))
        tasks = [asyncio.create_task(private_review.ask(self.out, self.cfg, None, actor, "Hidden prompt",
                 {"assignment": {"kind": kind, "question": q}, "source": "Private packet",
                  "turn": dict(phase="Q&A", speaker="project/decomposer", handle="decomposer",
                               number=3, total=7, project="project")}))
                 for actor, kind, q in [("seminar", "seminar", "Which edge?"),
                                        ("researcher", "competing", "Which path?")]]
        try:
            await asyncio.wait_for(ready.wait(), 3)
            with patch.dict(server._PENDING_BOARD_CHATS, {self.out: [{"role": "strategist", "id": 2, "started": 5}]}):
                view = server._build_activity(self.out, self.cfg, {"active": list(model_runner._ACTIVE.values())})
            work = {row["mode"]: row for row in view["work"]}
            self.assertEqual(set(work), {"BOARD", "LOOSE", "SEMINAR"})
            self.assertIn("Q&A 3/7", work["SEMINAR"]["task"])
            self.assertEqual(work["LOOSE"]["subject"], "Which path?")
            self.assertNotIn("Hidden prompt", str(work))
            self.assertNotIn("Private packet", str(work))
        finally:
            finish.set()
            await asyncio.gather(*tasks)
        self.assertEqual(agent_runner.current_activity(), {})

    async def test_bank_and_teacher_have_same_family_and_status(self):
        rid = "a" * 16
        child = self.root.parent / ("subproject-" + rid)
        child.mkdir()
        (child / "problem.tex").write_text("Cycle")
        subprojects.write(child / "subproject_origin.json", dict(parent=self.out, request=rid))
        row = dict(id=rid, actor="strategist", created=1, attempt=1, revision=1, direct=True,
                   state="started", theorem="Cycle", digest="", strategy="ST1", step="STEP8",
                   context="context", branch="b1")
        with subprojects.lock(self.root):
            subprojects.save(self.root, row)
        for folder in (self.root, child):
            lemma_bank.add(str(folder), "decomposer", "Cycle lemma", 1, 1, 1)
        knowledge.save_note(child, "teacher", dict(claim="Cycle", conditions="Simple", evidence="test", next="gap"))
        request = server.Request({"type": "http", "query_string": b"id=project"})
        self.enterContext(patch.object(server, "_resolve_project", return_value=self.out))
        async def get():
            return json.loads((await server.api_project_knowledge(request)).body)["entries"]
        items = await get()
        self.assertEqual({r["id"] for r in items}, {r["id"] for r in knowledge.search(self.out, "cycle")})
        self.assertEqual(len(items), 3)
        self.assertEqual({r["status"] for r in items}, {"proposed", "provisional"})
        subprojects.save(self.root, dict(row, state="released"))
        self.assertEqual(len(await get()), 1)
