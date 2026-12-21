"""Regression tests for Hybrid quota-leak fixes, spec conformance, and safety guards."""
import json
import random
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from shared import agent_runner
from shared import board
from hybrid import wakes as dispatch
from hybrid import loop as engine
from hybrid import wakes as evidence
from store import jobs as db
from hybrid import initiative
from shared import lemma_bank as bank
from hybrid import method_watch
from shared import model_runner as mr
from hybrid import events as network_events
from shared import private_review
from shared import provider_sessions as sessions
from hybrid import wakes as watcher_effort


class QuotaLeakAndConformanceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.out = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.out / "problem.tex").write_text("Test theorem", encoding="utf8")
        self.cfg = {
            "decomposition": {
                "research": {"chair_led": True},
                "strategist": {"count": 3},
                "models": {
                    "lemma_verifier": {"provider": "codex", "model": "gpt-lemma", "reasoning_effort": "high"},
                    "detailed_verifier": {"provider": "codex", "model": "gpt-detail", "reasoning_effort": "xhigh"},
                },
            }
        }
        dispatch.initialize(self.out, self.cfg)
        db.write(self.out, "sitting", dict(db.read(self.out, "sitting"), serial=2, mode="hybrid", number=4))

    def test_late_mailbox_answer_does_not_wake_strategist(self):
        board.post(
            self.out,
            "orchestrator",
            "Answer to your request verify1:\nVERIFIED",
            to=["strategist"],
            parse_mentions=False,
            context=dict(mailbox="verify1", late=True, chair_dispatch="late/1"),
        )
        dispatch.route(self.out, self.cfg)
        self.assertFalse(db.rows(self.out, "wake"))

    def test_method_watch_episodes_requires_three_and_ignores_sample_interleaving(self):
        def add(name, actor, target, sample=False):
            data = dict(question=name)
            if sample:
                data["sample"] = [dict(key=name)]
            j = db.enqueue(self.out, name, "investigation", actor, data, target=target)
            db.save(self.out, dict(j, state="done", started=1))
            return j

        # Two starts across different recipients must NOT trigger yet.
        add("s1", "strategist", "researcher_j1")
        add("s2", "strategist", "researcher_j2")
        self.assertEqual(list(method_watch.episodes(db.rows(self.out))), [])

        # Third consecutive start triggers once.
        add("s3", "strategist", "researcher_j3")
        ep = list(method_watch.episodes(db.rows(self.out)))
        self.assertEqual(len(ep), 1)
        self.assertEqual(ep[0][0], "Single initiator across investigations")

        # Interleaving voluntary samples followed by more strategist starts must NOT reset and re-fire.
        add("v1", "harness", "researcher_j4", sample=True)
        add("s4", "strategist", "researcher_j5")
        add("s5", "strategist", "researcher_j6")
        add("s6", "strategist", "researcher_j7")
        ep_after = list(method_watch.episodes(db.rows(self.out)))
        self.assertEqual(len(ep_after), 1)

    def test_demand_driven_teacher_curation_and_no_push_cascades(self):
        # Cartographer / Extractor insights NEVER cascade to Teacher or Orchestrator anymore.
        row1 = db.enqueue(self.out, "watch/c1", "turn", "orchestrator",
                          dict(watch="cartographer", sources=["p/L1"], evidence=[dict(id="L1", status="verified")]),
                          target="cartographer")
        evidence.publish(self.out, dict(row1, watch="cartographer"), json.dumps(dict(edges=[], signal="Shared L1")))
        evidence.scan(self.out, self.cfg)
        self.assertFalse(db.rows(self.out, "wake"))
        self.assertFalse([s for s in db.rows(self.out, "signals") if s["target"] in ("teacher", "connector", "cartographer")])

        # 1 verified claim alone does not immediately wake Teacher; 3 verified claims triggers demand-driven curation ONCE.
        long_proof = "Step " * 2000
        for idx in range(1, 4):
            item = bank.add(self.out, "researcher_j1", f"Property P{idx} holds", 1, 1, idx)
            bank.independent_result(self.out, item, "VERIFIED", f"Sound {idx}", long_proof, {})
        evidence.scan(self.out, self.cfg)
        sigs = [s for s in db.rows(self.out, "signals") if s["target"] == "teacher"]
        self.assertEqual(len(sigs), 1)
        ev = sigs[0]["material"]["claims"][0]["independent"]["evidence"]
        self.assertLess(len(ev), 700)
        self.assertIn("knowledge history", ev)
        # Routine STATE.md write updates STATE.md without waking Orchestrator.
        evidence.batch(self.out, flush=True)
        tjob = next(j for j in db.rows(self.out) if j["target"] == "teacher")
        evidence.publish(self.out, dict(tjob, watch="teacher"), "Verified L1-L3. Next frontier: odd degree.")
        evidence.scan(self.out, self.cfg)
        self.assertFalse(db.rows(self.out, "wake"))
        from store import questions as question_queue
        self.assertIn("Verified L1-L3", question_queue.read_state(self.out))

        # Explicit DECISION_NEEDED from Teacher DOES wake Orchestrator.
        tjob2 = db.enqueue(self.out, "watch/t2", "turn", "orchestrator", dict(watch="teacher", sources=[]), target="teacher")
        evidence.publish(self.out, dict(tjob2, watch="teacher"), "DECISION_NEEDED Main route falsified; reallocate.")
        evidence.scan(self.out, self.cfg)
        self.assertEqual(len(db.rows(self.out, "wake")), 1)

    async def test_kernel_profiles_orchestrator_tool_free_and_question_scoped_threads(self):
        import kernel
        from hybrid import actions
        from hybrid import commands as cmd
        # Coordinator profile enforces tool-free on Hybrid Orchestrator, Teacher, Methodologist.
        for handle in ("strategist", "teacher", "methodologist"):
            p = kernel.profile_for(f"turn_{handle}_1", dict(handle=handle, mode="hybrid"))
            self.assertEqual(p.name, "coordinator")
            self.assertTrue(p.tool_free)
            self.assertTrue(p.no_search)
        # Referee profile enforces isolated + dedicated referee lane.
        ref = kernel.profile_for("private_lemma_abc", dict(handle="lemma_verifier", mode="verify"))
        self.assertEqual(ref.name, "referee")
        self.assertTrue(ref.isolated)
        self.assertEqual(ref.lane, "referee")
        # Orchestrator is blocked from calling individual lemma verify.
        orch = dict(id="s1", role="strategist", target="strategist", seat="strategist#1", line="main", data={})
        with self.assertRaisesRegex(ValueError, "Researchers verify"):
            await actions.execute(self.out, self.cfg, orch, *cmd.parse("verify\nstatement: X\nproof: Y"), "v1")
        # Worker threads are scoped per question line.
        with agent_runner.activity(handle="researcher", address="researcher_j1", question_scope="lineA"):
            id_a = sessions.identity("turn_researcher_j1_1", str(self.out))
        with agent_runner.activity(handle="researcher", address="researcher_j1", question_scope="lineB"):
            id_b = sessions.identity("turn_researcher_j1_2", str(self.out))
        self.assertNotEqual(id_a, id_b)

    def test_initiative_offer_rank_4_and_reuses_idle_researcher(self):
        turn = db.enqueue(self.out, "o", "turn", "orchestrator", {}, target="strategist")
        db.save(self.out, dict(turn, state="done", started=1, number=1))
        db.write(self.out, "roster/" + db.key("researcher_j1"),
                 dict(role="researcher", address="researcher_j1", seat="researcher#1", created=1))
        board.post(self.out, "strategist_1", "Can we bound the girth?", context={"thread": "discussion"})
        job = initiative.offer(self.out, self.cfg, board.read_all(self.out), db.rows(self.out), [], 1, random.Random(1))
        self.assertIsNotNone(job)
        self.assertEqual(job["rank"], 4)
        self.assertEqual(job["target"], "researcher_j1")

    async def test_hybrid_lemma_verify_respects_lemma_verifier_config(self):
        seen_cfg = {}

        async def fake_call(**kwargs):
            seen_cfg.update(kwargs.get("agent_role_cfg") or {})
            return json.dumps(dict(verdict="VERIFIED", reason="Valid."))

        with agent_runner.use(fake_call):
            res = await private_review.ask(self.out, self.cfg, None, "lemma", "Check", dict(statement="A", evidence="B"))
        self.assertEqual(res["verdict"], "VERIFIED")
        self.assertEqual(seen_cfg["model"], "gpt-lemma")
        self.assertEqual(seen_cfg["reasoning_effort"], "high")

    async def test_voluntary_completion_does_not_wake_strategist(self):
        job = db.enqueue(self.out, "vol/1", "investigation", "harness",
                         dict(question="Explore?", voluntary=True, sample=[dict(key="k1")]),
                         target="researcher_j1", rank=4)
        job.update(number=5, state="running")
        db.save(self.out, job)
        with patch("hybrid.loop.ask", new=AsyncMock(return_value="Q1 OPEN\nFound a useful bound.")):
            await engine.run_one(self.out, self.cfg, None, "", {}, AsyncMock(), job)
        self.assertEqual(job["state"], "done")
        self.assertFalse(db.rows(self.out, "wake"))

    async def test_codex_tool_free_isolation_and_watcher_no_search(self):
        captured = []

        async def fake_provider(provider, prompt, wd, cfg, **kw):
            captured.append((provider, cfg))
            return "ok"

        with patch("shared.model_runner._provider_call", side_effect=fake_provider):
            await mr.run_model("codex", "verify", str(self.out), {"codex": {"model": "astra"}},
                               call_name="private_lemma_abc123")
            await mr.run_model("codex", "route", str(self.out), {"codex": {"model": "astra"}},
                               call_name="private_messenger_xyz")
            with agent_runner.activity(handle="teacher", address="teacher", watch_level="routine"):
                await mr.run_model("codex", "watch", str(self.out), {"codex": {"model": "astra"}},
                                   call_name="turn_teacher_10")

        self.assertTrue(captured[0][1]["codex"].get("_methodologist"))
        self.assertTrue(captured[1][1]["codex"].get("_methodologist"))
        self.assertTrue(captured[2][1]["codex"].get("_no_search"))
        self.assertFalse(captured[2][1]["codex"].get("_methodologist"))

        cmd_ref = mr.codex_command("p", captured[0][1]["codex"], str(self.out))
        self.assertNotIn("--search", cmd_ref)
        self.assertIn("features.shell_tool=false", cmd_ref)
        self.assertIn("read-only", cmd_ref)

        cmd_watch = mr.codex_command("p", captured[2][1]["codex"], str(self.out))
        self.assertNotIn("--search", cmd_watch)
        self.assertIn('web_search="disabled"', cmd_watch)
        self.assertIn("workspace-write", cmd_watch)

    async def test_provider_session_rotates_after_max_turns(self):
        seen = []
        with agent_runner.activity(handle="teacher", address="teacher"):
            for i in range(4):
                async with sessions.conversation(f"turn_teacher_{i}", str(self.out), "codex", "astra", {},
                                                 max_turns=2) as turn:
                    seen.append(turn.previous)
                    turn.session = f"sid-{i}" if not turn.previous else turn.previous
        self.assertEqual(seen, ["", "sid-0", "", "sid-2"])

    async def test_headless_model_runner_enforces_weekly_quota_brake(self):
        cfg = {
            "codex": {"model": "gpt-test"},
            "usage_limit": {"weekly_brakes": {"codex/gpt-test": 20}},
        }
        with patch("kernel.brakes.readings", return_value={"codex/gpt-test": {"remaining": 15, "reset": 9999999999}}), \
             patch("shared.model_runner.run_model", new=AsyncMock()) as run_mock, \
             patch("shared.model_runner.wait_for_quota", new=AsyncMock()) as wait_mock:
            with self.assertRaises(mr.UsageLimitError) as ctx:
                await mr.run_model_for_agent({"provider": "codex", "model": "gpt-test"}, "hi", str(self.out), cfg,
                                             call_name="turn_researcher_1")
        self.assertEqual(ctx.exception.error_type, "quota_brake")
        run_mock.assert_not_awaited()
        wait_mock.assert_not_awaited()

    async def test_private_review_assisted_respects_turn_cap(self):
        calls = 0

        async def looping_runner(**kwargs):
            nonlocal calls
            calls += 1
            return '```qed-help\ninvestigate\n```'

        res = await private_review.assisted(looping_runner, _planning_root=str(self.out),
                                            working_dir=str(self.out), config=self.cfg,
                                            prompt="hello", call_name="private_chair_1")
        self.assertEqual(calls, private_review.MAX_ASSISTED_TURNS + 1)
        self.assertIn("qed-help", res)

    async def test_repeat_wake_listener_caps_and_deactivates(self):
        sub = network_events.record(self.out, dict(target="teacher"), "listen",
                                    dict(args=["opportunity"], body="watch", repeat=True, wake=True), "s1")
        for i in range(network_events.MAX_REPEAT_WAKES + 5):
            network_events.deliver(self.out, sub, [(f"M{i+10}", f"Event {i}")])
        notices = [m for m in board.read_all(self.out) if m["context"].get("listener")]
        self.assertEqual(len(notices), network_events.MAX_REPEAT_WAKES)
        self.assertIn("deactivated", notices[-1]["text"])
        self.assertFalse(any(r["revision"] == sub["revision"] and r.get("active") for r in network_events.records(self.out)))


if __name__ == "__main__":
    unittest.main()
