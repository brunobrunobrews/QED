"""Round scheduling and exchanges, without model or network calls."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from modes.tight import branches
from modes.tight import cross_pollination as exchange
from modes.tight import prover as dp
from shared import hitl
from modes.tight import strategies
from shared import subprojects

TRANSFER = dict(target="ST1", source="ST3", mechanism="Apply the dual parity bound to the cut",
                test="Check the cut has even size in the exceptional case")


class RouteRounds(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        # Isolate this scheduler test from separate private research calls.
        self.enterContext(patch("shared.knowledge.debrief", AsyncMock(return_value=None)))
        self.enterContext(patch("modes.tight.research.checkpoint", AsyncMock(return_value=None)))
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = tmp.name
        self.cfg = {"decomposition": {
            "parallel": {"cross_pollinate": True, "lightbulb": False},
            "max_decompositions": 3,
            "models": {"strategist": {"provider": "codex", "model": "test"}},
            "strategist": {"enabled": True, "attempts_per_strategy": 2,
                           "max_expansions": 0, "stagnation_after": 0}}}
        self.map(4)
        self.enterContext(patch.object(dp, "route_brief", AsyncMock()))
        self.enterContext(patch.object(dp, "run_strategy_judge", side_effect=AssertionError("unexpected judge")))
        self.chair = self.enterContext(patch.object(dp.agent_runner, "call",
                                                   AsyncMock(return_value=json.dumps(TRANSFER))))
        self.panel = self.enterContext(patch.object(dp, "run_strategist",
                                                    AsyncMock(side_effect=AssertionError("unexpected expansion"))))

    def map(self, count):
        rows = [dict(id=f"ST{i}", family="cuts" if i < 3 else "dual", name=f"Route {i}")
                for i in range(1, count + 1)]
        Path(strategies.map_file(self.out)).write_text(json.dumps({"strategies": rows}), "utf8")

    async def pick(self, attempt, branch=None):
        state = dp.DecompositionState(self.out, branch)
        state.attempt = attempt
        section = await dp.strategy_for_attempt(state, "", "", "", self.cfg, {})
        return strategies.assigned(self.out, attempt), section, state.get_plan_history_file()

    def judge(self, attempt, verdict="VIABLE", result=None, gap="unresolved edge cut"):
        sid = strategies.assigned(self.out, attempt)
        strategies.record_judgment(self.out, sid, attempt, dict(
            verdict=verdict, gap=gap, strongest=result or f"surviving parity claim {attempt}",
            next="test recurrence", reopen_if="dual bound"))

    async def test_round_robin_then_exchange_before_expansion(self):
        a, first, history = await self.pick(1)
        self.assertEqual(a, "ST1")
        self.judge(1)
        b, second, other_history = await self.pick(2)
        self.assertEqual(b, "ST3")  # another family despite ST2's rank
        self.assertNotIn("surviving parity", second)
        self.assertNotEqual(history, other_history)
        self.judge(2)
        a2, third, history2 = await self.pick(3)
        self.assertEqual(a2, a)
        self.assertEqual(history, history2)
        self.assertIn("surviving parity claim 2", third)
        self.assertIn("unresolved edge cut", third)
        self.judge(3)
        b2, fourth, _ = await self.pick(4)
        self.assertEqual(b2, b)
        self.assertIn("surviving parity claim 3", fourth)
        self.judge(4)
        c, _, _ = await self.pick(5)
        self.judge(5)
        d, _, _ = await self.pick(6)
        self.judge(6)
        e, _, _ = await self.pick(7)
        self.assertTrue({"ST2", "ST4"}.issubset({c, d, e}))
        self.assertIsNone(strategies.plan_budget(self.out, self.cfg)["limit"])
        self.chair.assert_not_awaited()

    async def test_blocked_pair_reopens_original_id_once(self):
        await self.pick(1)
        self.judge(1, "BLOCKED")
        await self.pick(2)
        self.judge(2, "BLOCKED")
        self.cfg["decomposition"]["strategist"]["stagnation_after"] = 1
        sid, text, _ = await self.pick(3)
        self.assertEqual(sid, "ST1")
        self.assertIn(TRANSFER["mechanism"], text)
        self.assertIn(TRANSFER["test"], text)
        self.assertEqual((await self.pick(3))[1], text)
        self.assertEqual(strategies.statuses(self.out)["ST1"]["attempts"], [1, 3])
        self.chair.assert_awaited_once()
        self.panel.assert_not_awaited()

    async def test_review_requires_both_result_and_gap(self):
        await self.pick(1)
        self.judge(1, "BLOCKED", result="None.")
        await self.pick(2)
        self.judge(2, "BLOCKED", gap="unknown")
        _, section, _ = await self.pick(3)
        self.assertNotIn("surviving parity", section)
        self.chair.assert_not_awaited()

    async def test_transfer_waits_for_delegation_and_ignores_old_allowance(self):
        await self.pick(1)
        self.judge(1, "BLOCKED")
        await self.pick(2)
        self.judge(2, "BLOCKED")
        with patch.object(subprojects, "holds", return_value=True):
            self.assertNotIn((await self.pick(3))[0], ("ST1", "ST3"))
        self.chair.assert_not_awaited()
        self.judge(3, "REFUTED")
        self.cfg["decomposition"]["strategist"]["attempts_per_strategy"] = 1
        self.assertEqual((await self.pick(4))[0], "ST1")
        self.chair.assert_awaited_once()

    async def test_hitl_asks_before_return_and_resumes_without_repeat(self):
        self.cfg["decomposition"].update(hitl={"mode": "hitl"}, max_decompositions=6)
        await self.pick(1)
        self.judge(1, "BLOCKED")
        await self.pick(2)
        self.judge(2, "BLOCKED")
        with self.assertRaises(dp._HitlGatePause):
            await self.pick(3)
        self.assertIsNone(strategies.assigned(self.out, 3))
        self.assertIn(TRANSFER["mechanism"], hitl.active_gate(self.out)["summary"])
        hitl.approve(self.out)
        self.assertEqual((await self.pick(3))[0], "ST1")
        self.chair.assert_awaited_once()

    async def test_parallel_assignment_freezes_what_was_ready(self):
        self.map(2)
        self.cfg["decomposition"]["max_decompositions"] = 4
        for b in ("b1", "b2"):
            a = branches.allocate(self.out, b)
            await self.pick(a, b)
        self.judge(1)
        await self.pick(branches.allocate(self.out, "b1"), "b1")
        self.judge(2)
        self.assertNotIn("surviving parity claim 2", (await self.pick(3, "b1"))[1])
        _, section, _ = await self.pick(branches.allocate(self.out, "b2"), "b2")
        self.assertIn("surviving parity claim 1", section)
        self.assertNotEqual(strategies.assigned(self.out, 3), strategies.assigned(self.out, 4))

    async def test_full_evidence_and_chair_can_authorize_second_transfer(self):
        self.map(2)
        await self.pick(1)
        long_result = "Parity under the cut " * 25 + "only for connected graphs"
        self.judge(1, "BLOCKED", result=long_result)
        Path(strategies.judgment_file(self.out, 1, "ST1")).write_text(
            f"VERDICT: BLOCKED\n**Strongest result:** {long_result}\n**Exact gap:** unresolved edge cut\n",
            encoding="utf8")
        await self.pick(2)
        self.judge(2, "BLOCKED")
        self.chair.return_value = json.dumps(dict(TRANSFER, source="ST2"))
        sid, section, _ = await self.pick(3)
        self.assertEqual(sid, "ST1")
        self.assertIn(long_result, self.chair.await_args.kwargs["prompt"])
        self.assertIn(long_result, section)
        self.judge(3, "BLOCKED")
        self.assertEqual((await self.pick(4))[0], "ST1")
        self.assertEqual(self.chair.await_count, 2)

    async def test_spare_plans_cannot_displace_first_passes(self):
        await self.pick(1)
        self.judge(1, "BLOCKED")
        await self.pick(2)
        self.judge(2, "BLOCKED")
        self.assertEqual((await self.pick(3))[0], "ST1")
        self.judge(3, "BLOCKED")
        self.chair.return_value = json.dumps(dict(TRANSFER, target="ST3", source="ST2"))
        self.assertEqual((await self.pick(4))[0], "ST2")
        self.judge(4, "BLOCKED")
        self.assertEqual((await self.pick(5))[0], "ST3")
        self.judge(5, "BLOCKED")
        self.assertEqual((await self.pick(6))[0], "ST4")
        self.assertEqual(strategies.plan_budget(self.out, self.cfg)["fresh"], 0)
        self.assertEqual(self.chair.await_count, 2)

    async def test_declining_transfer_retains_old_route_and_does_not_invent_one(self):
        self.chair.return_value = "{}"
        await self.pick(1)
        self.judge(1, "BLOCKED")
        await self.pick(2)
        self.judge(2, "BLOCKED")
        self.assertEqual((await self.pick(3))[0], "ST2")
        self.assertEqual(strategies.statuses(self.out)["ST1"]["status"], "blocked")
        self.chair.assert_awaited_once()
        self.panel.assert_not_awaited()

    async def test_expansion_honors_reopening_even_past_old_budget(self):
        self.map(2)
        self.cfg["decomposition"]["strategist"]["max_expansions"] = 1
        self.cfg["decomposition"]["max_decompositions"] = 5
        # A stale five-plan cap must not affect the next selection.
        strategies.assign(self.out, 1)
        strategies.assign(self.out, 2, keep="ST1")
        strategies.assign(self.out, 3, keep="ST1")
        self.judge(3, "BLOCKED", result="none")
        await self.pick(4)
        self.judge(4, "REFUTED")

        async def expand(*args):
            self.map(4)
            strategies.reopen(self.out, "ST1", "a new mechanism", prioritize=True)
            return True

        self.panel.side_effect = expand
        self.assertEqual((await self.pick(5))[0], "ST1")
        self.assertEqual(strategies.plan_budget(self.out, self.cfg)["fresh"], 2)
        self.panel.assert_awaited_once()

    def test_decline_and_invalid_transfers(self):
        batch = dict(targets=["ST1"], reports={"ST1": {}, "ST3": {}}, changed=["ST3"])
        for choice in [{}, dict(TRANSFER, source="ST1"), dict(TRANSFER, target="ST4"),
                       dict(TRANSFER, test="none"), dict(TRANSFER, mechanism="")]:
            self.assertIsNone(exchange.decision(json.dumps(choice), batch))
