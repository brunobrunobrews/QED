"""Offline coverage for the Auto fresh-plan floor and route admission."""
import asyncio
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, patch

import yaml

import server
import branches
import decomposition_prover as dp
import live_branches
import model_runner
import projects
import run_watch
import strategies
import subprojects as sp


class PlanBudgetTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        self.cfg = {"prover": {"mode": "tight"}, "decomposition": {
            "max_decompositions": 3,
            "models": {"regulator": {"provider": "codex", "model": "gpt-test"}},
            "strategist": {"enabled": True, "count": 3, "max_strategies_tried": 3,
                           "attempts_per_strategy": 20, "max_reframes": 0, "max_expansions": 0}}}
        self.enterContext(patch.object(dp, "route_brief", AsyncMock()))
        self.enterContext(patch.object(dp, "run_strategy_judge", AsyncMock(return_value={"verdict": "VIABLE"})))

    def write_map(self, count, duplicate=False):
        rows = [{"id": f"ST{i}", "name": f"Route {i}"} for i in range(1, count+1)]
        if duplicate:
            rows.append(rows[-1])
        Path(strategies.map_file(self.root)).write_text(yaml.safe_dump({"strategies": rows}), "utf8")

    def budget(self):
        return strategies.plan_budget(self.root, self.cfg)

    async def choose(self, attempt, branch=None):
        state = dp.DecompositionState(self.root, branch)
        state.attempt = attempt
        await dp.strategy_for_attempt(state, "problem.tex", "", "", self.cfg, {})
        return strategies.assigned(self.root, attempt)

    def test_distinct_strategies_round_up_and_larger_manual_value_survives(self):
        self.assertTrue(projects.quick(self.cfg)["auto_plan_budget"])
        self.assertEqual(self.budget()["limit"], 3)
        self.write_map(11, duplicate=True)
        self.assertEqual(self.budget()["limit"], 17)
        self.assertEqual(server._quick_controls(self.cfg, self.root)["plan_budget"]["count"], 11)
        self.write_map(14)
        self.assertEqual(self.budget()["limit"], 21)
        projects.apply_quick(self.cfg, max_decompositions=30)
        self.assertEqual(self.budget()["limit"], 30)
        self.write_map(35)
        self.assertEqual(self.budget()["limit"], 53)
        self.assertEqual(projects.quick(self.cfg)["max_decompositions"], 30)

    async def test_every_route_before_retries_can_exhaust_child_budget(self):
        self.write_map(11)
        picks = [await self.choose(a) for a in range(1, 18)]
        self.assertEqual(len(set(picks)), 11)
        self.assertEqual(self.budget()["fresh"], 0)
        self.assertEqual(self.budget()["limit"], 17)
        self.assertEqual(await self.choose(17), picks[-1])
        with self.assertRaises(dp.StrategiesExhausted):
            await self.choose(18)

    async def test_existing_three_route_pause_resumes_without_grant(self):
        self.write_map(11)
        for i in range(1, 4):
            strategies.assign(self.root, i)
            strategies.mark(self.root, strategies.assigned(self.root, i), "blocked")
        branches.set_status(self.root, "b1", "exhausted")
        strategies.pause(self.root, 4, "every branch ran out of strategies")
        dec = self.cfg["decomposition"]
        dec["auto_plan_budget"] = False
        self.assertFalse(strategies.resume_coverage(self.root, self.cfg))
        dec["auto_plan_budget"] = True
        dec["hitl"] = {"mode": "hitl"}
        self.assertFalse(strategies.resume_coverage(self.root, self.cfg))
        dec["hitl"] = {"mode": "auto"}
        first = set(strategies.tried(self.root))

        async def resume(*args, branch, **kw):
            self.assertIsNone(strategies.paused(self.root))
            self.assertNotIn(await self.choose(4, branch), first | {None})
            return ""

        with patch.object(dp, "_run_line", side_effect=resume) as run:
            await dp._run_branches("problem.tex", "", self.root, self.cfg, "", {}, None, None, 1)
            run.assert_awaited_once()
        self.assertEqual(self.budget()["fresh"], 7)
        self.assertEqual(self.budget()["limit"], 17)
        self.assertEqual(strategies.budget(self.root), {"extra_strategies": 0, "extra_expansions": 0})

    async def test_parallel_assignment_and_expanded_map(self):
        self.write_map(4)
        async def step(line):
            return await self.choose(branches.allocate(self.root, line), line)
        for _ in range(3):
            await asyncio.gather(step("b1"), step("b2"))
        self.assertEqual(set(strategies.tried(self.root)), {"ST1", "ST2", "ST3", "ST4"})
        self.write_map(6)
        self.assertEqual(self.budget()["limit"], 9)
        for line in ("b1", "b2", "b1"):
            await step(line)
        self.assertEqual(self.budget()["fresh"], 0)

    async def test_opt_out_hitl_and_loose_keep_existing_limits(self):
        self.write_map(8)
        for patch_cfg in (dict(hitl_mode="hitl"), dict(hitl_mode="auto", harness_mode="loose"),
                          dict(harness_mode="tight", auto_plan_budget=False)):
            projects.apply_quick(self.cfg, **patch_cfg)
            self.assertFalse(self.budget()["active"])
            self.assertEqual(self.budget()["limit"], 3)
        for i in range(1, 4):
            strategies.assign(self.root, i)
            strategies.mark(self.root, f"ST{i}", "failed")
        with self.assertRaises(dp.StrategiesExhausted):
            await self.choose(4)
        projects.apply_quick(self.cfg, auto_plan_budget=True)
        self.assertEqual(await self.choose(4), "ST4")

    def test_live_mode_and_option_are_run_scoped(self):
        self.write_map(8)
        with patch.dict(model_runner._HB, dir=self.root, switch_run="abc"):
            for mode, enabled, limit in (("hitl", True, 3), ("auto", False, 3), ("auto", True, 12)):
                live_branches.publish(self.root, "abc", 1, 3, {"mode": mode}, {"auto_plan_budget": enabled})
                self.assertEqual(self.budget()["limit"], limit)
            live_branches.publish(self.root, "old", 1, 3, {"mode":"hitl"})
            self.assertEqual(self.budget()["limit"], 12)

    async def test_regulator_persists_rewrite_unless_theorem_is_refuted(self):
        self.write_map(5)
        strategies.assign(self.root, 1)
        state = dp.DecompositionState(self.root)
        path = Path(state.get_proof_dir()) / "regulator_decision.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        for text, expected in (("Decision: GIVE_UP\nBudget exhausted.", "REWRITE"),
                               ("Decision: GIVE_UP\nVerified theorem counterexample: YES\nWitness.", "GIVE_UP")):
            path.write_text(text)
            with patch.object(dp, "run_model_for_agent", AsyncMock(return_value=text)), patch.object(
                    dp, "load_prompt", return_value="prompt") as load:
                decision = await dp.run_regulator(state, "", "", self.cfg, "", {})
            self.assertEqual(load.call_args.kwargs["max_decompositions"], 8)
            self.assertEqual(decision, expected)
            self.assertEqual(dp.parse_regulator_decision(path.read_text()), expected)

    async def test_api_updates_all_live_regulator_limits_and_assignment_cap(self):
        self.write_map(3)
        projects.save_config(self.root, self.cfg)
        beat = dict(switch_run="new", live_strategy_controls=True, live_branches=True)
        patch_limits = dict(max_decompositions=22, max_revisions=8, max_proof_attempts=6)
        request = AsyncMock()
        request.json.return_value = dict(id=self.root, quick=patch_limits)
        with patch.object(server, "_resolve_project", return_value=self.root), patch.object(
                projects, "heartbeat", return_value=beat), patch.dict(model_runner._HB, dir=self.root, switch_run="new"):
            response = await server.api_update_config(request)
            self.assertEqual(response.status_code, 200, response.body)
            self.assertEqual(live_branches.limits(self.root, self.cfg), patch_limits)
            self.assertEqual(self.budget()["limit"], 22)
            state = dp.DecompositionState(self.root)
            Path(state.get_proof_dir()).mkdir(parents=True, exist_ok=True)
            with patch.object(dp, "run_model_for_agent", AsyncMock(return_value="Decision: REWRITE")), patch.object(
                    dp, "load_prompt", return_value="prompt") as prompt:
                await dp.run_regulator(state, "", "", self.cfg, "", {})
            for name, value in patch_limits.items():
                self.assertEqual(prompt.call_args.kwargs[name], value)
            strategies.assign(self.root, 1)
            request.json.return_value = dict(id=self.root, quick=dict(auto_plan_budget=False, max_decompositions=1))
            await server.api_update_config(request)
            with self.assertRaises(dp.StrategiesExhausted):
                await self.choose(2)

    async def test_branch_crash_drains_siblings_before_exit(self):
        self.write_map(3)
        saved = asyncio.Event()

        async def branch_call(*args, branch, **kwargs):
            if branch == "b1":
                raise RuntimeError("synthetic crash")
            while not dp.safe_stop.requested(self.root, "run"):
                await asyncio.sleep(.01)
            saved.set()
            await dp.safe_stop.checkpoint()

        with patch.dict(model_runner._HB, dir=self.root, switch_run="run"), patch.object(
                dp, "_run_line", side_effect=branch_call):
            with self.assertRaisesRegex(RuntimeError, "synthetic crash"):
                await asyncio.wait_for(dp._run_branches("problem", "", self.root, self.cfg, "", {}, None, None, 2), 5)
        self.assertTrue(saved.is_set())
        self.assertEqual(branches.status(self.root, "b2"), "stopped")
        self.assertFalse(strategies.paused(self.root))
        self.assertFalse(dp.safe_stop.requested(self.root, "new"))

    def test_legacy_reload_only_after_cooperative_exit_once(self):
        root = self.root
        stop, resume = Mock(), Mock()
        beat = dict(switch_run="legacy", safe_stop=True, ts=100)
        sp.write(Path(root, projects.PID_FILE), {"pid": 11, "started": 99})
        with patch.object(projects, "heartbeat", return_value=beat), patch.object(projects, "running", return_value=True):
            self.assertTrue(run_watch.upgrade(root, beat))
            self.assertFalse(run_watch.upgrade(root, beat))
            sp.write(Path(root, "heartbeat.json"), beat)
            run_watch.inspect_launch(root, stop, resume)
            resume.assert_not_called()
        sp.write(Path(root, "heartbeat.json"), dict(beat, ended="stopped"))
        with patch.object(projects, "running", return_value=False):
            for _ in range(2):
                run_watch.inspect_launch(root, stop, resume)
        resume.assert_called_once_with(root)
        stop.assert_not_called()

    def test_missing_exit_marker_is_a_crash_but_manual_stop_is_not(self):
        root = self.root
        stop, resume = Mock(), Mock()
        sp.write(Path(root, projects.PID_FILE), {"pid": 11, "started": 99})
        sp.write(Path(root, "heartbeat.json"), dict(switch_run="old", ts=50, ended="finished"))
        with patch.object(projects, "running", return_value=False):
            run_watch.track(root)
            run_watch.inspect_launch(root, stop, resume)
            run_watch.inspect_launch(root, stop, resume)
            stop.assert_called_once()
            run_watch.track(root)
            run_watch.cancel(root, immediate=True)
            run_watch.inspect_launch(root, stop, resume)
            stop.assert_called_once()
        resume.assert_not_called()
