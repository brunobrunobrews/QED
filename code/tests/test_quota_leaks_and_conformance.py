"""Regression tests for Hybrid quota-leak fixes, spec conformance, and safety guards."""
import json
import random
import tempfile
import time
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

        # 1 verified claim alone does not immediately wake Synthesizer; four with four questions trigger demand-driven curation ONCE.
        long_proof = "Step " * 2000
        from store import questions as question_queue
        for idx in range(1, 5):
            question_queue.add(self.out, "researcher_j1", f"Does property P{idx} extend?")
            item = bank.add(self.out, "researcher_j1", f"Property P{idx} holds", 1, 1, idx)
            bank.independent_result(self.out, item, "VERIFIED", f"Sound {idx}", long_proof, {})
        evidence.scan(self.out, self.cfg)
        sigs = [s for s in db.rows(self.out, "signals") if s["target"] == "synthesizer"]
        self.assertEqual(len(sigs), 1)
        ev = sigs[0]["material"]["claims"][0]["independent"]["evidence"]
        self.assertLess(len(ev), 700)
        self.assertIn("knowledge history", ev)
        # Routine STATE.md + fenced graph edges write silently without waking Orchestrator (Guard #6).
        evidence.batch(self.out, flush=True)
        tjob = next(j for j in db.rows(self.out) if j["target"] == "synthesizer")
        synth_reply = (
            "Verified L1-L3. Next frontier: odd degree.\n"
            '```json\n{"edges": [{"from": "L1", "to": "L2", "relation": "requires", "why": "direct", "confidence": "high"}]}\n```'
        )
        evidence.publish(self.out, dict(tjob, watch="synthesizer"), synth_reply)
        evidence.scan(self.out, self.cfg)
        self.assertFalse(db.rows(self.out, "wake"))
        self.assertIn("Verified L1-L3", question_queue.read_state(self.out))
        self.assertNotIn('"edges"', question_queue.read_state(self.out))

        # Explicit DECISION_NEEDED from Synthesizer DOES wake Orchestrator.
        tjob2 = db.enqueue(self.out, "watch/t2", "turn", "orchestrator", dict(watch="synthesizer", sources=[]), target="synthesizer")
        evidence.publish(self.out, dict(tjob2, watch="synthesizer"), "DECISION_NEEDED Main route falsified; reallocate.")
        evidence.scan(self.out, self.cfg)
        self.assertEqual(len(db.rows(self.out, "wake")), 1)

    async def test_kernel_profiles_orchestrator_tool_free_and_question_scoped_threads(self):
        import kernel
        from hybrid import actions
        from hybrid import commands as cmd
        # Coordinator profile enforces tool-free on Hybrid Orchestrator, Synthesizer, Methodologist.
        for handle in ("strategist", "synthesizer", "methodologist"):
            p = kernel.profile_for(f"turn_{handle}_1", dict(handle=handle, mode="hybrid"))
            self.assertEqual(p.name, "coordinator")
            self.assertTrue(p.tool_free)
            self.assertTrue(p.no_search)
        # Immune profile enforces local compute (not tool-free) with NO web search (Guard #5).
        imm_p = kernel.profile_for("turn_immune_1", dict(handle="immune", mode="hybrid"))
        self.assertEqual(imm_p.name, "immune")
        self.assertFalse(imm_p.tool_free)
        self.assertTrue(imm_p.no_search)
        self.assertFalse(imm_p.isolated)
        # Referee profile enforces isolated + dedicated referee lane.
        ref = kernel.profile_for("private_lemma_abc", dict(handle="lemma_verifier", mode="verify"))
        self.assertEqual(ref.name, "referee")
        self.assertTrue(ref.isolated)
        self.assertEqual(ref.lane, "referee")
        # Orchestrator is blocked from calling individual lemma verify.
        orch = dict(id="s1", role="strategist", target="strategist", seat="strategist#1", line="main", data={})
        with self.assertRaisesRegex(ValueError, "Explorers verify"):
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

    async def test_five_organ_immune_system_and_all_seven_quota_guards(self):
        from hybrid import actions, commands as cmd
        from store import immune as immune_store, questions as question_queue, tracks as track_store

        # Guard #1: Orchestrator sleeps naturally without end-sitting and wakes.ready() never respawns idle sitting.
        before_serial = db.read(self.out, "sitting")["serial"]
        ready_jobs = list(dispatch.ready(self.out, self.cfg, board.read_all(self.out), {}))
        self.assertEqual(ready_jobs, [])
        self.assertEqual(db.read(self.out, "sitting")["serial"], before_serial)

        # Immune privilege: fresh probe track has danger=0 and does NOT wake @immune.
        t1 = track_store.open_track(
            self.out, "researcher_j1",
            title="Discharging Approach",
            target="Positive average charge on minimal counterexample",
            bridge="Every triangulation has a reducible configuration",
            kill_condition="Icosahedral cap with adjacent 3-faces has charge < 12",
        )
        cfg_imm = {**self.cfg, "network": {"immune_cooldown_s": 0}}
        scan0 = immune_store.danger_scan(self.out, cfg_imm)
        self.assertEqual(scan0["wake_candidates"], [])

        # Accumulate load-bearing danger on T1 (4 running investigations, 3 open questions -> 8.5 >= 4.0)
        for i in range(4):
            job = db.enqueue(self.out, f"load/{i}", "investigation", "harness", dict(question=f"Case {i}", track=t1["id"]), target=f"researcher_j{i + 2}")
            db.save(self.out, dict(job, state="running", started=time.time()))
        for i in range(3):
            question_queue.add(self.out, "researcher_j1", f"Does discharging hold for case {i}?", track=t1["id"])
        evidence.scan(self.out, cfg_imm)
        imm_sigs = [s for s in db.rows(self.out, "signals") if s["target"] == "immune"]
        self.assertEqual(len(imm_sigs), 1)
        # Guard #2: Re-scanning after adding a 4th question (danger drift 8.5 -> 10.0) MUST NOT emit a second signal.
        question_queue.add(self.out, "researcher_j1", "Does discharging hold for case 4?", track=t1["id"])
        evidence.scan(self.out, cfg_imm)
        imm_sigs2 = [s for s in db.rows(self.out, "signals") if s["target"] == "immune"]
        self.assertEqual(len(imm_sigs2), 1)

        # Stage-1 effort is "routine"
        evidence.batch(self.out, flush=True)
        ijob = next(j for j in db.rows(self.out) if j["target"] == "immune")
        self.assertEqual(watcher_effort.reading(dict(ijob, watch="immune")), "routine")

        # Guard #5 (Self-Tolerance): @immune cannot call verify or paper
        imm_row = dict(ijob, role="immune", seat="immune#1", line="l1")
        with self.assertRaisesRegex(ValueError, "Self-tolerance"):
            await actions.execute(self.out, cfg_imm, imm_row, *cmd.parse("verify\nstatement: X\nproof: Y"), "iv1")
        # Damaged self is not self: two verified lemmas in conflict may go back to the Referees.
        await actions.execute(self.out, cfg_imm, imm_row, *cmd.parse("verify L1 --against L2"), "iv2")
        self.assertTrue([j for j in db.rows(self.out) if j["kind"] == "verify" and j["data"].get("against") == "L2"])
        with self.assertRaisesRegex(ValueError, "explorers"):
            await actions.execute(self.out, cfg_imm, imm_row, *cmd.parse("paper search planar"), "ip1")

        # Guard #2 (Auto-Apoptosis) + Guard #7 (No Orchestrator wake on plain exit)
        evidence.publish(self.out, dict(ijob, watch="immune"), "Checked small triangulations; no crack bound.")
        db.save(self.out, dict(ijob, state="done"))
        evidence.scan(self.out, cfg_imm)
        self.assertFalse(db.rows(self.out, "wake"))
        scan_after = immune_store.danger_scan(self.out, cfg_imm)
        self.assertTrue(scan_after["assessments"][0]["anergic"])
        self.assertEqual(scan_after["wake_candidates"], [])

        # Memory Antibody + APC Presentation (Guard #4: deduped, clears anergy at most ONCE per revision)
        orch_row = dict(id="o1", role="strategist", target="strategist", seat="strategist#1", line="m", data={})
        ab, _ = await actions.execute(
            self.out, cfg_imm, imm_row,
            *cmd.parse("antibody remember\nepitope: Adjacent 3-faces break discharging sum\nkeywords: discharging, 3-face\nsource: T0\nwitness: G12 gives 11.4 < 12"),
            "ab1",
        )
        self.assertEqual(ab["id"], "A6")     # A1 to A5 are inherited
        p1, _ = await actions.execute(
            self.out, cfg_imm, orch_row,
            *cmd.parse(f"antibody present {t1['id']} A4\nwhy: Same dual-graph obstruction"),
            "ap1",
        )
        self.assertTrue(p1["reopened_anergy"])
        p2, _ = await actions.execute(
            self.out, cfg_imm, orch_row,
            *cmd.parse(f"antibody present {t1['id']} A4\nwhy: Repeated"),
            "ap2",
        )
        self.assertTrue(p2["already_presented"])

        evidence.scan(self.out, cfg_imm)
        reopened = [s for s in db.rows(self.out, "signals") if s["target"] == "immune"]
        self.assertEqual(len(reopened), 2)
        issued = db.read(self.out, "immune")["last_wake_ts"]
        evidence.scan(self.out, cfg_imm)
        self.assertEqual(db.read(self.out, "immune")["last_wake_ts"], issued)
        evidence.batch(self.out, flush=True)
        self.assertEqual(len([r for r in db.rows(self.out) if r["target"] == "immune"]), 2)

        # Opsonize with --mature unlocks ONE Stage-2 deep follow-up, and does NOT wake Orchestrator (Guard #7)
        op, _ = await actions.execute(
            self.out, cfg_imm, imm_row,
            *cmd.parse(f"antibody opsonize {t1['id']} --mature\nepitope: Margin shrinks at n=12\nseverity: partial\nwitness: min charge 0.02"),
            "op1",
        )
        self.assertTrue(op["mature_scheduled"])
        scan_s2 = immune_store.danger_scan(self.out, cfg_imm)
        self.assertEqual(scan_s2["wake_candidates"][0]["next_stage"], 2)
        self.assertFalse(db.rows(self.out, "wake"))

        # Guard #3: Blind Referee refutation is recorded passively in unharvested_refutations with ZERO dedicated wake!
        ref_item = bank.add(self.out, "researcher_j1", "False conjecture F", 1, 1, 1)
        bank.independent_result(self.out, ref_item, "REFUTED", "Counterexample n=5", "n=5 fails", {})
        await actions.execute(
            self.out, cfg_imm, imm_row,
            *cmd.parse(f"antibody pass {t1['id']}\nattempted: Tried n<=14 sweep\nwhy: survived_probe\nreopen_if: bridge drops planarity"),
            "pass1",
        )
        prev_imm_sigs = len([s for s in db.rows(self.out, "signals") if s["target"] == "immune"])
        evidence.scan(self.out, cfg_imm)
        self.assertEqual(len([s for s in db.rows(self.out, "signals") if s["target"] == "immune"]), prev_imm_sigs)
        self.assertTrue(any(r["ref"] == ref_item["id"] for r in immune_store.danger_scan(self.out, cfg_imm)["unharvested_refutations"]))

    async def test_quiescent_wake_once_and_immune_plausible_and_bank_stall(self):
        from store import immune as immune_store, tracks as track_store

        # Bug #6 fix: When all non-orchestrator work finishes and queue is empty, wake Orchestrator ONCE (no silent deadlock),
        # and NEVER spin a second time if Orchestrator finishes without launching new work (Quota Guard #1).
        done_job = db.enqueue(self.out, "fin/1", "investigation", "harness", dict(question="Done?"), target="researcher_j1")
        done_job.update(state="done", finished=1000.0, result="Finished.")
        db.save(self.out, done_job)
        self.enterContext(patch("hybrid.initiative.standing_leads", lambda *a: []))     # they are resting
        ready1 = list(dispatch.ready(self.out, self.cfg, board.read_all(self.out), {}))
        self.assertEqual(len(ready1), 1)
        self.assertEqual(ready1[0]["target"], "strategist")
        # Mark that quiescent sitting done without spawning any new work -> MUST NOT wake again!
        db.save(self.out, dict(ready1[0], state="done", finished=1005.0))
        ready2 = list(dispatch.ready(self.out, self.cfg, board.read_all(self.out), {}))
        self.assertEqual(ready2, [])

        # Bug #7 fix:
        # (a) "plausible" bridges ARE assessed by Immune (not skipped!), and
        # (b) prose containing "unverified" MUST still count as a stalled turn (checked via Bank status, not substring!).
        t_plaus = track_store.open_track(
            self.out, "researcher_j1",
            title="Cyclic 5-connected matching cover",
            target="3-edge-coloring",
            bridge="Matching cover recombination holds on cyclically 5-connected graphs",
            kill_condition="Explicit 3-edge-cut obstruction",
        )
        track_store.update_bridge(self.out, "researcher_j1", "researcher", t_plaus["id"], status="plausible", reason="Small cases look plausible")
        # Worker finishes with prose containing "unverified" (which contains substring "verified"!) and ZERO Bank lemmas
        stalled_job = db.enqueue(
            self.out, "stall/1", "investigation", "harness",
            dict(question="Test bridge", track=t_plaus["id"]),
            target="researcher_j2",
        )
        stalled_job.update(state="done", started=100.0, finished=time.time() + 5.0, result="The reduction remains unverified.")
        db.save(self.out, stalled_job)
        scan = immune_store.danger_scan(self.out, {**self.cfg, "network": {"immune_cooldown_s": 0}})
        t_assess = next((a for a in scan["assessments"] if a["target"] == t_plaus["id"]), None)
        self.assertIsNotNone(t_assess)
        self.assertEqual(t_assess["breakdown"]["stalled_turns"], 1)
        self.assertGreater(t_assess["danger"], 0.0)

    def quiet_turns(self):
        jobs = list(dispatch.ready(self.out, self.cfg, board.read_all(self.out), {}))
        return [j for j in jobs if j["target"] == "strategist"]

    async def test_exhausted_open_question_does_not_block_the_quiet_wake(self):
        from hybrid import initiative
        self.enterContext(patch("hybrid.initiative.standing_leads", lambda *a: []))     # they are resting
        post = board.post(self.out, "researcher_j1", "Can two faces be separated?", context={"thread": "discussion"})
        initiative.catalogue(self.out, board.read_all(self.out))
        initiative.assign_track(self.out, "synthesizer", "synthesizer", "M" + str(post["id"]), self.bridge())
        for sitting in dispatch.ready(self.out, self.cfg, board.read_all(self.out), {}):
            db.save(self.out, dict(sitting, state="done", started=1.0, finished=2.0))
        for n in range(2):
            self.assertEqual(self.quiet_turns(), [])     # peers can still take it
            messages = board.read_all(self.out)
            draw = initiative.offer(self.out, self.cfg, messages, db.rows(self.out), [], 1)
            self.assertEqual(draw["data"]["sample"][0]["source"], "M" + str(post["id"]))
            db.save(self.out, dict(draw, state="done", started=time.time() - 2, finished=time.time() - 1))
        self.assertIsNone(initiative.offer(self.out, self.cfg, board.read_all(self.out), db.rows(self.out), [], 1))
        turn, = self.quiet_turns()
        db.save(self.out, dict(turn, state="done", started=20.0, finished=21.0))
        self.assertEqual(self.quiet_turns(), [])

    def bridge(self):
        from store import tracks as track_store
        return track_store.open_track(self.out, "strategist", title="Cover", target="Coloring", bridge="Covers give colorings",
                                      kill_condition="A frozen cover")["id"]

    def test_attempts_at_the_step_are_healthy_and_plan_movement_resets_drift(self):
        from store import immune as immune_store, tracks as track_store
        tid = self.bridge()
        def work(n, **data):
            job = db.enqueue(self.out, f"s/{n}", "investigation", "harness", dict(question=f"Q{n}", track=tid, **data), target=f"researcher_j{n}")
            item = bank.add(self.out, "researcher_j1", f"Example {n}", 1, 1, n)
            bank.independent_result(self.out, item, "VERIFIED", "Sound", "Proof", {})
            db.save(self.out, dict(job, state="done", started=time.time(), finished=time.time() + n, banked=[] if data else [item["id"] if isinstance(item, dict) else item]))
            return immune_store.danger_scan(self.out)["assessments"][0]["breakdown"]["stalled_turns"]
        self.assertEqual(work(1, **{"missing-step": True}), 0)          # 1st honest attempt at the step is healthy
        self.assertEqual([work(n) for n in (2, 3, 4)], [0, 0, 0])       # up to STEP_HALF verified lemmas are healthy
        self.assertEqual(work(5), 1)                                    # 4th verified lemma on static plan = drift
        self.assertEqual(work(6, **{"missing-step": True}), 2)          # repeated fruitless step attempt also adds tension
        # A first plan names the step. After that, writing a new one leaves the drift until Immune finds that it moved.
        track_store.update_plan(self.out, "synthesizer", "synthesizer", tid, "First plan.")
        t = dict(track_store.get(self.out, tid), moved_at=0)
        db.write(self.out, "tracks/" + tid, t)
        t = track_store.update_plan(self.out, "synthesizer", "synthesizer", tid, "Updated plan after breakthrough.", new_step=True)
        self.assertEqual(immune_store.danger_scan(self.out)["assessments"][0]["breakdown"]["stalled_turns"], 2)
        db.write(self.out, "tracks/" + tid, dict(t, moved_at=time.time() + 10))
        self.assertEqual(immune_store.danger_scan(self.out)["assessments"][0]["breakdown"]["stalled_turns"], 0)

    async def test_researcher_is_credited_for_lemmas_its_turn_verified(self):
        from hybrid import mailbox
        from store import immune as immune_store
        tid = self.bridge()
        def stalled():
            return immune_store.danger_scan(self.out)["assessments"][0]["breakdown"]["stalled_turns"]
        job = db.enqueue(self.out, "w/1", "investigation", "harness", dict(question="Q", track=tid), target="researcher_j1")
        with patch("shared.private_review.check_claim", new=AsyncMock(return_value=("VERIFIED", "Checked"))):
            packet = dict(args=[], body="", statement="One is odd.", proof="One is 2*0+1.")
            first = await mailbox.live_check(self.out, self.cfg, dict(job, number=1), {}, "verify", packet, "a")
            self.assertEqual(bank.get(self.out, first["bank_id"])["author"], "detailed_verifier")
            row = dict(job, number=1)
            await mailbox.live_check(self.out, self.cfg, row, {}, "verify", packet, "b")
            self.assertNotIn("banked", row)              # already verified, so no progress
            db.save(self.out, dict(row, state="done", started=time.time(), finished=time.time() + 1))
            self.assertEqual(stalled(), 1)
            await mailbox.live_check(self.out, self.cfg, row, {}, "verify", dict(packet, statement="Three is odd."), "c")
            db.save(self.out, dict(row, state="done", started=time.time(), finished=time.time() + 1))
            self.assertEqual(stalled(), 0)
        # A check saved by Safe Stop finishes as its own job.
        later = db.enqueue(self.out, "w/2", "investigation", "harness", dict(question="Q", track=tid), target="researcher_j2")
        db.save(self.out, dict(later, state="done", started=later["created"], finished=time.time() + 1))
        self.assertEqual(stalled(), 1)
        check = db.enqueue(self.out, "mailbox-verify/x", "verify", "researcher_j2", dict(mailbox_key="x"))
        db.save(self.out, dict(check, state="done", result=dict(bank_id=row["banked"][0], verdict="VERIFIED")))
        self.assertEqual(stalled(), 0)

    async def test_immune_does_not_wake_itself_by_upgrading_a_bridge(self):
        from store import immune as immune_store, tracks as track_store
        tid = self.bridge()
        cfg = {**self.cfg, "network": {"immune_cooldown_s": 0}}
        for n in range(4):
            job = db.enqueue(self.out, f"w/{n}", "investigation", "harness", dict(question="Q", track=tid), target=f"researcher_j{n+1}")
            db.save(self.out, dict(job, state="done", started=time.time(), finished=time.time() + 1))
        def due():
            return [c["target"] for c in immune_store.danger_scan(self.out, cfg)["wake_candidates"]]
        target = immune_store.danger_scan(self.out, cfg)["wake_candidates"][0]
        immune_store.mark_wake_issued(self.out, [(tid, target["revision"], 1)])
        track_store.update_bridge(self.out, "immune", "immune", tid, status="plausible", refs="M1", reason="Survived the small cases")
        dispatch.publish(self.out, dict(id="i", target="immune", watch="immune", data=dict(evidence=[dict(targets=[target])])), "PASS")
        self.assertEqual(due(), [])
        track_store.update_bridge(self.out, "researcher_j1", "researcher", tid, bridge_text="A changed bridge", reason="Repaired")
        self.assertEqual(due(), [tid])                   # a colleague's change is examined

    def test_open_questions_add_danger_only_as_work_builds_on_the_track(self):
        from store import immune as immune_store, questions as question_queue
        tid = self.bridge()
        for n in range(12):
            question_queue.add(self.out, "researcher_j1", f"Is case {n} colorable?", track=tid)
        def track():
            return next(a for a in immune_store.danger_scan(self.out)["assessments"] if a["target"] == tid)
        self.assertEqual((track()["danger"], track()["wake_ready"]), (0.0, False))
        job = db.enqueue(self.out, "w/1", "investigation", "harness", dict(question="Q", track=tid), target="researcher_j2")
        db.save(self.out, dict(job, state="running", started=time.time()))
        self.assertEqual(track()["danger"], 2.5)         # one investigation, one question

    def test_a_track_stays_frozen_until_both_links_are_repaired(self):
        from store import tracks as track_store
        def bridge(**kw):
            return track_store.update_bridge(self.out, "researcher_j1", "researcher", tid, **kw)
        def target(**kw):
            return track_store.update_target(self.out, "researcher_j1", "researcher", tid, **kw)
        for first, second in ((bridge, target), (target, bridge)):
            tid = self.bridge()
            bridge(status="refuted", reason="The reduction fails")
            target(refuted=True, reason="A small counterexample")
            fix = {bridge: dict(bridge_text="A new reduction"), target: dict(target_text="A weaker target")}
            half = first(**fix[first])
            self.assertEqual((half["phase"], half["freeze_reason"]),
                             ("frozen", "target_refuted" if first is bridge else "bridge_refuted"))
            whole = second(**fix[second])
            self.assertEqual((whole["phase"], whole["freeze_reason"]), ("probe", ""))

    async def test_target_leverage_and_verified_bridge_immune_probing(self):
        from hybrid import actions, commands as cmd
        from store import immune as immune_store, tracks as track_store

        cfg = {**self.cfg, "network": {"immune_cooldown_s": 0}}
        orch_row = dict(id="o1", role="strategist", target="strategist", seat="strategist#1", line="m", data={})
        imm_row = dict(id="i1", role="immune", target="immune", seat="immune#1", line="m", data={})

        # 1. Open track with explicit leverage: field and mark its classical bridge VERIFIED
        t1, _ = await actions.execute(
            self.out, cfg, orch_row,
            *cmd.parse(
                "track open\n"
                "title: Cyclic 5-connected matching cover\n"
                "target: Every cyclically 5-connected planar cubic graph admits a matching-cover recombination\n"
                "leverage: Cyclic 5-connectivity eliminates 3-edge-cut obstructions, leaving only bounded local overlaps\n"
                "bridge: Birkhoff 1913 minimal counterexample reduction\n"
                "kill: Counterexample cyclically 5-connected cubic graph without recombination"
            ),
            "t_open_lev",
        )
        self.assertIn("Cyclic 5-connectivity", t1["leverage"])
        self.assertIn("Leverage (why easier than theorem):", track_store.render_markdown(self.out))
        track_store.update_bridge(self.out, "researcher_j1", "researcher", t1["id"], status="verified", reason="Classical Birkhoff theorem")
        track_store.verdict(self.out, "strategist", "strategist", t1["id"], "promote", reason="Bridge is classical", cfg=cfg)

        # 2. Healthy verified-bridge track with 0 stalls and 0 APC -> 0 Danger (zero noise / zero quota leak!)
        scan0 = immune_store.danger_scan(self.out, cfg)
        a0 = next(a for a in scan0["assessments"] if a["target"] == t1["id"])
        self.assertEqual(a0["attack_surface"], "target_mechanism")
        self.assertEqual(a0["danger"], 0.0)
        self.assertFalse(a0["wake_ready"])

        # 3. Once the unproven target/leverage stalls -> @immune wakes specifically on target_mechanism!
        stalled_job = db.enqueue(
            self.out, "st/1", "investigation", "harness",
            dict(question="Recombine matching covers", track=t1["id"]),
            target="researcher_j1",
        )
        db.save(self.out, dict(stalled_job, state="done", started=time.time(), finished=time.time() + 1, result="No proof found."))
        scan1 = immune_store.danger_scan(self.out, cfg)
        a1 = next(a for a in scan1["assessments"] if a["target"] == t1["id"])
        self.assertEqual(a1["attack_surface"], "target_mechanism")
        self.assertGreaterEqual(a1["danger"], a1["threshold"])
        self.assertTrue(a1["wake_ready"])

        # 4. Calling the target false stops nothing by itself. A blind Referee checks the counterexample first.
        async def referee(verdict, **more):
            check = next(j for j in db.rows(self.out) if j["kind"] == "verify" and j["state"] == "ready" and not j["origin"].startswith("bridge/"))
            self.assertIn("is false.\n" + track_store.get(self.out, t1["id"])["target"], check["data"]["statement"])
            db.save(self.out, dict(check, state="done", started=1.0, finished=2.0, result=dict(verdict=verdict, **more)))
            dispatch.scan(self.out, cfg)
            return track_store.get(self.out, t1["id"])

        claim, _ = await actions.execute(self.out, cfg, imm_row, *cmd.parse(f"track target {t1['id']} refuted\nIt fails on the cube"), "t_ref_wrong")
        self.assertEqual(claim["phase"], "deepen")
        self.assertIn("It fails on the cube", track_store.render_markdown(self.out))
        kept = await referee("GAP", reason="The cube has a recombination.")
        self.assertEqual(kept["phase"], "deepen")
        self.assertFalse(kept["target_doubts"])
        self.assertIn("The cube has a recombination.", kept["target_note"])
        self.assertFalse(any(w["event"].get("freeze_reason") == "target_refuted" for w in db.rows(self.out, "wake")))

        # What was learned from a counterexample stands or falls with it. Another visit's lesson stays.
        async def visit(n, *sent):
            for k, text in enumerate(sent):
                await actions.execute(self.out, cfg, dict(imm_row, id=n), *cmd.parse(text), f"{n}/{k}")
        lesson = "antibody remember\nsource: {}\nepitope: {}\nwitness: W\nkeywords: matching-cover, recombination"
        remembered = lambda: {a["epitope"] for a in immune_store.all_antibodies(self.out) if a["author"] != "inherited"}
        await visit("v0", lesson.format(t1["id"], "Overlaps matter"))
        await visit("v1", lesson.format(t1["id"], "Prisms break it"), f"track target {t1['id']} refuted\nIt fails on the prism")
        # A second counterexample waits for its own answer. It does not cancel the first check.
        await visit("v2", f"track target {t1['id']} refuted\nIt fails on the wheel", lesson.format("L4", "Wheels are special"))
        self.assertEqual([d["note"] for d in track_store.get(self.out, t1["id"])["target_doubts"]], ["It fails on the prism", "It fails on the wheel"])
        self.assertEqual(remembered(), {"Overlaps matter", "Prisms break it", "Wheels are special"})
        for note in ("prism", "wheel"):
            check = next(j for j in db.rows(self.out) if j["kind"] == "verify" and j["state"] == "ready" and note in j["data"]["proof"])
            db.save(self.out, dict(check, state="done", started=1.0, finished=2.0, result=dict(verdict="INSUFFICIENT", reason=f"The {note} works.")))
            dispatch.scan(self.out, cfg)
        self.assertEqual(track_store.get(self.out, t1["id"])["target_doubts"], [])
        self.assertEqual(remembered(), {"Overlaps matter", "Wheels are special"})
        gone = next(a for a in immune_store.all_antibodies(self.out, forgotten=True) if a.get("forgotten"))
        self.assertNotIn(gone["id"], {a["id"] for t in immune_store.danger_scan(self.out, cfg)["assessments"] for a in t["matched_antibodies"]})
        with self.assertRaisesRegex(ValueError, "The prism works"):
            immune_store.present(self.out, "synthesizer", t1["id"], gone["id"], why="Same shape")
        # Learned again from something that holds, it comes back under the same number.
        self.assertEqual(immune_store.remember(self.out, "immune", epitope="Prisms break it", witness="L9", source_ref="L9")["id"], gone["id"])
        self.assertIn("Prisms break it", remembered())

        ref_res, _ = await actions.execute(
            self.out, cfg, imm_row,
            *cmd.parse(f"track target {t1['id']} refuted\nCounterexample on 36-vertex cyclically 5-connected cubic graph"),
            "t_ref_target",
        )
        self.assertEqual(ref_res["phase"], "deepen")
        ref_res = await referee("VERIFIED", bank_id="L7")
        self.assertEqual((ref_res["phase"], ref_res["freeze_reason"]), ("frozen", "target_refuted"))
        self.assertIn("L7", ref_res["target_refs"])
        self.assertTrue(any(w["event"].get("freeze_reason") == "target_refuted" for w in db.rows(self.out, "wake")))

        # 5. Repairing target:/leverage: unfreezes back to probe and changes target_revision!
        rep_res, _ = await actions.execute(
            self.out, cfg, orch_row,
            *cmd.parse(f"track target {t1['id']}\nleverage: Restrict to 3-matching covers avoiding Petersen minors\nwhy: Narrowed mechanism"),
            "t_rep_target",
        )
        self.assertEqual(rep_res["phase"], "probe")
        self.assertEqual(rep_res["freeze_reason"], "")
        self.assertNotEqual(immune_store.target_revision("track", t1), immune_store.target_revision("track", rep_res))

    async def test_direct_explorer_submit_ready_to_submit_and_a_real_step_wake_the_lead(self):
        from hybrid import actions, commands as cmd, wakes as evidence

        cfg = self.cfg
        res_row = dict(id="r1", role="researcher", target="researcher_j1", seat="researcher#1", line="l1", data={})
        imm_row = dict(id="i1", role="immune", target="immune", seat="immune#1", line="l1", data={})

        # 1. Direct Explorer submit is allowed (goes to Blind Referee), deduplicated while in review, blocked for @immune
        l1 = bank.add(self.out, "researcher_j1", "Five-color theorem", 1, 1, 1)
        bank.independent_result(self.out, l1, "VERIFIED", "Clean induction", "ok", {})
        with self.assertRaisesRegex(ValueError, "Only Explorers"):
            await actions.execute(self.out, cfg, imm_row, *cmd.parse("submit\nproof: Complete proof."), "sub_imm")
        sub1, _ = await actions.execute(
            self.out, cfg, res_row,
            *cmd.parse(f"submit --depends {l1['id']}\nproof: Complete five-color proof using {l1['id']}."),
            "sub_res_1",
        )
        self.assertEqual(db.job(self.out, sub1["id"])["kind"], "submit")
        with self.assertRaisesRegex(ValueError, "already in Blind Referee review"):
            await actions.execute(
                self.out, cfg, res_row,
                *cmd.parse("submit\nproof: Duplicate concurrent submission."),
                "sub_res_2",
            )

        # 2. Synthesizer READY_TO_SUBMIT (even with markdown prefix!) emits urgent wake; routine prose stays silent
        s_row = dict(id="syn1", target="synthesizer", watch="synthesizer", data=dict(sources=["L1"]))
        evidence.publish(self.out, s_row, "Routine STATE.md refresh.")
        evidence.scan(self.out, cfg)
        self.assertFalse(any(w["event"].get("update") == "syn1" for w in db.rows(self.out, "wake")))

        s_row2 = dict(id="syn2", target="synthesizer", watch="synthesizer", data=dict(sources=["L1"]))
        evidence.publish(self.out, s_row2, "## **READY_TO_SUBMIT**\nL1 settles the main theorem.")
        evidence.scan(self.out, cfg)
        w2 = [w for w in db.rows(self.out, "wake") if w["event"].get("update") == "syn2"]
        self.assertEqual(len(w2), 1)
        self.assertTrue(w2[0]["event"].get("urgent"))

        # 3. A pile of verified lemmas wakes nobody. Immune finding less left to prove does.
        for idx in range(2, 9):
            item = bank.add(self.out, "researcher_j1", f"Lemma {idx}", 1, 1, 1)
            bank.independent_result(self.out, item, "VERIFIED", "Checked", "ok", {})
        before = db.rows(self.out, "wake")
        evidence.scan(self.out, cfg)
        self.assertEqual(db.rows(self.out, "wake"), before)
        from store import immune, tracks
        tid = self.bridge()
        tracks.update_plan(self.out, "synthesizer", "synthesizer", tid, "Missing: every cover lifts.")
        immune.record_pass(self.out, "immune", tid, attempted="Compared both plans", why="survived_probe", reopen_if="New step",
                           moved="Only even covers are left")
        moved, = [w["event"] for w in db.rows(self.out, "wake") if w["event"].get("event") == "step_moved"]
        self.assertIn("Only even covers are left", moved["change"])


if __name__ == "__main__":
    unittest.main()
