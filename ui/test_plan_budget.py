"""Offline coverage for Orchestrator allocation and route admission with older saved limits."""
import time
import asyncio
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, patch

import yaml

import server
from modes.tight import branches
from modes.tight import prover as dp
from modes.tight import live_branches
from shared import settings
from shared import model_runner
import projects
import run_watch
from modes.tight import strategies
from shared import subprojects as sp


class PlanBudgetTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        self.cfg = {"prover": {"mode": "tight"}, "decomposition": {
            "max_decompositions": 3,
            "models": {"regulator": {"provider": "codex", "model": "gpt-test"}},
            "strategist": {"enabled": True, "count": 3, "max_strategies_tried": 3,
                           "attempts_per_strategy": 20, "stagnation_after": 0, "max_expansions": 0}}}
        self.enterContext(patch.object(dp.research, "checkpoint", AsyncMock(return_value=None)))
        self.enterContext(patch.object(dp, "route_brief", AsyncMock()))
        self.enterContext(patch.object(dp, "run_strategy_judge", AsyncMock(return_value={"verdict": "VIABLE"})))

    def test_chair_reviews_apply_to_new_and_saved_projects(self):
        path = Path(self.root, "defaults.yaml")
        path.write_text(yaml.safe_dump(self.cfg), "utf8")
        with patch.object(projects, "DEFAULTS_PATH", str(path)):
            template = projects.defaults()
            self.assertTrue(settings.research(template)["quota_only"])
            self.assertEqual(template["decomposition"]["max_decompositions"], 3)
            self.assertTrue(settings.research(self.cfg)["quota_only"])
            projects.apply_quick(template, quota_only=False)
            path.write_text(yaml.safe_dump(template), "utf8")
            self.assertTrue(settings.research(projects.defaults())["quota_only"])

    def test_residency_is_live_and_default_on_in_each_mode(self):
        for mode in ("loose", "tight", "hybrid"):
            projects.apply_quick(self.cfg, harness_mode=mode)
            self.assertTrue(projects.quick(self.cfg)["prover_residency"])
            with patch.object(model_runner, "run_id", return_value="running"):
                for enabled in (False, True):
                    projects.apply_quick(self.cfg, prover_residency=enabled)
                    run_watch.publish_settings(self.root, "running", self.cfg)
                    self.assertIs(settings.research({}, self.root)["prover_residency"], enabled)
            self.assertNotIn("prover_residency", settings.RESEARCH_MODES)

    def test_research_controls_publish_live(self):
        self.assertTrue(projects.quick(self.cfg)["quota_only"])
        cfg = projects.apply_quick(self.cfg, quota_only=True, hybrid=True, competing=True, lightbulb=False)
        self.assertTrue(projects.quick(cfg)["competing"])
        self.assertTrue(all(projects.quick(cfg)[k] for k in settings.RESEARCH_MODES))
        projects.apply_quick(cfg, adversarial=False, seminar=False)
        self.assertFalse(projects.quick(cfg)["lightbulb"])
        with patch.object(model_runner, "run_id", return_value="live"):
            run_watch.publish_settings(self.root, "live", cfg)
            self.assertTrue(settings.research(cfg, self.root)["competing"])
            self.assertFalse(settings.research(cfg, self.root)["seminar"])
            self.assertFalse(settings.research(cfg, self.root)["adversarial"])
            projects.apply_quick(cfg, hybrid=False)
            run_watch.publish_settings(self.root, "live", cfg)
            self.assertFalse(settings.research(cfg, self.root)["competing"])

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

    def test_distinct_routes_counted_without_a_plan_limit(self):
        for count in (11, 14, 35):
            self.write_map(count, duplicate=True)
            projects.apply_quick(self.cfg, max_decompositions=30)
            self.assertEqual(self.budget()["count"], count)
            self.assertIsNone(self.budget()["limit"])
            self.assertEqual(strategies.route_cap(self.root, self.cfg), 0)

    async def test_old_caps_do_not_limit_route_admission(self):
        self.write_map(11)
        for i in range(1, 12):
            strategy = await self.choose(i)
            self.assertEqual(strategy, f"ST{i}")
            strategies.mark(self.root, strategy, "failed")
        self.assertEqual(self.budget()["fresh"], 0)
        self.assertIsNone(self.budget()["limit"])

    async def test_existing_three_route_pause_resumes_without_grant(self):
        self.write_map(11)
        for i in range(1, 4):
            strategies.assign(self.root, i)
            strategies.mark(self.root, strategies.assigned(self.root, i), "blocked")
        branches.set_status(self.root, "b1", "exhausted")
        strategies.pause(self.root, 4, "every branch ran out of strategies")
        dec = self.cfg["decomposition"]
        dec["auto_plan_budget"] = False
        with patch("shared.hitl.active_gate", return_value={"id": "pending"}):
            self.assertFalse(strategies.resume_coverage(self.root, self.cfg))
        first = set(strategies.tried(self.root))

        async def resume(*args, branch, **kw):
            self.assertIsNone(strategies.paused(self.root))
            self.assertNotIn(await self.choose(4, branch), first | {None})
            return ""

        with patch.object(dp, "_run_line", side_effect=resume) as run:
            await dp._run_branches("problem.tex", "", self.root, self.cfg, "", {}, None, None, 1)
            run.assert_awaited_once()
        self.assertEqual(self.budget()["fresh"], 7)
        self.assertIsNone(self.budget()["limit"])
        self.assertEqual(strategies.budget(self.root), {"extra_strategies": 0, "extra_expansions": 0})

    async def test_parallel_assignment_and_expanded_map(self):
        self.write_map(4)
        async def step(line):
            return await self.choose(branches.allocate(self.root, line), line)
        for _ in range(2):
            picks = await asyncio.gather(step("b1"), step("b2"))
            for sid in picks:
                strategies.mark(self.root, sid, "failed")
        self.assertEqual(set(strategies.tried(self.root)), {"ST1", "ST2", "ST3", "ST4"})
        self.write_map(6)
        self.assertIsNone(self.budget()["limit"])
        await asyncio.gather(step("b1"), step("b2"))
        self.assertEqual(self.budget()["fresh"], 0)

    def test_only_unmapped_tight_uses_numeric_limits(self):
        self.write_map(8)
        for mode in ("auto", "hitl"):
            projects.apply_quick(self.cfg, hitl_mode=mode, auto_plan_budget=False)
            self.assertIsNone(self.budget()["limit"])
        self.cfg["decomposition"]["strategist"]["enabled"] = False
        self.assertEqual(self.budget()["limit"], 3)
        projects.apply_quick(self.cfg, harness_mode="loose")
        self.assertFalse(settings.research(self.cfg)["quota_only"])

    def test_live_legacy_options_cannot_reinstate_a_cap(self):
        self.write_map(8)
        with patch.dict(model_runner._HB, dir=self.root, switch_run="abc"):
            for mode, enabled in (("hitl", True), ("auto", False), ("auto", True)):
                settings.publish(self.root, "abc", 1, 3, {"mode": mode}, {"auto_plan_budget": enabled})
                self.assertIsNone(self.budget()["limit"])

    async def test_regulator_persists_rewrite_unless_theorem_is_refuted(self):
        self.write_map(5)
        strategies.assign(self.root, 1)
        state = dp.DecompositionState(self.root)
        path = Path(state.get_proof_dir()) / "regulator_decision.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        for text, expected in (("Decision: GIVE_UP\nBudget exhausted.", "REWRITE"),
                               ("Decision: GIVE_UP\nVerified theorem counterexample: YES\nWitness.", "GIVE_UP")):
            path.write_text(text)
            with patch.object(model_runner, "run_model_for_agent", AsyncMock(return_value=text)), patch.object(
                    dp, "load_prompt", return_value="prompt") as load:
                decision = await dp.run_regulator(state, "", "", self.cfg, "", {})
            self.assertEqual(load.call_args.kwargs["max_decompositions"], "uncapped")
            self.assertEqual(decision, expected)
            self.assertEqual(dp.parse_regulator_decision(path.read_text()), expected)

    async def test_connector_and_adversarial_toggle_live_without_reload(self):
        from modes.tight import lightbulb
        self.assertTrue(projects.quick(self.cfg)["lightbulb"])
        projects.save_config(self.root, self.cfg)
        beat = dict(switch_run="lamp", live_strategy_controls=True, live_branches=True)
        request = AsyncMock()
        with patch.object(server, "_resolve_project", return_value=self.root), patch.object(
                projects, "heartbeat", return_value=beat), patch.dict(model_runner._HB, dir=self.root, switch_run="lamp"), patch.object(
                run_watch, "upgrade", side_effect=AssertionError("Unnecessary restart")):
            for value in (False, True):
                request.json.return_value = dict(id=self.root, quick=dict(lightbulb=value, adversarial=value))
                response = await server.api_update_config(request)
                self.assertEqual(response.status_code, 200, response.body)
                self.assertIs(settings.research(self.cfg, self.root)["adversarial"], value)
                self.assertIs(projects.quick(projects.config(self.root))["adversarial"], value)
                self.assertEqual(lightbulb.enabled(self.cfg, self.root), value)
                self.assertEqual(projects.quick(projects.config(self.root))["lightbulb"], value)
            request.json.return_value = dict(id=self.root, quick=dict(lightbulb="false"))
            self.assertEqual((await server.api_update_config(request)).status_code, 400)

    async def test_stale_api_client_cannot_cap_regulator_or_assignment(self):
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
            self.assertEqual(settings.limits(self.root, self.cfg), patch_limits)
            self.assertIsNone(self.budget()["limit"])
            state = dp.DecompositionState(self.root)
            Path(state.get_proof_dir()).mkdir(parents=True, exist_ok=True)
            with patch.object(model_runner, "run_model_for_agent", AsyncMock(return_value="Decision: REWRITE")), patch.object(
                    dp, "load_prompt", return_value="prompt") as prompt:
                await dp.run_regulator(state, "", "", self.cfg, "", {})
            for name in patch_limits:
                self.assertEqual(prompt.call_args.kwargs[name], "uncapped")
            strategies.assign(self.root, 1)
            request.json.return_value = dict(id=self.root, quick=dict(auto_plan_budget=False, max_decompositions=1))
            await server.api_update_config(request)
            self.assertIsNone(self.budget()["limit"])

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

    async def test_live_branch_count_and_distinct_limit(self):
        self.write_map(6)
        projects.save_config(self.root, self.cfg)
        beat = dict(switch_run="new", live_strategy_controls=True, live_branches=True)
        req = AsyncMock()
        req.json.return_value = dict(id=self.root, quick=dict(branches=8, strategist_count=4,
                                     auto_plan_budget=False, max_strategies_tried=1))
        with patch.object(server, "_resolve_project", return_value=self.root), patch.object(
                projects, "heartbeat", return_value=beat), patch.dict(model_runner._HB, dir=self.root, switch_run="new"):
            pool = live_branches.Pool(self.root, 1, lambda _: asyncio.create_task(asyncio.sleep(0)))
            await pool.start()
            self.assertEqual((await server.api_update_config(req)).status_code, 200)
            await pool.next()
            self.assertEqual(pool.size, 8)
            self.assertEqual(settings.count(self.root, "strategists", 1), 4)
            await pool.close()
            self.assertEqual(strategies.route_cap(self.root, self.cfg), 0)
            strategies.assign(self.root, 1)
            strategies.mark(self.root, "ST1", "blocked")
            self.assertIsNone(self.budget()["limit"])
            req.json.return_value = dict(id=self.root, quick=dict(max_strategies_tried=4))
            await server.api_update_config(req)
            self.assertEqual(await self.choose(2), "ST2")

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

    def test_a_run_that_was_beating_moments_ago_is_not_declared_dead(self):
        root, stop, now = self.root, Mock(), time.time()
        sp.write(Path(root, projects.PID_FILE), {"pid": 11, "started": now - 60})
        sp.write(Path(root, ".qed-watch.json"), dict(started=now - 60, initialized=True))
        beat = Path(root, "heartbeat.json")
        sp.write(beat, dict(switch_run="live", ts=now - 5))
        with patch.object(projects, "running", return_value=False):
            run_watch.inspect_launch(root, stop, Mock())
            beat.write_text("", "utf8")  # The heartbeat cannot be read either.
            run_watch.inspect_launch(root, stop, Mock())
            stop.assert_not_called()
            sp.write(beat, dict(switch_run="live", ts=now - 40))
            run_watch.inspect_launch(root, stop, Mock())
            stop.assert_called_once()

    def test_exit_status_and_last_call_follow_the_correct_launch(self):
        root, stop = self.root, Mock()
        sp.write(Path(root, projects.PID_FILE), dict(pid=11, started=99))
        sp.write(Path(root,"heartbeat.json"), dict(switch_run="run", ts=100, at="12:13",
                 stage="hybrid", active=[dict(call="turn_115", prompt="private")]))
        run_watch.track(root)
        run_watch.record_exit(root, 12, 8)
        self.assertNotIn("exit_code", sp.read_object(run_watch.watch(root)))
        run_watch.record_exit(root, 11, 9)
        with patch.object(projects, "running", return_value=False):
            run_watch.inspect_launch(root, stop, Mock())
        self.assertIn("exit code 9", stop.call_args.args[1])
        record = sp.read_object(Path(root,"research","diagnostics","99000-exit.json"))
        self.assertEqual(record["active_calls"],["turn_115"])
        self.assertNotIn("private", str(record))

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


