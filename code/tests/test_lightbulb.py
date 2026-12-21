"""Scripted reviews exercise the real scheduler, files and tool protocol."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

from shared import agent_runner
from shared import board
from modes.tight import branches
from modes.tight import chair_actions
from modes.tight import prover as dp
from shared import lemma_bank as bank
from modes.tight import lightbulb
from shared import hitl
from shared import private_review
from shared import safe_stop
from shared import settings
from modes.tight import strategies
from shared import subprojects


CLAIM = "The cut has even size."
EVIDENCE = "Every cycle crosses the cut an even number of times."
MATCH = dict(target="ST1", statement=CLAIM, evidence=EVIDENCE,
             mechanism="Decompose the graph into cycles", test="Check the Eulerian hypothesis")
VERDICT = json.dumps(dict(verdict="VERIFIED", reason="Cycle crossings pair at entry and exit."))
REQUEST = "@verifier\n```qed-verify\n" + json.dumps(dict(statement=CLAIM, proof=EVIDENCE)) + "\n```"


class ReviewTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        # Isolate this scheduler test from separate private research calls.
        self.enterContext(patch("shared.knowledge.debrief", AsyncMock(return_value=None)))
        self.enterContext(patch("modes.tight.research.checkpoint", AsyncMock(return_value=None)))
        self.enterContext(patch("shared.knowledge.map_event", AsyncMock(return_value="")))
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.out = d.name
        self.cfg = {"decomposition": {"strategist": {"enabled": True, "attempts_per_strategy": 2},
                                      "max_decompositions": 5}}
        Path(strategies.map_file(self.out)).write_text("strategies: [{id: ST1}, {id: ST2}, {id: ST3}]")
        branches.allocate(self.out, "b1")
        strategies.assign(self.out, 1, preferred="ST1")
        strategies.record_judgment(self.out, "ST1", 1, dict(
            verdict="BLOCKED", strongest="the reduction", gap="Private parity obstruction"))
        strategies.mark(self.out, "ST1", "blocked")
        self.state = dp.DecompositionState(self.out, "b1")
        self.state.attempt = branches.allocate(self.out, "b1")
        strategies.assign(self.out, 2, preferred="ST2")
        dp.configure_bank(self.out, self.cfg)
        tok = dp.CURRENT_STATE.set(self.state)
        self.addCleanup(dp.CURRENT_STATE.reset, tok)

    def script(self, action="return", hit=None, **other):
        runner = agent_runner.Scripted({"private_monitor": json.dumps(hit or MATCH),
            "private_chair": json.dumps(dict(action=action, reason="The gap closes", **MATCH)),
            "private_lemma": VERDICT, **other})
        self.enterContext(agent_runner.use(runner))
        return runner

    async def observe(self):
        await lightbulb.observe(self.state, self.cfg, None, {"proof": EVIDENCE})

    async def test_private_match_return_then_resume_same_checkpoint(self):
        self.assertTrue(lightbulb.enabled({}))
        self.assertFalse(settings.parallel({})["cross_pollinate"])
        runner = self.script()
        await self.observe()
        self.assertEqual(len(runner.calls), 2)
        for call in runner.calls:
            self.assertNotEqual(call["working_dir"], self.out)
            self.assertNotIn("qed-subagents", call["prompt"])
        self.assertTrue(await chair_actions.checkpoint(self.out, "b1", self.cfg))
        self.assertEqual(strategies.assigned(self.out, 3), "ST1")
        self.assertIn(EVIDENCE, lightbulb.instructions(self.out, 3))
        self.assertFalse(lightbulb.instructions(self.out, 2))
        self.assertNotIn(EVIDENCE, board.format_messages(board.read_all(self.out)))
        self.assertEqual(strategies.statuses(self.out)["ST2"]["status"], "paused")
        self.assertIn("ST2", strategies.parked_routes(self.out, "b1"))
        self.state.attempt = branches.allocate(self.out, "b1")
        strategies.record_judgment(self.out, "ST1", 3, dict(verdict="REFUTED", gap="impossible"))
        self.cfg["decomposition"].update(auto_plan_budget=False, max_decompositions=3)
        self.cfg["decomposition"]["parallel"] = dict(lightbulb=False)
        chair = self.script(action="resume", private_chair=json.dumps(
            dict(action="resume", target="ST2", reason="The detour failed and the saved plan remains promising.")))
        with patch.object(dp, "route_brief", return_value=None), self.assertRaises(dp._SwitchStrategy):
            await dp.strategy_for_attempt(self.state, "", "", "", self.cfg, {})
        self.assertEqual(len(chair.calls), 1)
        self.assertIn("ST2", chair.calls[0]["prompt"])
        self.assertFalse(strategies.parked_routes(self.out, "b1"))
        self.assertEqual(branches.current(self.out, "b1"), 2)
        self.assertEqual(strategies.plan_budget(self.out, self.cfg)["used"], 3)

    async def test_chair_can_defer_then_return_before_assigning_another_route(self):
        self.script()
        await self.observe()
        await chair_actions.checkpoint(self.out, "b1", self.cfg)
        self.state.attempt = branches.allocate(self.out, "b1")
        strategies.record_judgment(self.out, "ST1", 3, dict(verdict="REFUTED", gap="impossible"))
        self.script(private_chair=['{"action":"defer","reason":"ST3 tests the obstruction directly."}',
                                   '{"action":"resume","target":"ST2","reason":"Continue the earlier idea."}'])
        with patch.object(dp, "route_brief", return_value=None):
            await dp.strategy_for_attempt(self.state, "", "", "", self.cfg, {})
            self.assertEqual(strategies.assigned(self.out, 4), "ST3")
            self.assertIn("ST2", strategies.parked_routes(self.out, "b1"))
            self.assertFalse(strategies.parked_routes(self.out, "b2"))
            strategies.record_judgment(self.out, "ST3", 4, dict(verdict="VIABLE", gap="one step"))
            self.state.attempt = branches.allocate(self.out, "b1")
            with self.assertRaises(dp._SwitchStrategy):
                await dp.strategy_for_attempt(self.state, "", "", "", self.cfg, {})
        self.assertEqual(branches.current(self.out, "b1"), 2)
        self.assertEqual(strategies.statuses(self.out)["ST3"]["status"], "viable")
        self.assertEqual(strategies.plan_budget(self.out, self.cfg)["used"], 4)

    async def test_automatic_abandon_preserves_work_and_hitl_can_decline_resume(self):
        folder = Path(self.state.get_proof_dir())
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "key_steps.md").write_text(EVIDENCE)
        strategies.steer(self.out, "b1", "ST3", 2, config=self.cfg,
                         chair=dict(id="switch", previous="ST2", action="abandon", operator=False,
                                    reason="Try a shorter proof.", pending=False))
        self.assertTrue(strategies.apply_steering(self.out, "b1", self.cfg))
        self.assertIn("ST2", strategies.parked_routes(self.out, "b1"))
        self.cfg["decomposition"]["hitl"] = dict(mode="hitl")
        self.state.attempt = branches.allocate(self.out, "b1")
        runner = self.script(private_chair='{"action":"resume","target":"ST2","reason":"Finish the cut proof."}')
        await lightbulb.review_paused(self.state, self.cfg, None, 3)
        req = strategies.steering(self.out)["b1"]["chair"]
        self.assertTrue(req["pending"])
        strategies.decide_switch(self.out, "b1", req["id"], False)
        await lightbulb.review_paused(self.state, self.cfg, None, 3)
        self.assertEqual(len(runner.calls), 1)
        self.assertFalse(strategies.steering(self.out))
        self.assertIn("ST2", strategies.parked_routes(self.out, "b1"))
        self.assertEqual((folder / "key_steps.md").read_text(), EVIDENCE)

    async def test_alerts_off_does_not_disable_pre_panel_checkpoint(self):
        self.cfg["decomposition"]["parallel"] = dict(lightbulb=False)
        runner = self.script()
        await self.observe()
        self.assertFalse(runner.calls)
        self.assertTrue(await lightbulb.before_panel(self.state, "EXPAND", self.cfg, None))
        self.assertEqual(len(runner.calls), 1)

    async def test_no_repeated_alert_or_fabricated_evidence(self):
        runner = self.script(action="dismiss")
        await self.observe()
        await self.observe()
        self.assertEqual(len(runner.calls), 2)
        self.assertFalse(strategies.steering(self.out))
        await lightbulb.observe(self.state, self.cfg, None, {"proof": "not the quoted text"})
        self.assertEqual(len(runner.calls), 3)

    async def test_hitl_rejection_is_retained(self):
        self.cfg["decomposition"]["hitl"] = {"mode": "hitl"}
        self.script()
        await self.observe()
        chair = strategies.steering(self.out)["b1"]["chair"]
        self.assertTrue(chair["pending"])
        self.assertFalse(strategies.apply_steering(self.out, "b1", self.cfg))
        strategies.decide_switch(self.out, "b1", chair["id"], False)
        await self.observe()
        self.assertFalse(strategies.steering(self.out))
        self.assertEqual(branches.current(self.out, "b1"), 2)

    async def test_active_recipient_gets_lead_without_duplicate_branch(self):
        self.script()
        strategies.reopen(self.out, "ST1", "a manual mechanism")
        a = branches.allocate(self.out, "b2")
        strategies.assign(self.out, a, preferred="ST1")
        await self.observe()
        self.assertFalse(strategies.steering(self.out))
        self.assertIn(EVIDENCE, lightbulb.instructions(self.out, a))
        self.assertFalse(lightbulb.instructions(self.out, 2))

    async def test_held_route_is_skipped(self):
        runner = self.script()
        with patch.object(subprojects, "holds", return_value=True):
            await self.observe()
        self.assertFalse(runner.calls)

    async def test_both_panel_modes_review_before_map_snapshot(self):
        for mode in ("REFRAME", "EXPAND"):
            with self.subTest(mode=mode):
                runner = self.script()
                with self.assertRaises(dp._SwitchStrategy):
                    await dp.run_strategist(self.state, mode, "", "", "", self.cfg, {})
                self.assertFalse(strategies.pending_round(self.out))
                self.assertTrue(runner.names()[0].startswith("private_chair_"))
                strategies._update(self.out, lambda st: st.pop("steering", None))

    async def test_plan_gate_also_applies_on_a_single_scheduled_branch(self):
        self.cfg["decomposition"]["hitl"] = {"mode": "hitl", "pause_after_map": False, "pause_after_plan": True}
        problem = Path(self.out, "problem.tex")
        problem.write_text("Test theorem")
        with agent_runner.use(agent_runner.Scripted({})), patch.object(
                dp, "run_decomposer", return_value={"steps": [{"id": "A"}]}):
            await dp._run_line(str(problem), "", self.out, self.cfg, "", {}, branch="b1")
        self.assertEqual(hitl.active_gate(self.out)["gate_id"], "plan:a2:r1")

    async def test_private_reply_does_not_rely_on_a_refuted_dependency(self):
        bank.add(self.out, "key_prover", "First lemma", 2, 1, 1, status="verified")
        def refute(_):
            bank.set_status(self.out, "L1", "refuted")
            return VERDICT
        self.script(private_lemma=refute)
        result = await private_review.consult(dict(working_dir=self.out, config=self.cfg, call_name="decomposer"),
                                              dict(statement=CLAIM, proof=EVIDENCE, depends=["L1"]))
        self.assertEqual(result["verdict"], "INSUFFICIENT")
        self.assertEqual(len(bank.load(self.out)), 1)

    async def test_no_duplicate_alert_while_approval_pending(self):
        self.cfg["decomposition"]["hitl"] = {"mode": "hitl"}
        runner = self.script()
        await self.observe()
        await self.observe()
        self.assertFalse(lightbulb.records(self.out))
        self.assertEqual(len(runner.calls), 2)
        self.assertEqual(len(board.read_all(self.out)), 1)

    async def test_optional_investigation_has_no_access_to_gap(self):
        runner = agent_runner.Scripted({"private_monitor": json.dumps(MATCH),
            "private_chair": ['{"action":"investigate"}', '{"action":"bookmark","reason":"review later"}'],
            "private_lemma": VERDICT})
        with agent_runner.use(runner):
            await self.observe()
        self.assertEqual(len(runner.calls), 4)
        self.assertNotIn("Private parity", runner.calls[2]["prompt"])
        self.assertEqual(next(iter(lightbulb.records(self.out).values()))["state"], "bookmark")

    def test_detailed_review_rejects_conflicts_and_open_dependencies(self):
        bank.add(self.out, "key_prover", CLAIM, 2, 1, 1)
        bank.add(self.out, "key_prover", "Consequence", 2, 1, 1, depends=["L1"])
        report = "Example: Lemma L1: VERIFIED\nLemma **L2**: VERIFIED"
        self.assertFalse(bank.apply_judgments(self.out, report, "a2r1p1"))
        self.assertFalse(bank.apply_judgments(self.out, report + "\nLemma L1: REFUTED\nLemma L1: VERIFIED", "a2r1p1"))
        self.assertEqual(bank.apply_judgments(self.out, report + "\nLemma [[bank:L1]]: VERIFIED", "a2r1p1"),
                         {"L1": "verified", "L2": "verified"})

    async def test_screen_cannot_certify_lemma_and_salvage_can(self):
        bank.add(self.out, "key_prover", CLAIM, 2, 1, 1)
        report = "> **Screening pass** rejected\\nLemma L1: VERIFIED".replace("\\n", "\n")
        self.assertFalse(bank.apply_judgments(self.out, report, "a2r1p1"))
        runner = self.script(private_extract=json.dumps({"evidence": {"L1": EVIDENCE}}))
        work = {"proof.md": "Unrelated failure.\n" + EVIDENCE}
        for _ in range(2):
            await private_review.salvage(self.state, self.cfg, None, documents=work)
        self.assertEqual(len(runner.calls), 2)
        self.assertEqual(bank.get(self.out, "L1")["status"], "verified")
        self.assertNotIn("Unrelated failure", runner.calls[-1]["prompt"])

    async def test_unsubstantiated_or_dependent_claim_stays_proposed(self):
        bank.add(self.out, "key_prover", CLAIM, 2, 1, 1, depends=["L99"])
        bank.add(self.out, "key_prover", "Other claim", 2, 1, 1)
        runner = self.script(private_extract=json.dumps({"evidence": {"L1": EVIDENCE, "L2": "invented"}}))
        await private_review.salvage(self.state, self.cfg, None, documents={"proof": EVIDENCE})
        self.assertEqual(len(runner.calls), 1)
        self.assertTrue(all(l["status"] == "proposed" for l in bank.load(self.out)))

    async def test_every_caller_can_suspend_and_resume_for_private_verification(self):
        self.cfg["decomposition"]["parallel"] = dict(lightbulb=False)
        for name in ("strategist_1_map", "strategist_chair", "decomposer_create", "key_prover",
                     "detail_prover", "single_prover", "regulator", "loose_prover", "proof_verify_structural"):
            with self.subTest(role=name):
                runner = agent_runner.Scripted({name: [REQUEST, "final"], "private_lemma": VERDICT})
                with agent_runner.use(runner):
                    answer = await agent_runner.call({"provider": "codex"}, "finish", self.out, self.cfg, call_name=name)
                self.assertEqual(answer, "final")
                self.assertIn("qed-verify", runner.calls[0]["prompt"])
                self.assertIn("VERIFIED", runner.calls[-1]["prompt"])
                self.assertNotIn("Private parity", runner.calls[-1]["prompt"])
        self.assertEqual(bank.get(self.out, "L1")["status"], "verified")

    async def test_safe_stop_after_verdict_replays_without_another_verifier(self):
        def stop(_):
            raise safe_stop.SafeStop()
        name = "strategist_1_ideate"
        first = agent_runner.Scripted({name: [REQUEST], "private_lemma": VERDICT})
        async def run(**kw):
            if kw["call_name"] == name and "VERIFIED" in kw["prompt"]:
                return stop(kw)
            return await first(**kw)
        kwargs = dict(agent_role_cfg={"provider": "codex"}, prompt="resume", working_dir=self.out,
                      config=self.cfg, call_name=name)
        with agent_runner.use(run), self.assertRaises(safe_stop.SafeStop):
            await agent_runner.call(**kwargs)
        second = agent_runner.Scripted({name: "final"})
        with agent_runner.use(second):
            self.assertEqual(await agent_runner.call(**kwargs), "final")
        self.assertEqual(second.names(), [name])
        self.assertIn("VERIFIED", second.calls[0]["prompt"])

    async def test_all_agents_can_challenge_an_unproved_claim(self):
        self.cfg["decomposition"]["lemma_bank"] = {"independent_verify": False}
        for name in ("strategist_1_map", "strategist_chair", "decomposer_create", "key_prover",
                     "detail_prover", "single_prover", "regulator", "loose_prover", "proof_verify_structural"):
            request = "@adversarial\n```qed-adversarial\n" + json.dumps(
                dict(statement=CLAIM, focus=name, resume="private note")) + "\n```"
            candidate = json.dumps(dict(outcome="CANDIDATE", evidence="A single edge", limitations="Check degree"))
            runner = agent_runner.Scripted({name: [request, "done"], "private_critic": candidate})
            with agent_runner.use(runner):
                answer = await agent_runner.call({}, "solve", self.out, self.cfg, call_name=name)
            self.assertEqual(answer, "done")
            self.assertIn("@adversarial", runner.calls[0]["prompt"])
            self.assertNotIn("@verifier", runner.calls[0]["prompt"])
            self.assertNotIn("private note", runner.calls[1]["prompt"])
            self.assertIn("A single edge", runner.calls[-1]["prompt"])
            self.assertIn("private note", runner.calls[-1]["prompt"])
        self.assertEqual(bank.load(self.out), [])

    async def test_adversarial_and_verification_share_a_safe_resume(self):
        ping = '```qed-adversarial\n{"statement":"Parity"}\n```'
        name = "decomposer_create"
        self.cfg["decomposition"]["parallel"] = dict(lightbulb=False)
        kwargs = dict(agent_role_cfg={}, prompt="repair", working_dir=self.out, config=self.cfg, call_name=name)
        first = agent_runner.Scripted({name: ping, "private_critic": VERDICT})
        async def stop(**kw):
            if kw["call_name"] == name and "INCONCLUSIVE" in kw["prompt"]:
                raise safe_stop.SafeStop()
            return await first(**kw)
        with agent_runner.use(stop), self.assertRaises(safe_stop.SafeStop):
            await agent_runner.call(**kwargs)
        self.assertEqual(bank.load(self.out), [])
        second = agent_runner.Scripted({name: [REQUEST, "finished"], "private_lemma": VERDICT})
        with agent_runner.use(second):
            self.assertEqual(await agent_runner.call(**kwargs), "finished")
        self.assertIn("INCONCLUSIVE", second.calls[0]["prompt"])
        self.assertIn("VERIFIED", second.calls[-1]["prompt"])
        self.assertFalse(any("critic" in n for n in second.names()))
        self.assertEqual(bank.get(self.out, "L1")["status"], "verified")

    async def test_revised_evidence_after_multiple_checks_survives_safe_stop(self):
        name = "strategist_chair"
        def challenge(focus):
            return "```qed-adversarial\n" + json.dumps(dict(statement=CLAIM, focus=focus)) + "\n```"
        revised = REQUEST.replace(EVIDENCE, "Revised argument")
        self.assertNotEqual(revised, REQUEST)
        gap = json.dumps(dict(outcome="GAP", evidence="Missing case", limitations="One case"))
        first = agent_runner.Scripted({
            name: [REQUEST, challenge("small cases"), revised, challenge("boundary"), revised],
            "private_lemma": [json.dumps(dict(verdict="INSUFFICIENT", reason="Missing case")), VERDICT],
            "private_critic": gap,
        })
        async def interrupt(**kw):
            if kw["call_name"] == name and first.names().count(name) == 5:
                raise safe_stop.SafeStop()
            return await first(**kw)
        args = dict(agent_role_cfg={}, prompt="review the route", working_dir=self.out,
                    config=self.cfg, call_name=name)
        with agent_runner.use(interrupt), self.assertRaises(safe_stop.SafeStop):
            await agent_runner.call(**args)
        self.assertEqual(sum(n.startswith("private_lemma") for n in first.names()), 2)
        self.assertEqual(sum(n.startswith("private_critic") for n in first.names()), 2)
        resumed = agent_runner.Scripted({name: "finished"})
        with agent_runner.use(resumed):
            self.assertEqual(await agent_runner.call(**args), "finished")
        self.assertEqual(resumed.names(), [name])
        for text in ("INSUFFICIENT", "VERIFIED", "boundary", "Revised argument", "@verifier", "@adversarial"):
            self.assertIn(text, resumed.calls[0]["prompt"])
        self.assertFalse(list(Path(self.out, "reviews", "requests").glob("*.json")))

    async def test_challenge_respects_live_opt_out_and_stays_off_board(self):
        from shared import model_runner
        request = '@adversarial\n```qed-adversarial\n{"statement":"Parity"}\n```'
        with patch.object(board, "post") as post:
            model_runner._ingest_board_from_call(self.out, "key_prover", request)
            post.assert_not_called()
        runner = agent_runner.Scripted({"key_prover": [request, "done"]})
        with patch.object(settings, "live", return_value={"review":{"adversarial":False}}), agent_runner.use(runner):
            await agent_runner.call({}, "solve", self.out, self.cfg, call_name="key_prover")
        self.assertNotIn("qed-adversarial", runner.calls[0]["prompt"])
        self.assertIn("qed-verify", runner.calls[0]["prompt"])
        self.assertIn("DISABLED", runner.calls[1]["prompt"])
