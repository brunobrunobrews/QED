"""Offline integration tests for tight-mode delegation."""
import asyncio
import json
import os
import shutil
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, patch

import yaml

import run_control
import server
from shared import safe_stop
from shared import board
import board_queue
import launch_guard
from modes.tight import branches
from modes.tight import chair_actions
from shared import family_chair
from shared import roles
from shared import settings
from modes.tight import prover as dp
from shared import model_runner
import projects
import refutation_review as review
from modes.tight import strategies
import subproject_manager as manager
from shared import subprojects as sp


class Delegation(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        # Isolate this scheduler test from separate private research calls.
        self.enterContext(patch("shared.knowledge.debrief", AsyncMock(return_value=None)))
        self.enterContext(patch("modes.tight.research.checkpoint", AsyncMock(return_value=None)))
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(patch.object(projects, "ROOT", tmp.name))
        self.cfg = {"prover": {"mode": "tight"}, "decomposition": {
            "strategist": {"enabled": True}, "parallel": {"branches": 3},
            "models": {"strategist": {"provider": "codex"}}}}
        self.root = projects.create("Parent theorem", cfg=self.cfg)
        self.path = Path(self.root)
        (self.path / "strategies").mkdir()
        self.plan = self.path / "decomposition/attempt_1/revision_1"
        self.plan.mkdir(parents=True)
        (self.plan / "decomposition.yaml").write_text(
            "steps:\n- id: STEP8\n  statement: Hard lemma\n"
            "- id: STEP9\n  inputs: [STEP8]\n- id: GOAL\n  inputs: [STEP9]\n")
        (self.plan / "proof_1").mkdir()
        (self.plan / "proof_1/key_steps.md").write_text("counterexample from attempt one")
        (self.path / "strategies/strategies.yaml").write_text(yaml.safe_dump({
            "strategies": [{"id": k, "name": k} for k in ("ST1", "ST2", "ST3")]}))
        sp.write(self.path / "strategies/status.json", {
            "assignments": {"1": "ST1", "2": "ST2"},
            "strategies": {"ST1": {"attempts": [1], "status": "blocked", "judgments": [
                {"verdict": "BLOCKED", "attempt": 1, "gap": "STEP8 unresolved", "level": 5,
                 "theorem_strength": True, "dependence": "DOMINANT", "other_gaps": "NONE",
                 "if_proved": "STEP8 supplies the exchange in STEP9, giving the GOAL by coloring."}]},
                "ST2": {"attempts": [2], "status": "active"}}})
        sp.write(self.path / "decomposition/branches.json", {
            "next": 4, "branches": {"b1": {"status": "running", "attempts": [1, 3]},
                                     "b2": {"status": "running", "attempts": [2]}}})
        self.payload = dict(strategy="ST1", step="STEP8", theorem="The missing lemma.",
                            context="Original failed exchange.", dependence="DOMINANT",
                            reduction="STEP8 makes the cycles even, so STEP9 colors them and yields GOAL.",
                            remaining_work="Alternate two colors on each even circuit.",
                            alternatives="The local splice leaves odd cycles in the saved example.")
        self.reply = "Only this lemma remains.\n```qed-subproject\n" + json.dumps(self.payload) + "\n```"
        self.start = Mock()
        self.live = {self.root}
        self.enterContext(patch.object(projects, "running", side_effect=lambda d: str(d) in self.live))
        self.enterContext(patch.object(projects, "pid", return_value=123))

    def propose(self):
        return sp.propose(self.root, self.cfg, "strategist", self.payload, direct=True)[0]

    def sync(self, action=None):
        manager.sync(self.root, self.start, request_id=sp.requests(self.root)[0]["id"], action=action)
        return sp.requests(self.root)[0]

    def result(self, row):
        sp.write(manager.child_path(row) / "subproject_result.json",
                 dict(request=row["id"], theorem=row["theorem"], proof="verified child proof"))
        self.sync()

    def pause_child(self, count=11, **settings):
        row = self.priority_child()
        path = manager.child_path(row)
        child = str(path)
        cfg = projects.config(child)
        cfg["decomposition"].update(settings)
        projects.save_config(child, cfg)
        (path / "strategies").mkdir(exist_ok=True)
        sp.write(path / "strategies/strategies.yaml",
                 {"strategies": [{"id": f"ST{i}"} for i in range(1, count+1)]})
        for i in range(1, 4):
            route = strategies.assign(child, i)
            strategies.mark(child, route["id"], "blocked")
        strategies.pause(child, 4, "every branch ran out of strategies")
        return child

    def test_old_budget_recovered_once_per_cursor(self):
        child = self.pause_child()
        self.start.reset_mock()
        row = self.sync()
        self.assertEqual(row["coverage_retry"], [3, 11])
        self.assertEqual(row["state"], "started")
        self.assertIn("8 first attempts", row["budget_message"])
        self.assertFalse(manager.needs_sync(self.root))
        self.sync()
        stamp = row["budget_seen"] + 10000000
        os.utime(strategies.pause_file(child), ns=(stamp, stamp))
        self.assertIn("remains paused", self.sync()["budget_message"])
        self.start.assert_called_once_with(child)
        self.assertTrue(sp.holds(self.root, "ST1"))

    async def test_exhaustion_reports_and_resumes_existing_parent_assignment(self):
        child = self.pause_child(3)
        self.live.add(child)
        self.assertFalse(manager.needs_sync(self.root))
        self.live.remove(child)
        self.assertTrue(manager.needs_sync(self.root))
        before = len(board.read_all(self.root))
        row = self.sync()
        self.sync()
        self.assertEqual(row["state"], "unproved")
        self.assertFalse(sp.holds(self.root, "ST1"))
        self.assertIn(row["budget_report"], sp.result_note(self.root))
        item = manager.snapshot(self.root, self.cfg)["items"][0]
        self.assertIn("## ST3", item["budget_evidence"])
        self.assertNotIn("## Options", item["budget_evidence"])
        messages = board.read_all(self.root)[before:]
        self.assertEqual(len(messages), 1)
        self.assertIn("strategist", messages[0]["to"])
        self.assertIn("3 of 3", messages[0]["text"])
        await sp.wait_for_priority(self.root, "b1")
        self.assertEqual(branches.current(self.root, "b1"), 2)
        self.assertEqual(strategies.statuses(self.root)["ST2"]["status"], "active")

    def test_old_budget_flag_does_not_block_untried_routes(self):
        self.pause_child(auto_plan_budget=False)
        self.start.reset_mock()
        self.assertEqual(self.sync()["state"], "started")
        self.start.assert_called_once()

    def test_paused_child_proof_takes_precedence(self):
        self.pause_child()
        self.result(sp.requests(self.root)[0])
        self.assertEqual(self.sync()["state"], "returned")

    async def test_hitl_budget_waits_until_explicit_stop(self):
        child = self.pause_child(hitl={"mode": "hitl"})
        self.start.reset_mock()
        row = self.sync()
        self.assertEqual(row["state"], "started")
        self.assertIn("Awaiting your decision", row["budget_message"])
        self.assertFalse(manager.needs_sync(self.root))
        self.start.assert_not_called()
        req = self.request(id=child, action="stop")
        self.assertEqual((await server.api_pause_action(req)).status_code, 200)
        self.assertEqual(self.sync()["state"], "stopped")
        self.assertEqual((await server.api_pause_action(req)).status_code, 409)

    def test_recovery_respects_stopped_parent_and_brake(self):
        child = self.pause_child()
        self.live.clear()
        self.start.reset_mock()
        self.sync()
        self.start.assert_not_called()
        self.live.add(self.root)
        manager.continued(self.root, 123)
        self.start.side_effect = RuntimeError("Quota brake")
        self.assertIn("Quota brake", self.sync()["budget_message"])
        self.assertFalse(manager.needs_sync(self.root))
        self.assertTrue(strategies.paused(child))
        self.start.assert_called_once_with(child)

    async def test_switch_parks_and_restores_exact_checkpoint(self):
        self.priority_child()
        req = self.request(branch="b1", strategy="ST1", attempt=2)
        self.assertEqual((await server.api_steer(req)).status_code, 409)
        self.sync("release")
        beat = dict(switch_run="live", live_strategy_controls=True, stage="proof search")
        with patch.object(projects, "heartbeat", return_value=beat):
            self.assertEqual((await server.api_steer(req)).status_code, 200)
            self.assertEqual((await server.api_steer(req)).status_code, 409)
        self.assertEqual(branches.current(self.root, "b1"), 2)
        self.assertTrue(strategies.apply_steering(self.root, "b1", self.cfg))
        self.assertFalse(strategies.apply_steering(self.root, "b1", self.cfg))
        self.assertEqual(strategies.assigned(self.root, 3), "ST1")
        self.assertEqual(strategies.statuses(self.root)["ST2"]["status"], "paused")
        self.assertEqual(strategies.assigned(self.root, 2), "ST2")
        strategies.steer(self.root, "b1", "ST2", 3)
        strategies.apply_steering(self.root, "b1", self.cfg)
        self.assertEqual(branches.current(self.root, "b1"), 2)
        self.assertEqual(strategies.statuses(self.root)["ST2"]["attempts"], [2])
        self.assertEqual(branches.allocate(self.root, "b1"), 4)
        self.assertEqual(branches.previous(self.root, 4), 2)

    def test_other_branch_cannot_take_reserved_strategy(self):
        strategies.steer(self.root, "b1", "ST3", 3)
        self.assertIsNone(strategies.assign(self.root, 4))
        self.assertTrue(strategies.apply_steering(self.root, "b1", self.cfg))
        self.assertEqual(strategies.assigned(self.root, 3), "ST3")
        self.assertEqual(strategies.statuses(self.root)["ST2"]["status"], "active")
        with self.assertRaises(ValueError):
            strategies.steer(self.root, "b1", "ST2", 3)

    async def test_switch_while_judging_does_not_spend_a_route(self):
        head = branches.allocate(self.root, "b2")
        self.assertEqual(manager.current_strategy(self.root, head), "ST2")
        state = dp.DecompositionState(self.root, "b2")
        state.attempt = head

        async def judge(*args):
            strategies.steer(self.root, "b2", "ST3", head)
            return {"verdict": "VIABLE"}

        with patch.object(dp, "route_brief", AsyncMock()), patch.object(dp, "run_strategy_judge", side_effect=judge):
            with self.assertRaises(dp._SwitchStrategy):
                await dp.strategy_for_attempt(state, "problem.tex", "", "", self.cfg, {})
        self.assertEqual(branches.current(self.root, "b2"), head)
        self.assertEqual(strategies.assigned(self.root, head), "ST3")
        self.assertEqual(strategies.statuses(self.root)["ST2"]["status"], "paused")

    def test_parent_retries_exhausted_child_only_after_slot_drains(self):
        child = self.pause_child(3)
        Path(child, "decomposition").mkdir(exist_ok=True)
        sp.write(Path(child, "decomposition/branches.json"), {
            "next": 5, "branches": {"b1": {"attempts": [1,2,3,4], "status": "exhausted"}}})
        row = self.sync()
        self.assertEqual(row["state"], "unproved")
        self.start.reset_mock()
        with patch.object(projects, "heartbeat", return_value={"active": [{"branch": "b1"}]}):
            manager.grant_child(self.root, row["id"], "ST1", 4, 0, self.start)
            self.assertEqual(self.sync()["state"], "queued")
            self.start.assert_not_called()
        self.assertEqual(self.sync()["state"], "started")
        self.start.assert_called_once_with(child)
        cfg = projects.config(child)
        self.assertIsNone(strategies.plan_budget(child, cfg)["limit"])
        self.assertTrue(strategies.apply_steering(child, "b1", cfg))
        self.assertEqual(strategies.assigned(child, 4), "ST1")
        self.assertEqual(strategies.statuses(child)["ST1"]["attempts"], [1, 4])
        self.live.add(child)
        with self.assertRaises(ValueError):
            manager.grant_child(self.root, row["id"], "ST1", 4, 2, self.start)
        self.assertIsNone(strategies.plan_budget(child, cfg)["limit"])
        self.assertEqual(self.start.call_count, 1)

    def test_crashed_child_does_not_release_parent_or_start_another_route(self):
        row = self.priority_child()
        child = manager.child_path(row)
        (child / "decomposition").mkdir(exist_ok=True)
        sp.write(child / "heartbeat.json", {"ended": "crashed: test", "ts": 1})
        self.assertEqual(projects.status(str(child)), "Stopped")
        self.assertIsNone(manager.outcome(self.root, dict(row, started=0)))
        with patch.object(projects, "heartbeat", return_value={"safe_stop": True, "switch_run": "parent"}):
            server._crash_stop(str(child), "test")
            self.assertTrue(safe_stop.requested(self.root, "parent"))
            self.assertTrue(sp.holds(self.root, "ST1"))

    @staticmethod
    def chair_reply(action="switch", target="ST3"):
        return "```qed-strategy\n" + json.dumps(dict(
            branch="b2", action=action, target=target, reason="This duplicates the first attempt.")) + "\n```"

    async def test_chair_board_switches_only_requested_branch(self):
        with patch.object(model_runner, "run_model", AsyncMock(return_value=self.chair_reply())) as call:
            await server._run_board_chat(self.root, "strategist", 1, "Switch b2 to ST3", pid=123)
        self.assertIn("qed-strategy", call.await_args.args[1])
        self.assertTrue(await chair_actions.checkpoint(self.root, "b2", self.cfg))
        self.assertEqual(branches.current(self.root, "b1"), 3)
        self.assertEqual(strategies.statuses(self.root)["ST2"]["status"], "paused")
        self.assertEqual(strategies.assigned(self.root, 4), "ST3")

    async def test_chair_auto_switch_applies_without_human(self):
        self.cfg["decomposition"]["hitl"] = {"mode": "auto"}
        projects.save_config(self.root, self.cfg)
        snapshot = chair_actions.portfolio(self.root, self.cfg)
        chair_actions.autonomous(self.root, self.cfg, snapshot, self.chair_reply())
        self.assertFalse(strategies.steering(self.root)["b2"]["chair"]["pending"])
        self.assertTrue(await chair_actions.checkpoint(self.root, "b2", self.cfg))
        self.assertEqual(strategies.statuses(self.root)["ST2"]["status"], "paused")
        self.assertEqual(strategies.assigned(self.root, 4), "ST3")
        self.assertFalse(strategies.steering(self.root))

    async def test_chair_hitl_abandon_needs_current_human_decision(self):
        self.cfg["decomposition"]["hitl"] = {"mode": "hitl"}
        projects.save_config(self.root, self.cfg)
        snapshot = chair_actions.portfolio(self.root, self.cfg)
        chair_actions.autonomous(self.root, self.cfg, snapshot, self.chair_reply("abandon"))
        request = strategies.steering(self.root)["b2"]["chair"]
        self.assertTrue(request["pending"])
        self.assertFalse(strategies.apply_steering(self.root, "b2", self.cfg))
        self.assertEqual(branches.current(self.root, "b2"), 2)
        req = self.request(branch="b2", decision=request["id"], approve=False)
        self.assertEqual((await server.api_chair_decision(req)).status_code, 200)
        self.assertFalse(strategies.steering(self.root))
        chair_actions.autonomous(self.root, self.cfg, snapshot, self.chair_reply("abandon"))
        self.assertEqual((await server.api_chair_decision(req)).status_code, 409)
        token = strategies.steering(self.root)["b2"]["chair"]["id"]
        req = self.request(branch="b2", decision=token, approve=True)
        self.assertEqual((await server.api_chair_decision(req)).status_code, 200)
        self.assertTrue(await chair_actions.checkpoint(self.root, "b2", self.cfg))
        self.assertEqual(strategies.statuses(self.root)["ST2"]["status"], "abandoned")
        self.assertEqual(strategies.assigned(self.root, 4), "ST3")
        self.assertFalse(sp.holds(self.root, "ST2"))

    async def test_chair_pending_stop_does_not_apply_or_lose_decision(self):
        snapshot = chair_actions.portfolio(self.root, self.cfg)
        chair_actions.propose(self.root, self.cfg, snapshot, self.chair_reply("abandon", ""))
        with patch.dict(model_runner._HB, dir=self.root, switch_run="live"):
            settings.publish(self.root, "live", 3, 3, {"mode": "hitl"})
            self.assertFalse(strategies.apply_steering(self.root, "b2", self.cfg))
            safe_stop.request(self.root, "live")
            with self.assertRaises(safe_stop.SafeStop):
                await chair_actions.checkpoint(self.root, "b2", self.cfg)
        decision = strategies.steering(self.root)["b2"]["chair"]
        self.assertTrue(decision["pending"])
        chair_actions.decide(self.root, "b2", decision["id"], True)
        self.assertTrue(await chair_actions.checkpoint(self.root, "b2", self.cfg))
        self.assertEqual(strategies.statuses(self.root)["ST2"]["status"], "abandoned")
        self.assertIsNone(strategies.assigned(self.root, 4))

    async def test_chair_rejects_stale_reserved_and_non_chair_actions(self):
        snap = chair_actions.portfolio(self.root, self.cfg)
        self.propose()
        self.sync()
        self.assertNotIn("b1", chair_actions.portfolio(self.root, self.cfg))
        with self.assertRaises(ValueError):
            chair_actions.propose(self.root, self.cfg, snap, self.chair_reply(target="ST1"), operator=True)
        with patch.object(model_runner, "run_model", AsyncMock(return_value=self.chair_reply())):
            await server._run_board_chat(self.root, "strategist_1", 1, "Switch b2 to ST3", pid=123)
        self.assertFalse(strategies.steering(self.root))
        branches.allocate(self.root, "b2")
        with self.assertRaises(ValueError):
            chair_actions.propose(self.root, self.cfg, snap, self.chair_reply())

    def test_authority_and_scope(self):
        for actor in ["strategist_1", "decomposer", "key_prover", "detail_prover", "strategy_judge"]:
            with self.assertRaises(ValueError):
                sp.propose(self.root, self.cfg, actor, self.payload)
        for changes in [dict(strategy="ST2"), dict(strategy="ST3"), dict(step="STEP7"),
                        dict(strategy=""), dict(theorem="Parent theorem")]:
            with self.assertRaises(ValueError):
                sp.propose(self.root, self.cfg, "strategist", self.payload | changes)
        self.cfg["prover"]["mode"] = "loose"
        with self.assertRaises(ValueError):
            self.propose()
        self.assertFalse(sp.requests(self.root))

    def change_judgment(self, **changes):
        path = self.path / "strategies/status.json"
        status = sp.read_object(path)
        status["strategies"]["ST1"]["judgments"][-1].update(changes)
        sp.write(path, status)

    def test_judge_records_dominant_reduction_separately_from_difficulty(self):
        report = """VERDICT: BLOCKED
**Exact gap:** STEP8 is missing.
**Theorem-strength:** yes - sufficient for the result.
**Strategy dependence:** DOMINANT
**If proved:** STEP8 ensures STEP9 and the GOAL follows by coloring.
**Other major gaps:** NONE
**Gap level:** 5
**Reopen if:** A parity invariant becomes available.
"""
        strategies.record_judgment(self.root, "ST2", 2, strategies.parse_judgment(report))
        strategies.mark(self.root, "ST2", "blocked")
        stat = strategies.statuses(self.root)["ST2"]
        self.assertEqual(sp.delegable_step(stat), "STEP8")
        for fields in [dict(dependence="PARTIAL"), dict(dependence="UNCLEAR"),
                       dict(dependence=""), dict(theorem_strength=False), dict(level=6),
                       dict(other_gaps=None), dict(other_gaps="Need another existence theorem"),
                       dict(if_proved="STEP2 implies GOAL")]:
            self.change_judgment(**fields)
            with self.assertRaisesRegex(ValueError, "nearly finish"):
                self.propose()
            self.change_judgment(dependence="DOMINANT", theorem_strength=True, level=5,
                                 other_gaps="NONE", if_proved="STEP8 yields GOAL")

    async def test_partial_blocker_moves_on_without_chair_or_approval(self):
        self.change_judgment(dependence="PARTIAL", other_gaps="Independent STEP9 unresolved",
                             reopen_if="A new parity lemma becomes available.")
        self.cfg["decomposition"]["hitl"] = {"mode": "hitl"}
        self.assertEqual(manager.snapshot(self.root, self.cfg)["targets"], [])
        with patch.object(model_runner, "run_model", AsyncMock()) as chat:
            await server._run_board_chat(self.root, "strategist", 1, "/subproject ST1 STEP8")
            chat.assert_not_awaited()
        strategies.mark(self.root, "ST1", "active")
        state = dp.DecompositionState(self.root, "b1")
        state.attempt = 3
        with patch.dict(os.environ, QED_HARNESS="1"), patch.object(
                model_runner, "run_model_for_agent", AsyncMock()) as call:
            await asyncio.wait_for(dp.strategy_for_attempt(state, "problem.tex", "", "", self.cfg, {}), 4)
            call.assert_not_awaited()
        self.assertFalse(sp.requests(self.root))
        self.assertEqual(strategies.assigned(self.root, 3), "ST3")
        self.assertEqual(strategies.statuses(self.root)["ST1"]["status"], "blocked")
        strategies.reopen(self.root, "ST1", "New parity lemma")
        self.assertEqual(strategies.statuses(self.root)["ST1"]["status"], "untried")

    def test_chair_must_justify_and_step_must_feed_goal(self):
        for change in (dict(dependence="PARTIAL"), dict(remaining_work=""), dict(alternatives="none"),
                       dict(reduction="STEP7 would prove GOAL")):
            with self.assertRaisesRegex(ValueError, "Orchestrator must"):
                sp.propose(self.root, self.cfg, "strategist", self.payload | change, direct=True)
        (self.plan / "decomposition.yaml").write_text("steps:\n- id: STEP8\n- id: GOAL\n  inputs: []\n")
        with self.assertRaisesRegex(ValueError, "dependency"):
            self.propose()
        (self.plan / "decomposition.yaml").write_text(
            "steps:\n- id: STEP8\n  inputs: [GOAL]\n- id: GOAL\n  inputs: [STEP8]\n")
        with self.assertRaisesRegex(ValueError, "dependency"):
            self.propose()
        self.assertFalse(sp.requests(self.root))

    def test_approval_cannot_override_a_new_independent_gap(self):
        self.cfg["decomposition"]["hitl"] = {"mode": "hitl"}
        row = self.propose()
        self.assertEqual(row["justification"]["reduction"], self.payload["reduction"])
        self.change_judgment(other_gaps="STEP9 is unresolved")
        self.assertEqual(self.sync("approve")["state"], "failed")
        self.start.assert_not_called()

    def test_legacy_proposals_release_but_active_children_can_return(self):
        row = self.propose()
        del row["justification"]
        sp.save(self.root, row)
        self.assertEqual(self.sync()["state"], "declined")
        self.start.assert_not_called()
        self.assertFalse(sp.holds(self.root, "ST1"))
        new = self.propose()
        manager.sync(self.root, self.start, request_id=new["id"], action="approve")
        active = sp.requests(self.root)[-1]
        active.pop("justification")
        sp.save(self.root, active)
        self.change_judgment(dependence="")
        sp.validate_launch(self.root, active)
        self.result(active)
        self.assertEqual(sp.requests(self.root)[-1]["state"], "returned")

    def request(self, **kw):
        req = AsyncMock()
        req.json.return_value = {"id": self.root, **kw}
        return req

    async def test_stopped_asks_wait_for_start_in_order(self):
        self.live.clear()
        with patch.object(model_runner, "run_model", AsyncMock(return_value="ok")) as call:
            for role in ("decomposer", "key_prover", "strategist_2", "loose_prover"):
                resp = await server.api_board_ask(self.request(text="Check this proof", to=[role], reply_to=7))
                self.assertEqual(json.loads(resp.body)["mode"], "queued")
            await asyncio.sleep(0)
            call.assert_not_called()
            self.assertFalse(board.read_all(self.root))
            first = board_queue.pending(self.root)[0]
            for code in (200, 409):
                self.assertEqual((await server.api_cancel_ask(self.request(key=first["key"]))).status_code, code)
            with patch.object(server, "_start_run", side_effect=RuntimeError("failed")):
                result = await server.api_start(self.request())
                self.assertEqual(result.status_code, 409)
                self.assertEqual(json.loads(result.body)["error"], "failed")
            self.assertEqual(len(board_queue.pending(self.root)), 3)
            def spawn(*args, **kwargs):
                self.assertTrue(kwargs["board_gate"])
                self.live.add(self.root)
                return Mock(pid=123)
            with patch.object(server, "start_pipeline", side_effect=spawn) as start, patch.dict(server._PROCS, {}):
                await server.api_start(self.request())
                await server.api_start(self.request())
                await asyncio.sleep(0)
                start.assert_called_once()
            self.assertFalse(board_queue.pending(self.root))
            self.assertEqual(call.await_count, 3, board.read_all(self.root))
            self.assertEqual([m["to"][0] for m in board.read_all(self.root) if m["from"] == "human"],
                             ["key_prover", "strategist_2", "key_prover"])
            self.assertEqual(board.read_all(self.root)[0]["reply_to"], 7)

    async def test_stopped_chair_plain_request_is_auto_on_continue(self):
        self.live.clear()
        msg = "You can now spawn subprojects. Return to ST1 and spawn a subproject to attempt to prove STEP8"
        with patch.object(model_runner, "run_model", AsyncMock(return_value=self.reply)) as call:
            response = await server.api_board_ask(self.request(text=msg, to=["chair"]))
            self.assertEqual(json.loads(response.body)["mode"], "queued")
            self.assertFalse(sp.requests(self.root))
            call.assert_not_called()
            self.live.add(self.root)
            await asyncio.gather(*(server._dispatch_queued_asks(self.root, 123) for _ in range(2)))
            call.assert_awaited_once()
        self.assertEqual(sp.requests(self.root)[0]["state"], "queued", board.read_all(self.root))
        self.assertNotIn("approval", board.read_all(self.root)[-1]["text"])
        self.assertEqual(self.sync()["state"], "started")
        self.assertEqual(strategies.assigned(self.root, 2), "ST2")

    async def test_hitl_at_submission_survives_auto_switch(self):
        self.live.clear()
        self.cfg["decomposition"]["hitl"] = {"mode": "hitl"}
        projects.save_config(self.root, self.cfg)
        await server.api_board_post(self.request(text="@chair /subproject ST1 STEP8"))
        self.cfg["decomposition"]["hitl"]["mode"] = "auto"
        projects.save_config(self.root, self.cfg)
        self.live.add(self.root)
        with patch.object(model_runner, "run_model", AsyncMock(return_value=self.reply)):
            await server._dispatch_queued_asks(self.root, 123)
        self.assertEqual(self.sync()["state"], "pending")
        self.start.assert_not_called()

    async def test_stop_during_chair_reply_waits_for_explicit_continue(self):
        def stop(*args, **kwargs):
            self.live.clear()
            return self.reply
        with patch.object(model_runner, "run_model", AsyncMock(side_effect=stop)):
            await server._run_board_chat(self.root, "strategist", 1, "/subproject ST1 STEP8", pid=123)
        row = self.sync()
        self.assertEqual(row["state"], "deferred")
        self.assertFalse(manager.needs_sync(self.root))
        row["created"] -= 86400
        sp.save(self.root, row)
        self.live.add(self.root)
        self.assertEqual(self.sync()["state"], "deferred")
        with self.assertRaises(ValueError):
            self.sync("approve")
        manager.continued(self.root, 124)
        self.assertEqual(self.sync()["state"], "deferred")
        manager.continued(self.root, 123)
        self.assertEqual(self.sync()["state"], "started")
        self.start.assert_called_once()

    def priority_child(self):
        self.cfg["decomposition"]["parallel"]["branches"] = 1
        projects.save_config(self.root, self.cfg)
        sp.write(self.path / "decomposition/branches.json", {
            "next": 3, "branches": {"b1": {"attempts": [1, 2], "status": "stopped"}}})
        self.propose()
        row = self.sync()
        self.live.clear()
        self.assertEqual(projects.status(self.root), "Stopped")
        self.assertTrue(manager.snapshot(self.root, self.cfg)["items"][0]["can_prioritize"])
        manager.prioritize_return(self.root, row["id"])
        self.live.add(self.root)
        return sp.requests(self.root)[0]

    async def test_waiting_only_when_every_slot_is_occupied_and_no_calls(self):
        self.priority_child()
        beat = dict(switch_run="live", stage="proof search", active=[])
        with patch.object(projects, "heartbeat", return_value=beat):
            self.assertEqual(projects.status(self.root), "Waiting")
            beat["active"] = [{"branch": "b1"}]
            self.assertEqual(projects.status(self.root), "Running")
            beat["active"] = []
            self.cfg["decomposition"]["parallel"]["branches"] = 2
            projects.save_config(self.root, self.cfg)
            self.assertEqual(projects.status(self.root), "Running")
            self.cfg["decomposition"]["parallel"]["branches"] = 1
            projects.save_config(self.root, self.cfg)
            self.sync("release")
            self.assertEqual(projects.status(self.root), "Running")

    async def test_priority_wait_proof_assigns_original_strategy_exactly_once(self):
        row = self.priority_child()
        with patch.dict(model_runner._HB, dir=self.root, switch_run="live"):
            task = asyncio.create_task(sp.wait_for_priority(self.root, "b1"))
            await asyncio.sleep(0)
            self.assertFalse(task.done())
            self.assertEqual(branches.current(self.root, "b1"), 2)
            self.result(row)
            await asyncio.wait_for(task, 3)
            await sp.wait_for_priority(self.root, "b1")
        self.assertEqual(branches.attempts_of(self.root, "b1"), [1, 2, 3])
        self.assertEqual(strategies.assigned(self.root, 2), "ST2")
        self.assertEqual(strategies.assigned(self.root, 3), "ST1")
        self.assertEqual(strategies.statuses(self.root)["ST2"]["status"], "untried")
        self.assertEqual(sp.requests(self.root)[0]["state"], "reopened")
        self.assertIn(row["id"] + "-proof.md", strategies.statuses(self.root)["ST1"]["note"])

    async def test_priority_without_valid_proof_keeps_interrupted_assignment(self):
        row = self.priority_child()
        sp.write(manager.child_path(row) / "subproject_result.json",
                 dict(request=row["id"], theorem="A different claim", proof="wrong"))
        self.sync()
        with patch.dict(model_runner._HB, dir=self.root, switch_run="live"):
            await sp.wait_for_priority(self.root, "b1")
        self.assertEqual(branches.current(self.root, "b1"), 2)
        self.assertEqual(strategies.statuses(self.root)["ST2"]["status"], "active")
        self.assertEqual(sp.requests(self.root)[0]["state"], "unproved")

    async def test_historical_child_owns_its_slot_until_return(self):
        # ST2 has already taken b1 when an operator delegates the older ST1.
        with patch.dict(model_runner._HB, dir=self.root, switch_run="live"), patch.object(
                projects, "heartbeat", return_value={"switch_run": "live"}):
            async with sp.branch_slot(self.root, "b1"):
                self.propose()
                self.assertTrue(self.sync()["waiting_slot"])
                self.start.assert_not_called()
                self.assertTrue(sp.busy(self.root, "b1", "live"))
                self.assertFalse(sp.busy(self.root, "b1", "previous"))
            self.assertFalse(sp.busy(self.root, "b1", "live"))
            row = self.sync()
            self.assertEqual(row["state"], "started")
            self.start.assert_called_once()
            self.assertEqual(strategies.assigned(self.root, 2), "ST2")

            async def dispatch(branch):
                async with sp.branch_slot(self.root, branch):
                    return branch

            blocked = asyncio.create_task(dispatch("b1"))
            await asyncio.sleep(0)
            self.assertFalse(blocked.done())
            self.assertEqual(await asyncio.wait_for(dispatch("b2"), 1), "b2")
            self.assertFalse(blocked.done())
            self.result(row)
            self.assertEqual(await asyncio.wait_for(blocked, 3), "b1")
            self.assertEqual(strategies.assigned(self.root, 2), "ST2")

    async def test_one_slot_continue_blocks_even_before_child_launch(self):
        self.cfg["decomposition"]["parallel"]["branches"] = 1
        projects.save_config(self.root, self.cfg)
        self.live.clear()
        self.propose()
        self.assertEqual(self.sync()["state"], "deferred")
        self.live.add(self.root)
        manager.continued(self.root, 123)
        with patch.dict(model_runner._HB, dir=self.root, switch_run="live"):
            async def dispatch():
                async with sp.branch_slot(self.root, "b1"):
                    self.fail("Parent used the only slot")
            task = asyncio.create_task(dispatch())
            await asyncio.sleep(0)
            self.assertFalse(task.done())
            self.assertEqual(self.sync()["state"], "started")
            safe_stop.request(self.root, "live")
            with self.assertRaises(safe_stop.SafeStop):
                await asyncio.wait_for(task, 3)

    async def test_child_and_parent_cannot_exceed_slot_budget(self):
        row = self.propose()
        row.update(slot="b2")
        sp.save(self.root, row)
        self.assertEqual(self.sync()["state"], "started")
        req = self.request(quick={"branches": 1})
        self.assertEqual((await server.api_update_config(req)).status_code, 409)
        req = self.request(id=str(manager.child_path(row)), quick={"branches": 2})
        self.assertEqual((await server.api_update_config(req)).status_code, 409)

    async def test_approved_child_waits_until_active_agent_finishes(self):
        self.cfg["decomposition"]["hitl"] = {"mode": "hitl"}
        projects.save_config(self.root, self.cfg)
        self.propose()
        with patch.object(projects, "heartbeat", return_value={"active": [{"branch": "b1"}]}):
            self.assertTrue(self.sync("approve")["waiting_slot"])
            self.assertEqual(self.sync()["state"], "queued")
            self.start.assert_not_called()
        self.assertEqual(self.sync()["state"], "started")
        self.start.assert_called_once()

    async def test_nested_children_inherit_every_strategist_on_one_branch(self):
        from shared import strategist_panel
        seats = [dict(provider="codex", model=f"model-{i}", reasoning_effort="high")
                 for i in range(1, 6)]
        self.cfg["decomposition"]["strategist"].update(count=5, models=seats)
        projects.save_config(self.root, self.cfg)
        self.make_tree()
        for child in self.paths[1:]:
            cfg = projects.config(child)
            self.assertEqual(projects.quick(cfg)["branches"], 1)
            self.assertEqual(settings.strategist(cfg)["count"], 5)
            keys = ("provider", "model", "reasoning_effort")
            self.assertEqual([{k: roles.seat(cfg, i)[k] for k in keys} for i in range(1, 6)], seats)
            async def complete_panel(out, **kwargs):
                strategist_panel.save_synthesis(out, "MAP", "map_a1", "strategies: [{id: ST1}]",
                                                 strategist_panel.draft_path(out, "map_a1"), {})

            with patch.object(strategist_panel, "run_panel", side_effect=complete_panel) as panel, patch.object(
                    dp, "route_brief", AsyncMock()), patch.object(model_runner, "run_model_for_agent", AsyncMock()) as solo:
                await dp.run_strategist(dp.DecompositionState(child), "MAP", "problem.tex", "", "", cfg, {})
                panel.assert_awaited_once()
                self.assertEqual(panel.await_args.kwargs["count"], 5)
                solo.assert_not_awaited()

    async def test_family_chair_funds_nested_delegation_before_human_approval(self):
        self.propose()
        child = manager.child_path(self.sync())
        for folder in ("strategies", "decomposition"):
            shutil.copytree(self.path / folder, child / folder)
        cfg = projects.config(str(child))
        self.cfg["decomposition"]["hitl"] = dict(mode="hitl")
        projects.save_config(self.root, self.cfg)
        proposal = self.payload | {"theorem": "A strictly smaller lemma"}
        with self.assertRaisesRegex(ValueError, "Family Orchestrator"):
            sp.propose(str(child), cfg, "strategist", proposal)
        responses = [dict(action="decline", reason="The parent has a cheaper alternative"),
                     dict(action="authorize", reason="All alternatives failed", stop_if="The odd case fails")]
        with patch.object(family_chair.private_review, "ask", AsyncMock(side_effect=responses)) as ask:
            with self.assertRaisesRegex(ValueError, "cheaper alternative"):
                await family_chair.delegate(str(child), cfg, None, proposal)
            self.assertFalse(sp.requests(child))
            row, created = await family_chair.delegate(str(child), cfg, None, proposal)
            self.assertTrue(created)
            self.assertEqual(row["state"], "pending")
            self.assertEqual(row["funding"]["root"], self.path.name)
            self.assertEqual(row["funding"]["stop_if"], "The odd case fails")
            self.assertFalse((await family_chair.delegate(str(child), cfg, None, proposal))[1])
            self.assertEqual(ask.await_count, 2)

    async def test_family_withdrawal_requires_same_run_and_stopped_child(self):
        self.propose()
        row = self.sync()
        child = manager.child_path(row)
        (child / "research").mkdir(exist_ok=True)
        sp.write(child / "research/withdrawal.json", dict(request=row["id"], run="child-run",
                 root=self.path.name, reason="Alternative route works"))
        safe_stop.request(child, "child-run")
        beat = dict(ended="stopped", switch_run="different-run", ts=100)
        sp.write(child / "heartbeat.json", beat)
        self.assertIsNone(manager.outcome(self.root, row))
        beat["switch_run"] = "child-run"
        sp.write(child / "heartbeat.json", beat)
        self.live.add(str(child))
        self.assertIsNone(manager.outcome(self.root, row))
        self.live.remove(str(child))
        self.assertIsNone(projects.heartbeat(str(child))["switch_run"])
        sp.write(child / ".ui_pid", dict(started=101, pid=202))
        self.assertIsNone(manager.outcome(self.root, row))
        sp.write(child / ".ui_pid", dict(started=99, pid=201))
        self.assertEqual(self.sync()["state"], "unproved")
        self.assertIn("Alternative route works", board.read_all(self.root)[-1]["text"])
        self.assertEqual(strategies.statuses(self.root)["ST1"]["status"], "blocked")
        self.assertFalse(sp.holds(self.root, "ST1"))

    def test_explicit_solo_is_preserved(self):
        self.cfg["decomposition"]["strategist"]["count"] = 1
        child = manager.create_child(self.root, self.cfg, self.propose())
        self.assertEqual(settings.strategist(projects.config(str(child)))["count"], 1)

    def test_cancel_deferred_request(self):
        self.propose()
        self.live.clear()
        self.assertEqual(self.sync()["state"], "deferred")
        self.sync("decline")
        manager.continued(self.root, 123)
        self.assertFalse(sp.holds(self.root, "ST1"))
        self.assertEqual(self.sync()["state"], "declined")

    def test_approval_while_stopped_cannot_start_child(self):
        self.cfg["decomposition"]["hitl"] = {"mode": "hitl"}
        projects.save_config(self.root, self.cfg)
        self.propose()
        self.live.clear()
        self.assertEqual(self.sync("approve")["state"], "deferred")
        self.start.assert_not_called()
        self.live.add(self.root)
        manager.continued(self.root, 123)
        self.assertEqual(self.sync()["state"], "started")
        self.start.assert_called_once()

    def test_deferred_auto_rechecks_hitl_at_continue(self):
        self.propose()
        self.live.clear()
        self.assertEqual(self.sync()["state"], "deferred")
        self.cfg["decomposition"]["hitl"] = {"mode": "hitl"}
        projects.save_config(self.root, self.cfg)
        self.live.add(self.root)
        manager.continued(self.root, 123)
        self.assertEqual(self.sync()["state"], "pending")
        self.start.assert_not_called()

    async def test_stopped_dock_and_failed_run_cannot_auto_override(self):
        self.live.clear()
        with patch.object(server, "_start_run") as start, patch.object(projects, "status", return_value="No proof"):
            for text in ("@chair return to ST1 and spawn a subproject for STEP8", "@strategist continue"):
                response = await server.api_board_post(self.request(text=text))
                self.assertEqual(json.loads(response.body)["mode"], "queued")
            self.assertEqual(len(board_queue.pending(self.root)), 2)
            start.assert_not_called()

    def test_discussion_does_not_authorize_auto_launch(self):
        for text in ("Should we spawn a subproject for ST1?", "Do not spawn a subproject for ST1",
                     "If needed, spawn a subproject for ST1", "Discuss a subproject for ST1"):
            self.assertEqual(sp.delegation_target(self.root, text), (("ST1", "STEP8"), False))
        self.assertEqual(sp.delegation_target(self.root, "Please spawn a subproject for ST1 STEP3"),
                         (("ST1", "STEP3"), True))

    async def test_historical_board_request(self):
        self.assertEqual(manager.snapshot(self.root, self.cfg)["targets"], ["ST1 STEP8"])
        with patch.object(model_runner, "run_model", AsyncMock(return_value=self.reply)) as call:
            await server._run_board_chat(self.root, "key_prover", 1, "/subproject ST1 STEP8")
            call.assert_not_called()
            await server._run_board_chat(self.root, "strategist", 2, "/subproject ST1 STEP8")
            self.assertIn("counterexample from attempt one", call.await_args.args[1])
        self.assertTrue(sp.requests(self.root), board.read_all(self.root))
        row = self.sync()
        self.assertEqual(row["state"], "started")
        self.result(row)
        self.sync("reopen")
        self.assertEqual(strategies.assigned(self.root, 2), "ST2")
        self.assertEqual(strategies.assign(self.root, 3, preferred="ST3")["id"], "ST1")

    async def test_only_origin_waits_and_resumes(self):
        with patch.dict(os.environ, QED_HARNESS="1"), patch.object(
                model_runner, "run_model_for_agent", AsyncMock(return_value=self.reply)) as call:
            await dp.review_blocker(self.root, "ST1", 1, self.cfg, {}, None)
            await dp.review_blocker(self.root, "ST1", 1, self.cfg, {}, None)
            call.assert_awaited_once()
        row = sp.requests(self.root)[0]
        task = asyncio.create_task(sp.await_result(self.root, "ST1", 1, 3))
        await asyncio.sleep(0)
        self.assertFalse(task.done())
        self.assertEqual(sp.requests(self.root)[0]["resume"], 3)
        self.assertFalse(await sp.await_result(self.root, "ST2", 2, 4))
        self.assertEqual(strategies.assign(self.root, 4, preferred="ST3")["id"], "ST3")
        strategies.reopen(self.root, "ST1", "premature reframe")
        self.assertEqual(strategies.statuses(self.root)["ST1"]["status"], "blocked")
        with patch.object(projects, "running", return_value=True):
            self.sync()
            self.sync()
        child = manager.child_path(row)
        self.start.assert_called_once_with(str(child))
        self.assertTrue(sp.enabled(child, projects.config(str(child))))
        self.assertEqual(settings.strategist(projects.config(str(child)))["count"], 3)
        self.assertIn("counterexample", sp.read(child / "human_help/brief_files/parent-context.md"))
        rows = manager.indent([{"id": str(child)}, {"id": self.root}])
        self.assertEqual(rows[1]["parent"], self.root)
        self.result(row)
        self.assertTrue(await asyncio.wait_for(task, 3))
        self.assertEqual(strategies.assigned(self.root, 3), "ST1")
        self.assertEqual(strategies.assigned(self.root, 2), "ST2")
        self.assertIn("-proof.md", sp.result_note(self.root))
        self.assertFalse((self.path / "proof.md").exists())

    async def test_strategy_loop_waits_across_restart_and_decline(self):
        strategies.mark(self.root, "ST1", "active")
        self.cfg["decomposition"]["hitl"] = {"mode": "hitl"}
        state = dp.DecompositionState(self.root, "b1")
        state.attempt = 3

        async def choose():
            return await dp.strategy_for_attempt(state, "problem.tex", "", "", self.cfg, {})

        with patch.dict(os.environ, QED_HARNESS="1"), patch.object(
                model_runner, "run_model_for_agent", AsyncMock(return_value=self.reply)) as call:
            task = asyncio.create_task(choose())
            # First use opens the per-project SQLite database off the event loop.
            async def wait_for_request():
                while not task.done() and not sp.requests(self.root):
                    await asyncio.sleep(0.01)

            await asyncio.wait_for(wait_for_request(), 3)
            self.assertEqual(sp.requests(self.root)[0]["state"], "pending")
            self.assertIsNone(strategies.assigned(self.root, 3))
            self.assertFalse(dp._STRATEGY_LOCK.locked())
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
            resumed = asyncio.create_task(choose())
            await asyncio.sleep(0)
            self.assertFalse(resumed.done())
            self.sync("decline")
            self.assertIn("ST3", await asyncio.wait_for(resumed, 3))
            call.assert_awaited_once()
        self.start.assert_not_called()
        self.assertEqual(strategies.assigned(self.root, 2), "ST2")

    async def test_board_chair_cannot_substitute_another_step(self):
        with patch.object(model_runner, "run_model", AsyncMock(return_value=self.reply.replace("STEP8", "STEP3"))):
            await server._run_board_chat(self.root, "strategist", 1, "/subproject ST1 STEP8")
        self.assertFalse(sp.requests(self.root))
        self.assertIn("different strategy or step", board.read_all(self.root)[-1]["text"])

    def test_hitl_is_sticky_and_decline_is_respected(self):
        self.cfg["decomposition"]["hitl"] = {"mode": "hitl", "pause_after_map": False}
        self.assertEqual(self.propose()["state"], "pending")
        self.cfg["decomposition"]["hitl"]["mode"] = "auto"
        self.assertEqual(self.sync()["state"], "pending")
        self.sync("decline")
        self.assertEqual(self.propose()["state"], "pending")
        self.start.assert_not_called()

    def test_live_hitl_switch_and_stale_approval(self):
        self.propose()
        self.cfg["decomposition"]["hitl"] = {"mode": "hitl"}
        projects.save_config(self.root, self.cfg)
        self.assertEqual(self.sync()["state"], "pending")
        strategies.mark(self.root, "ST1", "failed")
        self.assertEqual(self.sync("approve")["state"], "failed")
        self.start.assert_not_called()

    def test_approved_once_and_wrong_result_rejected(self):
        self.cfg["decomposition"]["hitl"] = {"mode": "hitl"}
        self.propose()
        row = self.sync("approve")
        with self.assertRaises(ValueError):
            self.sync("approve")
        self.start.assert_called_once()
        sp.write(manager.child_path(row) / "subproject_result.json",
                 dict(request=row["id"], theorem="different statement", proof="proof"))
        self.assertEqual(self.sync()["state"], "unproved")
        self.assertFalse(sp.holds(self.root, "ST1"))

    def test_release_or_launch_failure_unblocks(self):
        row = self.propose()
        self.assertEqual(self.propose()["id"], row["id"])
        self.sync()
        self.sync("release")
        self.assertFalse(sp.holds(self.root, "ST1"))
        self.assertFalse(sp.result_note(self.root))

    def test_start_error(self):
        self.propose()
        self.start.side_effect = RuntimeError("launch error")
        self.assertEqual(self.sync()["state"], "failed")
        self.assertFalse(sp.holds(self.root, "ST1"))

    def make_tree(self):
        self.propose()
        child = manager.child_path(self.sync())
        for folder in ("strategies", "decomposition"):
            shutil.copytree(self.path / folder, child / folder)
        cfg = projects.config(str(child))
        with self.assertRaisesRegex(ValueError, "ancestor"):
            sp.propose(str(child), cfg, "strategist", self.payload | {"theorem": "Parent theorem"})
        second, _ = sp.propose(str(child), cfg, "strategist",
                               self.payload | {"theorem": "A strictly smaller lemma"}, direct=True,
                               funding=dict(root=self.path.name, request=sp.origin(child)["request"],
                                            attempt=1, revision=1, reason="Reduction", stop_if="Failed test"))
        self.live.add(str(child))
        manager.sync(str(child), self.start)
        grandchild = manager.child_path(second)
        self.assertEqual(self.start.call_count, 2)
        self.assertEqual(manager.snapshot(str(child), cfg)["parent"], self.root)
        self.assertEqual(manager.snapshot(str(child), cfg)["items"][0]["child"], str(grandchild))
        self.paths = [self.root, str(child), str(grandchild)]
        self.ids = dict(zip(self.paths, [201, 202, 203]))
        self.active = set(self.paths)
        self.beats = {d: dict(safe_stop=True, abort_safe_stop=True, switch_run=str(n))
                      for d, n in self.ids.items()}
        self.enterContext(patch.object(projects, "running", side_effect=lambda d: str(d) in self.active))
        self.enterContext(patch.object(projects, "pid", side_effect=self.ids.get))
        self.enterContext(patch.object(projects, "heartbeat", side_effect=lambda d, **kw: self.beats[str(d)]))
        self.enterContext(patch.object(projects, "_alive", side_effect=lambda n: any(
            self.ids[d] == n for d in self.active)))
        self.kill = self.enterContext(patch.object(projects, "kill", side_effect=lambda d, **kw: self.active.remove(d)))
        return self.paths

    async def stop(self, d, mode="immediate", abort=None):
        req = AsyncMock()
        req.json.return_value = dict(id=d, pid=self.ids[d], mode=mode, run=str(self.ids[d]), token=abort)
        response = await (server.api_abort_safe_stop(req) if abort else server.api_stop(req))
        return json.loads(response.body)

    def obstruction(self, child, report=True):
        row = sp.requests(self.root)[0]
        if report:
            model_runner._ingest_board_from_call(child, "key_prover_a1_r1_p1",
                "```board-post\nto: @strategist\ntype: info\nrefs: parent-refutation\n"
                "The required inequality is false. See the witness in key_steps.md.\n```")
        return row["id"], dict(request=row["id"], strategy="ST1", step="STEP8", verdict="REFUTED",
                               evidence="The witness meets every condition but violates the inequality.",
                               dependency="The required bound is necessary for the only allowed extension.")

    def chair_stop(self, child, pid, run):
        return run_control.stop_tree(child, dict(pid=pid, run=run), "safe", chair=True)

    async def test_child_chair_reports_refutation_and_only_retires_origin(self):
        root, child, grand = self.make_tree()
        rid, decision = self.obstruction(child)
        self.assertIn("parent-refutation", board.agent_instructions(child, "key_prover"))
        ask = AsyncMock(return_value=json.dumps(decision))
        await asyncio.gather(*(review.review(root, rid, ask, self.chair_stop) for _ in range(2)))
        ask.assert_awaited_once()
        self.assertIn("counterexample from attempt one", ask.await_args.args[1])
        self.assertFalse(safe_stop.requested(root, "201"))
        self.assertTrue(safe_stop.requested(child, "202"))
        self.assertTrue(safe_stop.requested(grand, "203"))
        self.assertEqual(self.sync()["state"], "started")
        self.active.remove(child)
        self.assertEqual(self.sync()["state"], "started")
        self.active.remove(grand)
        self.assertEqual(self.sync()["state"], "refuted")
        self.assertFalse(sp.holds(root, "ST1"))
        self.assertEqual(strategies.statuses(root)["ST1"]["status"], "failed")
        self.assertEqual(strategies.assigned(root, 2), "ST2")
        self.assertIn("refutation.md", sp.result_note(root))
        self.assertFalse((self.path / "subprojects" / (rid + "-proof.md")).exists())
        self.assertIn("strategist", board.read_all(root)[-1]["to"])
        self.assertIn(decision["dependency"], board.read_all(root)[-1]["text"])
        self.assertEqual(self.sync()["state"], "refuted")

    async def test_discussion_and_failed_counterexamples_do_not_abort(self):
        root, child, grand = self.make_tree()
        rid, decision = self.obstruction(child, report=False)
        ask = AsyncMock(return_value=json.dumps(decision | {"verdict": "CONTINUE"}))
        board.post(child, "strategist_1", "This example cannot refute STEP8.", to=["strategist"])
        board.post(child, "human", "Stop", refs=[sp.REPORT_REF], to=["strategist"])
        await review.review(root, rid, ask, self.chair_stop)
        ask.assert_not_awaited()
        self.obstruction(child)
        await review.review(root, rid, ask, self.chair_stop)
        self.obstruction(child)
        await review.review(root, rid, ask, self.chair_stop)
        ask.assert_awaited_once()
        self.assertFalse(safe_stop.requested(child, "202"))
        self.assertEqual(self.sync()["state"], "started")
        for response in ("REFUTED", "{}", json.dumps(decision | {"strategy": "ST2"}),
                         json.dumps(decision | {"request": "other"}), json.dumps(decision | {"dependency": ""})):
            self.assertIsNone(review._decision(sp.requests(root)[0], response))

    async def test_live_chair_uses_configured_effort_and_never_restarts_parent(self):
        root, child, grand = self.make_tree()
        self.active.remove(root)
        rid, decision = self.obstruction(child)
        cfg = projects.config(child)
        cfg["decomposition"]["models"]["strategist"] = {
            "provider": "codex", "model": "gpt-6.3-astra", "reasoning_effort": "xhigh"}
        projects.save_config(child, cfg)
        with patch.object(model_runner, "run_model", AsyncMock(return_value=json.dumps(decision))) as call:
            await server._review_obstruction(root, rid)
            call.assert_awaited_once()
            self.assertEqual(call.await_args.args[3]["codex"]["reasoning_effort"], "xhigh")
        self.assertFalse(server._PENDING_BOARD_CHATS.get(child))
        self.assertIn("strategist", board.read_all(root)[-1]["to"])
        self.assertTrue(safe_stop.requested(child, "202"))
        self.assertNotIn(root, self.active)

    async def test_release_during_chair_review_cannot_detach_a_live_child(self):
        root, child, grand = self.make_tree()
        rid, decision = self.obstruction(child)
        async def release(*args):
            with self.assertRaisesRegex(ValueError, "Stop the child"):
                self.sync("release")
            return json.dumps(decision)
        await review.review(root, rid, release, self.chair_stop)
        self.assertEqual(self.sync()["state"], "started")
        self.assertTrue(safe_stop.requested(child, "202"))

    async def test_abort_review_stop_or_newer_evidence_cannot_retire_strategy(self):
        root, child, grand = self.make_tree()
        rid, decision = self.obstruction(child)
        ask = AsyncMock(return_value=json.dumps(decision))
        await review.review(root, rid, ask, self.chair_stop)
        token = safe_stop.pending_id(child, "202")
        self.assertTrue(safe_stop.abort_tree(child, "202", token, {child:"202", grand:"203"}))
        self.assertNotIn("refutation", self.sync())
        self.assertEqual(strategies.statuses(root)["ST1"]["status"], "blocked")
        model_runner._ingest_board_from_call(child, "structural_verifier_a1",
            "```board-post\nto: @chair\nrefs: parent-refutation\nSecond independent witness.\n```")
        await review.review(root, rid, ask, self.chair_stop)
        self.assertEqual(ask.await_count, 2)
        self.active.difference_update((child, grand))
        strategies.mark(root, "ST1", "active")
        self.assertEqual(self.sync()["state"], "unproved")
        self.assertEqual(strategies.statuses(root)["ST1"]["status"], "active")

    async def test_verified_result_during_review_wins(self):
        root, child, grand = self.make_tree()
        rid, decision = self.obstruction(child)
        async def prove(*args):
            self.result(sp.requests(root)[0])
            return json.dumps(decision)
        await review.review(root, rid, prove, self.chair_stop)
        self.assertEqual(self.sync()["state"], "returned")
        self.assertFalse(safe_stop.requested(child, "202"))

    async def test_wrap_stop_broadcasts_once_and_aborts_as_a_tree(self):
        root, child, grandchild = self.make_tree()
        self.assertTrue((await self.stop(root, "safe_now"))["pending"])
        self.assertTrue((await self.stop(root, "safe_now"))["pending"])
        for d in self.paths:
            self.assertTrue(safe_stop.stop_state(d, str(self.ids[d]))["wrap_up"])
            notices = [m for m in board.read_all(d) if (m.get("context") or {}).get("wrap_up")]
            self.assertEqual(len(notices), 1)
            self.assertEqual(notices[0]["to"], ["all"])
            self.assertNotIn(notices[0], board.messages_for(d, "strategist"))
        token = safe_stop.pending_id(root, "201")
        self.assertIsNone(safe_stop.pending_id(child,"202"))
        self.assertTrue((await self.stop(root, abort=token))["ok"])
        self.assertFalse(any(safe_stop.requested(d,str(self.ids[d])) for d in self.paths))
        for d in self.paths:
            messages = [m for m in board.read_all(d) if (m.get("context") or {}).get("wrap_up")]
            self.assertEqual([m["text"].splitlines()[0] for m in messages], ["WRAP_UP", "CONTINUE"])
            self.assertEqual(messages[-1]["to"], ["all"])
            self.assertNotIn(messages[-1], board.messages_for(d, "strategist"))
        self.kill.assert_not_called()

    async def test_quota_brake_one_model_stops_tree_including_other_models(self):
        import quota_brakes as brakes
        root, child, grandchild = self.make_tree()
        self.beats[child]["active"] = [{"provider": "codex", "model": "gpt-test"}]
        self.beats[grandchild]["active"] = [{"provider": "claude", "model": "other"}]
        self.cfg["usage_limit"] = {"weekly_brakes": {"codex/gpt-test": 40}}
        projects.save_config(root, self.cfg)
        data = {"codex/gpt-test": {"remaining": 41}, "claude/other": {"remaining": 0}}
        self.enterContext(patch.object(brakes, "readings", return_value=data))
        self.enterContext(patch.object(projects, "all_dirs", return_value=self.paths))
        await server._check_brakes()
        self.assertFalse(any(safe_stop.requested(d, str(self.ids[d])) for d in self.paths))
        data["codex/gpt-test"]["remaining"] = 40
        await server._check_brakes()
        await server._check_brakes()
        self.assertTrue(all(safe_stop.requested(d, str(self.ids[d])) for d in self.paths))
        self.kill.assert_not_called()
        self.assertEqual(sum("Quota brake triggered" in r["text"] for r in board.read_all(root)), 1)
        for d in self.paths:
            state = safe_stop.stop_state(d,str(self.ids[d]))
            self.assertTrue(state["brake"] and state["wrap_up"])
            self.assertFalse(state["token"])
            self.assertEqual(sum("Safe Stop Now" in m["text"] and "all" in m["to"]
                                 for m in board.read_all(d)), 1)
        self.assertIn("40%", brakes.reason(grandchild))
        self.assertEqual((await server.api_start(self.request())).status_code, 409)

    async def test_weekly_brake_reaches_active_child_of_idle_parent(self):
        import quota_brakes as brakes
        root, child, grandchild = self.make_tree()
        self.active = {child}
        self.beats[child]["active"] = [{"provider": "codex", "model": "gpt-test"}]
        self.enterContext(patch.object(projects, "all_dirs", return_value=self.paths))
        self.enterContext(patch.object(brakes, "readings", return_value={"codex/gpt-test": {"remaining": 39}}))
        response = await server.api_update_config(self.request(quick={"weekly_brakes": {"codex/gpt-test": 40}}))
        self.assertEqual(response.status_code, 200)
        await server._check_brakes()
        self.assertTrue(safe_stop.requested(child, "202"))
        self.assertFalse(safe_stop.direct_request(child, "202"))
        self.assertEqual(sp.requests(root)[0]["state"], "started")
        self.assertFalse(safe_stop.requested(root, "201"))
        self.assertFalse(safe_stop.requested(grandchild, "203"))
        self.assertIn("39%", brakes.reason(root))
        self.assertEqual((await server.api_update_config(self.request(
            quick={"weekly_brakes": {}}))).status_code, 200)
        self.assertIsNone(brakes.reason(child))

    async def test_nested_immediate_stop(self):
        root, child, grandchild = self.make_tree()
        rows = manager.indent([{"id": d} for d in reversed(self.paths)])
        self.assertEqual([r["id"] for r in rows], self.paths)
        self.assertEqual([r["depth"] for r in rows], [0, 1, 2])
        self.assertEqual(manager.stop_info(root)["stop_children"], 2)
        self.assertTrue((await self.stop(root))["ok"])
        self.assertFalse(self.active)
        self.assertEqual(self.kill.call_count, 3)
        self.assertTrue(sp.holds(root, "ST1"))
        self.assertTrue(sp.holds(child, "ST1"))
        self.assertFalse(manager.needs_sync(root))

    async def test_manual_child_stop_returns_to_same_branch_and_notifies_chair(self):
        root, child, grandchild = self.make_tree()
        task = asyncio.create_task(sp.await_result(root, "ST1", 1, 3))
        await asyncio.sleep(0)
        self.assertEqual(manager.stop_info(child)["stop_parent"]["branch"], "b1")
        self.assertTrue((await self.stop(child))["ok"])
        self.assertEqual(self.active, {root})
        self.assertTrue(await asyncio.wait_for(task, 3))
        self.assertEqual(strategies.assigned(root, 3), "ST1")
        self.assertEqual(strategies.assigned(root, 2), "ST2")
        self.assertNotIn("-proof.md", sp.result_note(root))
        self.assertIn("stopped by the operator", sp.result_note(root))
        self.assertIn("strategist", board.read_all(root)[-1]["to"])
        self.assertIn("operator stopped", board.read_all(root)[-1]["text"])
        self.assertTrue(sp.holds(child, "ST1"))

    async def test_safe_child_stop_waits_for_exit(self):
        root, child, grandchild = self.make_tree()
        self.assertTrue((await self.stop(child, "safe"))["pending"])
        self.assertTrue(safe_stop.requested(grandchild, "203"))
        self.assertFalse(safe_stop.requested(root, "201"))
        self.assertFalse(manager.needs_sync(root))
        self.active.remove(child)
        self.assertTrue(manager.needs_sync(root))
        self.assertEqual(self.sync()["state"], "stopped")
        self.assertTrue(sp.holds(child, "ST1"))
        self.assertFalse(manager.needs_sync(root))
        self.kill.assert_not_called()

    async def test_abort_tree_and_decline_partial_abort(self):
        root, child, grandchild = self.make_tree()
        self.assertTrue((await self.stop(child, "safe"))["pending"])
        token = safe_stop.pending_id(child, "202")
        self.assertIsNone(safe_stop.pending_id(grandchild, "203"))
        self.assertTrue((await self.stop(child, abort=token))["ok"])
        self.assertFalse(safe_stop.requested(grandchild, "203"))
        self.assertFalse(safe_stop.requested(child, "202"))
        self.assertTrue(sp.holds(root, "ST1"))
        self.assertTrue((await self.stop(root, "safe"))["pending"])
        token = safe_stop.pending_id(root, "201")
        self.assertTrue(safe_stop.commit(grandchild, "203", token))
        self.assertIn("error", await self.stop(root, abort=token))
        for d in self.paths:
            self.assertTrue(safe_stop.requested(d, str(self.ids[d])))
        self.active.clear()
        self.assertFalse(manager.needs_sync(root))
        self.assertFalse(manager.needs_sync(child))

    async def test_preflight_rejects_unsupported_descendant(self):
        root, child, grandchild = self.make_tree()
        self.beats[grandchild] = {}
        self.assertIn("error", await self.stop(root, "safe"))
        self.assertFalse(any(Path(d, ".qed-stop").exists() for d in self.paths))
        self.kill.assert_not_called()

    async def test_live_child_cannot_be_released_or_restarted_independently(self):
        root, child, grandchild = self.make_tree()
        with self.assertRaisesRegex(ValueError, "Stop the child"):
            self.sync("release")
        self.assertTrue((await self.stop(root))["ok"])
        self.assertFalse(self.active)
        self.sync("release")
        self.assertTrue(manager.launch_blocker(child))
        self.assertTrue(manager.launch_blocker(grandchild))

    async def test_parent_takes_over_pending_child_stop(self):
        root, child, grandchild = self.make_tree()
        await self.stop(child, "safe")
        stale = safe_stop.pending_id(child, "202")
        self.assertTrue(stale)
        await self.stop(root, "safe")
        group = safe_stop.pending_id(root, "201")
        self.assertTrue(group)
        self.assertNotEqual(stale, group)
        self.assertIsNone(manager.stop_info(child, self.beats[child])["pending_stop"])
        self.assertTrue(manager.stop_info(child, self.beats[child])["inherited_stop"])
        self.assertFalse(manager.stop_info(root, self.beats[root])["inherited_stop"])
        self.assertIn("error", await self.stop(child, abort=stale))
        self.assertIn("error", await self.stop(child, abort=group))
        self.assertIn("error", await self.stop(grandchild, abort=group))
        self.assertIn("error", await self.stop(child, "safe"))
        self.assertFalse(safe_stop.direct_request(child, "202"))
        for d in self.paths:
            self.assertTrue(safe_stop.requested(d, str(self.ids[d])))
        self.assertTrue((await self.stop(root, abort=group))["ok"])
        self.assertFalse(any(Path(d, ".qed-stop").exists() for d in self.paths))

    async def test_committed_child_makes_parent_stop_irreversible(self):
        root, child, grandchild = self.make_tree()
        await self.stop(child, "safe")
        old = safe_stop.pending_id(child, "202")
        self.assertTrue(safe_stop.commit(grandchild, "203", old))
        await self.stop(root, "safe")
        self.assertIsNone(safe_stop.pending_id(root, "201"))
        self.assertIsNone(safe_stop.pending_id(child, "202"))
        self.assertIn("error", await self.stop(child, abort=old))
        self.active.clear()
        self.assertFalse(manager.needs_sync(root))
        self.assertFalse(manager.needs_sync(child))

    async def test_immediate_parent_supersedes_manual_child_stop(self):
        root, child, grandchild = self.make_tree()
        await self.stop(child, "safe")
        await self.stop(root)
        self.assertFalse(self.active)
        self.assertFalse(manager.needs_sync(root))
        self.assertTrue(sp.holds(root, "ST1"))

    async def test_continue_only_the_same_safe_stop_group(self):
        root, child, grand = self.make_tree()
        await self.stop(root, "safe")
        for d in self.paths:
            Path(d, "decomposition").mkdir(exist_ok=True)
            run = str(self.ids[d])
            sp.write(Path(d, "heartbeat.json"), dict(switch_run=run, ts=1, ended="stopped"))
            self.beats[d] = dict(ended="stopped")
            self.active.remove(d)
        self.assertEqual(manager.stopped_together(root), [child, grand])
        with patch.object(server, "_continue_project") as launch:
            response = await server.api_start(self.request())
            self.assertEqual(response.status_code, 200, response.body)
            self.assertEqual([call.args[0] for call in launch.call_args_list], self.paths)
        for d in self.paths:
            path = Path(d, ".qed-stop-state")
            state = sp.read_object(path)
            state.pop("group")
            state["token"] = None
            sp.write(path, state)
        self.assertEqual(manager.stopped_together(root), [child, grand])
        sp.write(Path(grand, "heartbeat.json"), dict(switch_run="another", ts=1, ended="stopped"))
        self.assertEqual(manager.stopped_together(root), [child])
        Path(child, ".qed-stop").unlink()
        self.assertEqual(manager.stopped_together(root), [])

    async def test_private_stop_preserves_family_and_child_semantics(self):
        root, child, grand = self.make_tree()
        control = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(safe_stop, "_control_base", return_value=Path(control)))
        runs = {p: safe_stop.launch_id() for p in self.paths}
        for p, run in runs.items():
            self.beats[p]["switch_run"] = run
            sp.write(Path(p, "heartbeat.json"), dict(switch_run=run, ts=1))
        before = sp.requests(root)
        import run_control
        run_control.stop_tree(child, dict(run=runs[child]), "safe")
        self.assertEqual(before, sp.requests(root))
        self.assertFalse(manager.needs_sync(root))
        self.active.remove(child)
        self.assertEqual(manager.outcome(root, before[0]), "manual stop")
        self.active.add(child)
        token = safe_stop.pending_id(child, runs[child])
        self.assertTrue(safe_stop.abort_tree(child, runs[child], token, runs))
        run_control.stop_tree(root, dict(run=runs[root]), "safe")
        self.assertTrue(safe_stop.pending_tree(root, runs[root], runs))
        self.assertIsNone(safe_stop.pending_id(child, runs[child]))
        for p, run in runs.items():
            self.assertFalse(list(Path(p).glob(".qed-stop*")))
            self.assertTrue(safe_stop.commit(p, run, safe_stop.stop_state(p, run)["token"]))
            sp.write(Path(p, "heartbeat.json"), dict(switch_run=run, ts=1, ended="stopped"))
            Path(p, "decomposition").mkdir(exist_ok=True)
            self.beats[p] = dict(ended="stopped")
            self.active.remove(p)
        self.assertFalse(manager.needs_sync(root))
        self.assertEqual(manager.stopped_together(root), [child, grand])

    async def test_no_early_restart_while_ancestor_drains(self):
        root, child, grandchild = self.make_tree()
        await self.stop(root, "safe")
        self.active.remove(child)
        self.active.remove(grandchild)
        for d in (child, grandchild):
            self.beats[d] = {}
        req = AsyncMock()
        req.json.return_value = dict(id=grandchild, action="approve", option={"kind": "scratch"})
        with patch.object(server, "_start_run") as start, patch.object(server, "prepare_resume") as rewind:
            for action in (server.api_start, server.api_gate_action, server.api_resume):
                self.assertEqual((await action(req)).status_code, 409)
            start.assert_not_called()
            rewind.assert_not_called()
            self.active.clear()
            self.beats[root] = {}
            self.assertEqual((await server.api_start(req)).status_code, 409)
            self.active.add(child)
            self.assertEqual((await server.api_start(req)).status_code, 409)
            start.assert_not_called()
            self.active.add(root)
            self.assertEqual((await server.api_start(req)).status_code, 200)
            start.assert_called_once_with(grandchild)

    def restore_after_other_route(self):
        row = self.priority_child()
        manager.mark_direct_stop(str(manager.child_path(row)))
        self.live.clear()
        path = self.path / "strategies/status.json"
        status = sp.read_object(path)
        status["strategies"]["ST2"]["status"] = "blocked"
        sp.write(path, status)
        self.assertEqual(branches.allocate(self.root, "b1"), 3)
        self.assertEqual(self.sync("restore")["restore_to"], 3)
        self.assertNotIn("restore_to", self.sync("decline"))
        self.sync("restore")
        self.live.add(self.root)
        manager.continued(self.root, 123)
        return self.sync()

    async def test_restored_child_returns_to_empty_cursor_after_other_route(self):
        row = self.restore_after_other_route()
        self.assertEqual(row["state"], "started")
        self.assertIsNone(strategies.assigned(self.root, 3))
        self.result(row)
        self.assertTrue(await sp.await_result(self.root, "ST2", 2, 3))
        self.assertFalse(await sp.await_result(self.root, "ST2", 2, 3))
        self.assertEqual(strategies.assigned(self.root, 3), "ST1")
        self.assertEqual(strategies.statuses(self.root)["ST2"]["status"], "blocked")
        self.assertIn(row["id"] + "-proof.md", sp.result_note(self.root))

    async def test_restored_child_cannot_take_moved_cursor(self):
        row = self.restore_after_other_route()
        branches.allocate(self.root, "b1")
        self.result(row)
        self.assertFalse(await sp.await_result(self.root, "ST2", 2, 3))
        self.assertIsNone(strategies.assigned(self.root, 3))

    async def test_restored_child_rechecks_original_plan(self):
        row = self.restore_after_other_route()
        self.result(row)
        (self.plan / "proof_1/key_steps.md").write_text("changed evidence")
        self.assertFalse(await sp.await_result(self.root, "ST2", 2, 3))
        self.assertIsNone(strategies.assigned(self.root, 3))
        self.assertEqual(sp.requests(self.root)[0]["state"], "unproved")

    async def test_resume_saved_child_requires_parent_reservation(self):
        row = self.priority_child()
        child = str(manager.child_path(row))
        manager.mark_direct_stop(child)
        self.live.clear()
        self.assertTrue(manager.stop_info(child)["launch_blocked"])
        self.assertTrue(manager.snapshot(self.root, self.cfg)["items"][0]["can_restore"])
        self.start.reset_mock()
        self.assertEqual(self.sync("restore")["state"], "deferred")
        self.start.assert_not_called()
        self.assertEqual(self.sync("decline")["state"], "stopped")
        self.sync("restore")
        self.live.add(self.root)
        manager.continued(self.root, 123)
        self.assertEqual(self.sync()["state"], "started")
        self.start.assert_called_once_with(child)
        self.assertEqual(manager.parent_chain(child)[0][3], "b1")
        self.assertEqual(strategies.assigned(self.root, 2), "ST2")
        branches.set_status(self.root, "b1", "done")
        self.assertTrue(manager.launch_blocker(child))

    async def test_parent_lost_stops_entire_descendant_tree(self):
        root, child, grand = self.make_tree()
        self.assertEqual(manager.stop_info(grand)["stop_tree"]["id"], root)
        self.active.remove(root)
        server._stop_orphan(child)
        self.assertTrue(safe_stop.requested(child, "202"))
        self.assertTrue(safe_stop.requested(grand, "203"))
        self.assertEqual(sp.requests(root)[0]["state"], "started")

    async def test_guard_checks_each_ancestor_pid_and_slot(self):
        root, child, grand = self.make_tree()
        chain = manager.parent_chain(grand)
        for path, pid, _, _ in chain:
            sp.write(Path(path, ".ui_pid"), {"pid": pid})
        with patch.object(launch_guard, "alive", return_value=True):
            self.assertTrue(launch_guard.attached(chain))
            sp.write(Path(root, ".ui_pid"), {"pid": 999})
            self.assertFalse(launch_guard.attached(chain))
            sp.write(Path(root, ".ui_pid"), {"pid": self.ids[root]})
            branches.set_status(root, "b1", "done")
            self.assertFalse(launch_guard.attached(chain))

    async def test_board_posts_and_replies_precede_provider_startup(self):
        self.live.clear()
        for data in (dict(text="@key_prover Try parity"), dict(to=["teacher"], text="Use item A",
                   force_board=True, type="answer", reply_to=7), dict(to=["all"], text="Team note")):
            response = await server.api_board_post(self.request(**data))
            self.assertEqual(json.loads(response.body)["mode"], "queued")
        self.assertFalse(board.read_all(self.root))
        def start(token):
            self.live.add(self.root)
            return 123
        pid, token = board_queue.launch(self.root, start)
        event = asyncio.Event()
        async def reply(*args, **kw):
            await event.wait()
            return "Understood"
        with patch.object(server, "_board_agent", side_effect=reply) as call:
            task = asyncio.create_task(server._finish_launch(self.root, pid, token, []))
            await asyncio.sleep(0)
            self.assertTrue(board_queue.starting(self.root))
            self.assertEqual(len(board.read_all(self.root)), 1)
            await server.api_board_ask(self.request(text="Check", to=["cartographer"]))
            self.assertEqual(len(board_queue.pending(self.root)), 4)
            event.set()
            await task
            self.assertEqual(call.await_count, 2)
        self.assertFalse(board_queue.pending(self.root))
        launch_guard.wait_for_board(self.root, token)
        human = [m for m in board.read_all(self.root) if m["from"] == "human"]
        self.assertEqual([m["to"][0] for m in human], ["key_prover", "teacher", "all", "cartographer"])
        self.assertEqual(human[1]["reply_to"], 7)

    async def test_gate_fails_closed_and_retries_without_duplicate_question(self):
        self.live.clear()
        await server.api_board_ask(self.request(text="Check", to=["teacher"]))
        def start(token):
            self.live.add(self.root)
            return 123
        pid, key = board_queue.launch(self.root, start)
        with patch.object(server, "_board_agent", side_effect=RuntimeError("offline")):
            await server._finish_launch(self.root, pid, key, [])
        with self.assertRaises(RuntimeError):
            launch_guard.wait_for_board(self.root, key)
        self.assertEqual(len(board_queue.pending(self.root)), 1)
        self.live.clear()
        pid, key = board_queue.launch(self.root, start)
        with patch.object(server, "_board_agent", return_value="received"):
            await server._finish_launch(self.root, pid, key, [])
        launch_guard.wait_for_board(self.root, key)
        self.assertEqual(len([m for m in board.read_all(self.root) if m["from"] == "human"]), 1)
        self.assertFalse(board_queue.pending(self.root))

    async def test_reset_and_delete_cannot_orphan_live_grandchild(self):
        root, child, grandchild = self.make_tree()
        self.active = {grandchild}
        req = AsyncMock()
        req.json.return_value = dict(id=root, option={"kind": "scratch"}, start=False,
                                     confirmed=True, name=projects.name(root), external=False)
        self.assertEqual((await server.api_resume(req)).status_code, 409)
        self.assertEqual((await server.api_delete_project(req)).status_code, 409)
        self.assertTrue(self.plan.exists())
        self.assertEqual(list(manager.descendants(root)), [child, grandchild])

    def test_corrupt_result_releases_waiter_without_proof(self):
        self.propose()
        child = manager.child_path(self.sync())
        (child / "subproject_result.json").write_text("{broken")
        self.assertEqual(self.sync()["state"], "unproved")
        self.assertFalse(sp.holds(self.root, "ST1"))
        self.assertFalse(sp.result_note(self.root))

    def test_bad_child_link_cannot_break_project_list(self):
        self.propose()
        child = manager.child_path(self.sync())
        (child / "subproject_origin.json").write_text("[]")
        rows = manager.indent([{"id": self.root}, {"id": str(child)}])
        self.assertEqual([r["depth"] for r in rows], [0, 0])
        self.assertFalse(sp.enabled(child, self.cfg))
        self.assertFalse(manager.snapshot(str(child), self.cfg).get("parent"))
        self.assertEqual(self.sync()["state"], "unproved")

    def test_late_proof_after_parent_changes_is_ignored(self):
        self.propose()
        row = self.sync()
        (self.path / "problem.tex").write_text("Different parent")
        self.result(row)
        self.assertEqual(self.sync()["state"], "unproved")
        self.assertFalse(sp.result_note(self.root))

    async def test_rewinding_a_checkpoint_retires_old_handoffs(self):
        self.propose()
        row = self.sync()
        self.result(row)
        self.assertTrue(sp.result_note(self.root))
        req = AsyncMock()
        self.live.clear()
        req.json.return_value = dict(id=self.root, option={"kind": "redo_attempt", "attempt": 1}, start=False)
        self.assertEqual((await server.api_resume(req)).status_code, 200)
        self.assertFalse(sp.result_note(self.root))
        self.assertFalse(list(manager.descendants(self.root)))
        self.assertTrue(manager.child_path(row).is_dir())
        with self.assertRaises(ValueError):
            self.sync("reopen")

    def test_redo_child_removes_old_result(self):
        from process_manager import prepare_resume
        self.propose()
        row = self.sync()
        child = manager.child_path(row)
        sp.write(child / "subproject_result.json", dict(request=row["id"], theorem=row["theorem"], proof="old"))
        prepare_resume(str(child), {"kind": "scratch"})
        self.assertFalse((child / "subproject_result.json").exists())
        self.assertEqual(self.sync()["state"], "started")

    async def test_lost_return_file_cannot_count_as_a_proof(self):
        self.propose()
        row = self.sync()
        self.result(row)
        (self.path / "subprojects" / (row["id"] + "-proof.md")).unlink()
        self.assertFalse(manager.snapshot(self.root, self.cfg)["items"][0]["can_revisit"])
        self.assertFalse(await sp.await_result(self.root, "ST1", 1, 3))
        self.assertIsNone(strategies.assigned(self.root, 3))
        self.assertEqual(sp.requests(self.root)[0]["state"], "unproved")

    def test_late_revisit_cannot_replace_newer_attempt(self):
        self.propose()
        row = self.sync()
        self.result(row)
        strategies.reopen(self.root, "ST1", "new idea")
        strategies.assign(self.root, 3, preferred="ST1")
        strategies.mark(self.root, "ST1", "blocked")
        with self.assertRaises(ValueError):
            self.sync("reopen")
        self.assertEqual(strategies.statuses(self.root)["ST1"]["status"], "blocked")