class ExtraPlansTest(unittest.TestCase):
    """"Grant N more plans" adds N to what the strategy may already use, on every path."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        self.cfg = {"prover": {"mode": "tight"}, "decomposition": {
            "strategist": {"enabled": True, "attempts_per_strategy": 2}}}
        rows = [{"id": f"ST{i}", "name": f"Route {i}"} for i in (1, 2)]
        Path(strategies.map_file(self.root)).write_text(yaml.safe_dump({"strategies": rows}), "utf8")

    def allowance(self, sid):
        entry = strategies.statuses(self.root)[sid]
        return max(2, entry.get("manual_until", 0))

    def test_switch_and_live_grant_add_the_same_plans(self):
        head = branches.allocate(self.root, "b1")
        strategies.steer(self.root, "b1", "ST2", head, extra=3, config=self.cfg)
        self.assertTrue(strategies.apply_steering(self.root, "b1", self.cfg))
        self.assertEqual(strategies.statuses(self.root)["ST2"]["attempts"], [head])
        self.assertEqual(self.allowance("ST2"), 2 + 3)       # base two, plus three more
        strategies.grant_active(self.root, self.cfg, "ST2", 2)
        self.assertEqual(self.allowance("ST2"), 2 + 3 + 2)   # never shrinks, adds on top


class BranchLimitTest(unittest.TestCase):
    def test_branches_have_no_upper_limit(self):
        cfg = {"decomposition": {"parallel": {"branches": 12}}}
        self.assertEqual(projects.quick(cfg)["branches"], 12)
        projects.apply_quick(cfg, branches=20)
        self.assertEqual(projects.quick(cfg)["branches"], 20)
        with self.assertRaises(ValueError):
            projects.apply_quick(cfg, branches=0)


class SettleTest(unittest.TestCase):
    """The route portfolio decides alone whether a judged strategy gets another plan."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        self.cfg = {"decomposition": {"strategist": {"enabled": True, "attempts_per_strategy": 2}}}
        Path(strategies.map_file(self.root)).write_text(
            yaml.safe_dump({"strategies": [{"id": "ST1", "name": "Route"}]}), "utf8")

    def test_viable_survives_the_old_allowance(self):
        strategies.assign(self.root, 1)
        self.assertIsNone(strategies.settle(self.root, "ST1", 1, "VIABLE", self.cfg))
        strategies.assign(self.root, 2, keep="ST1")
        self.assertIsNone(strategies.settle(self.root, "ST1", 2, "VIABLE", self.cfg))

    def test_refuted_closes_at_once(self):
        strategies.assign(self.root, 1)
        self.assertEqual(strategies.settle(self.root, "ST1", 1, "REFUTED", self.cfg), "failed")
        self.assertEqual(strategies.statuses(self.root)["ST1"]["status"], "failed")

    def test_declined_chair_switch_drops_the_request(self):
        head = branches.allocate(self.root, "b1")
        strategies.steer(self.root, "b1", "ST1", head, config=self.cfg,
                         chair={"id": "d1", "action": "switch", "reason": "r", "previous": None, "pending": True, "operator": True})
        with self.assertRaises(ValueError):
            strategies.decide_switch(self.root, "b1", "other", True)
        strategies.decide_switch(self.root, "b1", "d1", False)
        self.assertNotIn("b1", strategies.steering(self.root))
