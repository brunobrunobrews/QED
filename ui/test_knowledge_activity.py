"""Offline integration checks for Orchestrator guidance, family records and live assignments."""
import asyncio
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

import server
from shared import agent_runner
from shared import board
from shared import knowledge
from shared import lemma_bank
from shared import model_runner
from shared import private_review
import projects
from shared import roles
from shared import seminar
from shared import subprojects


class KnowledgeActivity(unittest.IsolatedAsyncioTestCase):
    def test_flow_usage(self):
        call = dict(name="Prove", timestamp="2026-01-01 12:00:00", input_tokens=230,
                    output_tokens=5, cost_usd=0, cache_read_tokens=150)
        (self.root / "token_usage.json").write_text(json.dumps(dict(calls=[
            call, {**call, "cost_usd": 0.08}, None])))
        rows = server.agents_panel.flow_usage(self.out)
        self.assertEqual(len({r["id"] for r in rows}), 2)
        self.assertEqual(rows[0]["input"], 230)
        self.assertEqual(rows[0]["cacheRead"], 150)
        self.assertEqual([r["usd"] for r in rows], [None, 0.08])

    async def test_ledger_preview_stays_in_project(self):
        from types import SimpleNamespace
        request = SimpleNamespace(query_params={"id":"test", "addr":"qed:example"})
        with patch.object(server, "_resolve_project", return_value=self.out), \
             patch.object(server.ledger, "resolve", side_effect=[self.root/"problem.tex",Path(__file__)]):
            inside = json.loads((await server.api_ledger_lookup(request)).body)
            outside = json.loads((await server.api_ledger_lookup(request)).body)
        self.assertEqual(inside["rel"], "problem.tex")
        self.assertIsNone(outside["path"])
        self.assertIsNone(outside["rel"])


    async def test_slow_snapshot_shares_work_without_blocking_other_requests(self):
        import threading
        from types import SimpleNamespace
        started, release = threading.Event(), threading.Event()
        def slow(path, view):
            started.set()
            if not release.wait(5):
                raise TimeoutError("Snapshot blocked the server loop")
            return {"ok": True}
        request = SimpleNamespace(query_params={"id":"test"})
        with patch.object(server, "_resolve_project", return_value=self.out), \
                patch.object(server, "build_project_snapshot", side_effect=slow) as build:
            first = asyncio.create_task(server.api_project_snapshot(request))
            try:
                self.assertTrue(await asyncio.to_thread(started.wait, 3))
                second = asyncio.create_task(server.api_project_snapshot(request))
                await asyncio.sleep(0)
                first.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await first
            finally:
                release.set()
            self.assertEqual((await second).status_code, 200)
            build.assert_called_once_with(self.out, None)
            self.assertFalse(server._snapshot_tasks)

    def test_long_histories_only_reach_the_views_that_show_them(self):
        keys = {"flowActions", "flowHistory"}
        for view, want in ((None, keys), ("activity", keys), ("board", {"flowHistory"}), ("overview", set())):
            got = server._build_activity(self.out, self.cfg, {"active": []}, view)
            self.assertEqual(keys & set(got), want, view)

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

    async def test_decision_guidance_through_desktop_heartbeat(self):
        from shared import decision_inbox as inbox
        import time
        from types import SimpleNamespace
        beat = dict(ts=time.time(), switch_run="run-a", decision_guidance=True,
                    active=[dict(call="hybrid_strategist_1",activity=dict(mode="hybrid"))])
        subprojects.write(self.root/"heartbeat.json",beat)
        inbox.start(self.out,1,"run-a")
        self.enterContext(patch.object(server,"_resolve_project",return_value=self.out))
        self.enterContext(patch.object(projects,"running",return_value=True))
        self.enterContext(patch.object(server.quota_brakes,"reason",return_value=""))
        self.enterContext(patch.object(server.HUB,"broadcast",AsyncMock()))
        read = SimpleNamespace(query_params={"id":"test","number":"-1"})
        view = json.loads((await server.api_orchestrator(read)).body)
        self.assertEqual(view["current"]["number"],1)
        request = dict(id="test",number=1,run="run-a",kind="delegate")
        async def post():
            return await server.api_orchestrator_request(SimpleNamespace(json=AsyncMock(return_value=request)))
        self.assertEqual((await post()).status_code,200)
        self.assertEqual(inbox.view(self.out,1)["messages"][0]["kind"],"delegate")
        request["run"]="old"
        self.assertEqual((await post()).status_code,409)
        request["run"]="run-a"
        inbox.finish(self.out,1)
        self.assertEqual((await post()).status_code,409)
        self.assertIsNone(json.loads((await server.api_orchestrator(read)).body)["current"])

    def test_orchestrator_activity_preserves_handoff_across_stop(self):
        folder = self.root / "research" / "hybrid"
        folder.mkdir(parents=True)
        (self.root / "tmp").mkdir()
        (self.root / "tmp" / "note.md").write_text("Evidence")
        self.assertIsNone(server._orchestrator_action(self.out)["action"])
        subprojects.write(folder / "2.json", dict(action="summon", done=True, result="PASS"))
        subprojects.write(folder / "goal.json", {"action": "irrelevant"})
        memo = "See tmp/note.md and tmp/note.md. Ignore ../tmp/other.md or tmp/missing.md."
        subprojects.write(folder / "10.json", dict(action="pause", memo=memo, reason="Check the result."))
        self.assertTrue(server._build_activity(self.out, self.cfg, {"active": []})["orchestrator"])
        journal = server._orchestrator_action(self.out)
        self.assertEqual(journal["numbers"], [10, 2])
        self.assertEqual(journal["action"]["memo"], memo)
        self.assertFalse(journal["action"]["done"])
        self.assertEqual(journal["files"], ["tmp/note.md"])
        self.assertEqual([(s["number"], s["action"], s["done"]) for s in journal["steps"]],
                         [(10, "pause", False), (2, "summon", True)])
        self.assertEqual(journal["steps"][0]["reason"], "Check the result.")
        self.assertEqual(server._orchestrator_action(self.out, 2)["action"]["result"], "PASS")

    def test_resumed_action_counts_receipts_then_refreshes_on_completion(self):
        folder = self.root / "research" / "hybrid"
        (folder / "branches").mkdir(parents=True)
        path = folder / "5.json"
        row = dict(action="branches", jobs=[{"to":"key_prover"}, {"to":"researcher"}])
        subprojects.write(path, row)
        def version():
            return server._build_activity(self.out, self.cfg, {"active": []})["orchestrator"]
        initial = version()
        for number in (4, 5):
            subprojects.write(folder / "branches" / f"{number}-key_prover.json", dict(done=True))
        pending = version()
        self.assertNotEqual(initial, pending)
        step = server._orchestrator_action(self.out)["steps"][0]
        self.assertEqual((step["done"], step["received"], step["expected"]), (False, 1, 2))
        path.write_text(json.dumps(dict(row, done=True, result=[{}, {}])))
        self.assertNotEqual(pending, version())
        step = server._orchestrator_action(self.out)["steps"][0]
        self.assertEqual((step["done"], step["received"], step["expected"]), (True, 2, 2))

    def test_messenger_is_available_with_shared_or_separate_slots(self):
        for mode in ("hybrid", "tight", "loose"):
            for separate in (False, True):
                cfg=projects.apply_quick(self.cfg, harness_mode=mode, messenger="gpt-pinned",
                                         communication_capacity=separate)
                calls=[{"call":"private_messenger_I3","activity":{"handle":"network"}}]
                for active in ([], calls, [{"call":"private_messenger_I4"}]):
                    rows=server.agents_panel.agent_rows(self.out, {"active":active}, cfg)
                    messenger,=[r for r in rows if r["role"] in ("network","messenger")]
                    self.assertEqual(messenger["role"],"network")
                    self.assertEqual(messenger["name"],"Messenger")
                    self.assertFalse(messenger["disabled"])
                    self.assertEqual(bool(messenger["active"]),bool(active))
                    self.assertIn("gpt-pinned",messenger["model"])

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
            if key not in roles.SPECIALISTS or actor in ("synthesizer", "immune"):  # These two work in Hybrid seats.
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

    def test_old_runner_pause_is_visible_and_archived_once(self):
        from shared import interim_report
        board.post(self.out, "strategist", "Family Chair paused research. Gap in parity.",
                   to=["human"], type="event", parse_mentions=False)
        for _ in range(2):
            interim_report.capture_old_runner(self.out, 0)
        report, = interim_report.reports(self.out)
        self.assertIn("Gap in parity", report["text"])
        activity = server._build_activity(self.out, self.cfg, {"active": [], "recent": []})
        self.assertEqual(activity["messages"][0]["type"], "info")

    async def test_board_seminar_runs_one_family_session(self):
        from shared import ledger
        for role in ("decomposer", "key_prover"):
            ledger.record(self.out, role + "_a1_r1_p1", role + "@b1", "test", [])
        def respond(_):
            if "Q&A" in agent_runner.current_activity()["task"]:
                return '{"responses":[]}'
            return '{"result":"Odd cycle", "limitations":"Just the triangle"}'
        runner = agent_runner.Scripted({"private_seminar": respond})
        with patch.object(server.board_queue, "active", return_value=True), \
             patch.object(server.projects, "config", return_value=self.cfg), \
             patch.object(model_runner, "run_model_for_agent", runner):
            for _ in range(2):
                self.assertTrue(await server._run_board_chat(self.out, "strategist", 9, "/seminar Parity?"))
        self.assertEqual(len(runner.calls), 7)
        replies = [m for m in board.read_all(self.out) if m["text"].startswith("Seminar ·")]
        self.assertEqual(len(replies), 1)
        self.assertIn("Odd cycle", replies[0]["text"])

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
