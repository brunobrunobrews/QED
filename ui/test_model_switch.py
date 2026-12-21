"""Offline model switch checks. Run with unittest discover -s ui -p test_model_switch.py."""
import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import server
import projects
from shared import model_runner
from shared import model_handoff


class SwitchTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = temp.name
        Path(self.root, "problem.tex").write_text("Test theorem", "utf8")
        cfg = projects.apply_quick({}, worker="Sonnet 5", branches=3)
        projects.save_config(self.root, cfg)
        self.body = dict(id=self.root, role="worker", target="gpt-test", confirmed=True,
                         fromModel="claude-sonnet-5", pid=1234)
        self.active = True
        self.limit = None

        def stub(module, name, **kw):
            mock = patch.object(module, name, **kw)
            self.addCleanup(mock.stop)
            return mock.start()

        stub(server, "_resolve_project", return_value=self.root)
        stub(projects, "running", side_effect=lambda path: self.active)
        stub(projects, "_alive", side_effect=lambda pid: self.active)
        self.beat = stub(projects, "heartbeat", return_value={"switch_run": "test"})
        stub(projects, "pid", return_value=1234)
        stub(projects, "usage_limit", side_effect=lambda path: self.limit)
        self.stop = stub(projects, "kill", side_effect=lambda *a, **kw: setattr(self, "active", False))
        self.start = stub(server, "_start_run")
        stub(server.HUB, "broadcast")
        self.call = stub(model_runner, "run_model", return_value="Check lemma seven")

    async def switch(self):
        request = AsyncMock()
        request.json.return_value = self.body
        result = await server.api_switch_model(request)
        return json.loads(result.body)

    async def test_retry_quota_wakes_only_current_waits(self):
        request = AsyncMock()
        with patch.dict(model_runner._HB, dir=self.root, switch_run="test"), patch.dict(
                model_runner._ACTIVE, {1: {}, 2: {}, 3: {"call": "working"}}, clear=True):
            waits = [asyncio.create_task(model_runner.wait_for_quota("codex", "limit", {}, 0, k))
                     for k in (1, 2)]
            await asyncio.sleep(0)
            calls = list(model_runner._ACTIVE.values())
            self.beat.return_value.update(active=calls)
            tokens = [c["quota_token"] for c in calls[:2]]
            request.json.return_value = dict(id=self.root, pid=1234, tokens=tokens)
            self.assertEqual((await server.api_retry_quota(request)).status_code, 200)
            self.assertEqual(await asyncio.wait_for(asyncio.gather(*waits), 4), [True, True])
            self.assertEqual(calls[2], {"call": "working"})
            self.assertFalse(Path(self.root, "usage_limit.json").exists())
            again = asyncio.create_task(model_runner.wait_for_quota("codex", "limit", {}, 0, 1))
            await asyncio.sleep(0)
            self.assertNotIn(calls[0]["quota_token"], tokens)
            self.assertEqual((await server.api_retry_quota(request)).status_code, 409)
            self.assertTrue(calls[0]["waiting_until"])
            again.cancel()
            await asyncio.gather(again, return_exceptions=True)
        self.start.assert_not_called()
        self.stop.assert_not_called()

    async def test_retry_stopped_quota_wait(self):
        self.active = False
        self.limit = {"at": "new", "waiting": True}
        request = AsyncMock()
        request.json.return_value = dict(id=self.root, pid=None, at="old")
        self.assertEqual((await server.api_retry_quota(request)).status_code, 409)
        request.json.return_value["at"] = "new"
        self.assertEqual((await server.api_retry_quota(request)).status_code, 200)
        self.start.assert_called_once_with(self.root)

    async def test_live_effort_preserves_current_call(self):
        self.beat.return_value.update(live_effort=True, live_timing=True)
        cfg = projects.apply_quick(projects.config(self.root), architect="gpt-test", architect_effort="high")
        cfg["decomposition"]["models"] = {"decomposer": {"tier": "architect"}}
        projects.save_config(self.root, cfg)
        started, finish = asyncio.Event(), asyncio.Event()
        seen = []
        async def respond(provider, prompt, cwd, effective, **kwargs):
            seen.append(effective["codex"]["reasoning_effort"])
            started.set()
            await finish.wait()
            return "done"
        self.call.side_effect = respond
        async def dispatch():
            return await model_runner.run_model_for_agent(cfg["tiers"]["architect"], "Proof", self.root,
                                                          cfg, call_name="decomposer_create")
        with patch.dict(model_runner._HB, dir=self.root, switch_run="test"):
            task = asyncio.create_task(dispatch())
            await asyncio.wait_for(started.wait(), 3)
            request = AsyncMock()
            request.json.return_value = {"id": self.root, "quick": {"decomposer_effort": "medium"}}
            result = await server.api_update_config(request)
            self.assertEqual(json.loads(result.body)["effortTiming"], "next")
            self.assertFalse(task.done())
            finish.set()
            await task
            await dispatch()
            self.assertEqual(seen, ["high", "medium"])
            self.assertIsNone(model_handoff.live_effort(self.root, "other", "decomposer", "codex", "gpt-test"))
            self.assertIsNone(model_handoff.override(self.root, "test", cfg, "decomposer"))
        self.stop.assert_not_called()
        self.start.assert_not_called()

    async def test_switch_and_dispatch(self):
        self.assertEqual(await self.switch(), {"saved": True})
        self.stop.assert_not_called()
        self.start.assert_not_called()
        self.assertEqual(self.call.call_args.kwargs["claude_opts"]["model"], "claude-sonnet-5")
        self.assertIn("Test theorem", self.call.call_args.args[1])
        cfg = projects.config(self.root)
        self.assertEqual(projects.quick(cfg)["branches"], 3)
        self.assertEqual(projects.quick(cfg)["worker_model_id"], "gpt-test")
        self.assertIsNone(model_handoff.pending(self.root, cfg, "decomposer", "codex", "gpt-test"))
        with patch.dict(model_runner._HB, dir=self.root):
            for expected in (True, False):
                await model_runner.run_model_for_agent(cfg["tiers"]["worker"], "Solve", self.root,
                                                       cfg, call_name="detail_prover_a1")
                self.assertEqual("Check lemma seven" in self.call.call_args.args[1], expected)

    async def test_assignment_updates_before_next_call(self):
        self.beat.return_value.update(live_timing=True)
        self.body["timing"] = "next"
        self.assertEqual(await self.switch(), {"saved": False})
        call = {"call": "detail_prover_a1", "model": "claude-sonnet-5"}
        rows = server.agents_panel.agent_rows(self.root, {"active": [call]})
        detail = next(r for r in rows if r["role"] == "detail_prover")
        self.assertEqual(detail["model"].split()[0], "gpt-test")
        self.assertEqual(detail["active"][0]["model"], "claude-sonnet-5")

    async def test_assignment_supersedes_history_after_immediate_switch(self):
        self.assertEqual(await self.switch(), {"saved": True})
        cfg = projects.config(self.root)
        cfg["loose"] = {"prover": {"tier": "worker"}, "verifier": {"model": "gpt-pinned"}}
        history = [{"call": c, "model": "old"} for c in
                   ("detail_prover_a1", "loose_prover_b1_r1", "loose_verifier_b1_r1")]
        with patch.object(server.ledger, "entries", return_value=history):
            rows = server.agents_panel.agent_rows(self.root, config=cfg)
        models = {r["role"]: r["model"].split()[0] for r in rows if r["model"]}
        self.assertEqual(models["detail_prover"], "gpt-test")
        self.assertNotIn("loose_prover", models)
        self.assertEqual(models["key_prover"], "gpt-test")
        self.assertEqual(models["loose_verifier"], "gpt-pinned")

    async def test_limit_reported_during_handoff(self):
        self.call.side_effect = model_runner.UsageLimitError("claude", "usage_limit", "No quota")
        self.assertEqual(await self.switch(), {"saved": False})
        self.start.assert_not_called()

    async def test_run_ends_during_handoff(self):
        def finished(*args, **kwargs):
            self.active = False
            return "Finished"
        self.call.side_effect = finished
        self.assertIn("error", await self.switch())
        self.stop.assert_not_called()
        self.start.assert_not_called()

    async def test_quota(self):
        self.active = False
        self.body["pid"] = None
        self.limit = {"provider": "claude", "waiting": True}
        self.assertEqual(await self.switch(), {"saved": False})
        self.call.assert_not_called()
        self.stop.assert_not_called()
        self.start.assert_called_once()

    async def test_failure_requires_second_confirmation(self):
        self.call.side_effect = TimeoutError()
        self.assertEqual(await self.switch(), {"needsConfirmation": True})
        self.stop.assert_not_called()
        self.start.assert_not_called()
        self.body["skip"] = True
        self.assertEqual(await self.switch(), {"saved": False})
        self.call.assert_called_once()

    async def test_stale_and_unconfirmed(self):
        self.body["confirmed"] = False
        self.assertIn("error", await self.switch())
        self.body.update(confirmed=True, pid=4321)
        self.assertIn("error", await self.switch())
        self.call.assert_not_called()
        self.stop.assert_not_called()

    async def test_legacy_runner_untouched(self):
        self.beat.return_value = {}
        self.stop.assert_not_called()
        self.assertIn("error", await self.switch())
        self.start.assert_not_called()
        self.assertEqual(projects.quick(projects.config(self.root))["worker_model_id"], "claude-sonnet-5")


    async def test_only_dependent_calls_retry(self):
        cfg = projects.config(self.root)
        original = cfg["tiers"]["worker"]
        started = asyncio.Event()
        release = asyncio.Event()
        seen = []
        cancelled = []

        async def simulate(provider, prompt, *args, call_name, **kwargs):
            if call_name.startswith("handoff_"):
                return "Check lemma seven"
            seen.append((call_name, provider))
            if len(seen) == 3:
                started.set()
            if provider == "claude":
                try:
                    await release.wait()
                except asyncio.CancelledError:
                    cancelled.append(call_name)
                    raise
            return provider

        self.call.side_effect = simulate
        with patch.dict(model_runner._HB, dir=self.root, switch_run="test"):
            def run(name):
                return asyncio.create_task(model_runner.run_model_for_agent(
                    original, "Solve", self.root, cfg, call_name=name))

            first, second, other = map(run, ["detail_prover_a1", "detail_prover_a2", "key_prover_a3"])
            await asyncio.wait_for(started.wait(), 3)
            self.assertEqual(await self.switch(), {"saved": True})
            results = await asyncio.wait_for(asyncio.gather(first, second), 5)
            self.assertEqual(results, ["codex", "codex"])
            self.assertFalse(other.done())
            self.assertCountEqual(cancelled, ["detail_prover_a1", "detail_prover_a2"])
            release.set()
            self.assertEqual(await other, "claude")
            self.assertEqual(await run("detail_prover_a4"), "codex")
            self.stop.assert_not_called()
            self.start.assert_not_called()

    def test_loose_picker_separates_tiers_and_agents(self):
        cfg = projects.apply_quick({"loose": {"brainstorm": False}}, harness_mode="loose")
        controls = server._quick_controls(cfg)
        self.assertEqual([r["id"] for r in controls["roles"]], ["orchestrator", "strategist", "architect", "worker", "librarian"])
        cfg["loose"]["prover"] = {"tier": "worker"}
        agents = {r["id"]: r for r in server._quick_controls(cfg)["agents"]}
        self.assertNotIn("loose_prover", agents)
        self.assertEqual(agents["key_prover"]["source"], "Worker")

    async def test_loose_winner_supersedes_revision_pause(self):
        from shared import hitl
        from modes.loose import prover as lp
        cfg = projects.apply_quick({"loose": {"brainstorm": False}}, harness_mode="loose",
                                   branches=2, hitl_mode="hitl")
        async def branch(*, branch, **kwargs):
            if branch == "b1":
                return 2
            await asyncio.sleep(0.05)
            return "Verified by branch two"
        with patch.object(lp, "_run_branch", side_effect=branch):
            result = await lp.run_loose_prover(problem_file="problem.tex", output_dir=self.root,
                                               config=cfg, prompts_dir="", claude_opts={})
        self.assertEqual(result, "Verified by branch two")
        self.assertEqual(Path(self.root, "proof.md").read_text("utf8"), result)
        self.assertFalse(hitl.active_gate(self.root))

    async def stop_request(self, safe=True, run="test", pid=1234):
        request = AsyncMock()
        request.json.return_value = dict(id=self.root, pid=pid, run=run)
        response = await (server.api_safe_stop(request) if safe else server.api_stop(request))
        return json.loads(response.body)

    async def test_safe_stop_drains_active_calls_and_blocks_new_ones(self):
        from shared import safe_stop
        self.beat.return_value = {"safe_stop": True, "switch_run": "test"}
        cfg = projects.config(self.root)
        release, started = asyncio.Event(), asyncio.Event()

        async def model(*args, **kwargs):
            started.set()
            await release.wait()
            return "draft"

        self.call.side_effect = model

        async def step():
            return await model_runner.run_model_for_agent(
                cfg["tiers"]["worker"], "Solve", self.root, cfg, call_name="detail_prover_a1")

        with patch.dict(model_runner._HB, dir=self.root, switch_run="test"):
            task = asyncio.create_task(step())
            await asyncio.wait_for(started.wait(), 3)
            self.assertTrue((await self.stop_request())["pending"])
            self.stop.assert_not_called()
            self.assertFalse(task.done())
            with self.assertRaises(safe_stop.SafeStop):
                await step()
            release.set()
            self.assertEqual(await task, "draft")
            self.call.assert_called_once()
        with patch.dict(model_runner._HB, dir=self.root, switch_run="new"):
            self.assertEqual(await step(), "draft")

    async def test_stop_rejects_legacy_or_stale_safe_request(self):
        self.assertIn("error", await self.stop_request())
        self.beat.return_value = {"safe_stop": True, "switch_run": "new"}
        self.assertIn("error", await self.stop_request())
        self.assertIn("error", await self.stop_request(False, pid=789))
        self.stop.assert_not_called()
        self.assertEqual(await self.stop_request(False), {"ok": True, "pending": False})
        self.stop.assert_called_once_with(self.root, expected_pid=1234)

    async def test_safe_stop_drains_parallel_siblings(self):
        from modes.tight import live_branches
        from shared import safe_stop
        release = asyncio.Event()
        async def line(slot):
            if slot == 1:
                raise safe_stop.SafeStop()
            await release.wait()
            return "finished"
        pool = live_branches.Pool(self.root, 2, lambda slot: asyncio.create_task(line(slot)))
        await pool.start()
        self.assertEqual(await pool.next(), [])
        self.assertEqual(len(pool.pending), 1)
        release.set()
        results = await pool.next()
        self.assertEqual(results[0][1].result(), "finished")
        with self.assertRaises(safe_stop.SafeStop):
            pool.check_stop()

    async def test_safe_stop_exits_quota_wait(self):
        from shared import safe_stop
        with patch.dict(model_runner._HB, dir=self.root, switch_run="test"):
            safe_stop.request(self.root, "test")
            with self.assertRaises(safe_stop.SafeStop):
                await asyncio.wait_for(model_runner.wait_for_quota("claude", "limit", {}, 0), 2)
            self.assertFalse(Path(self.root, "usage_limit.json").exists())

    async def test_loose_safe_stop_resumes_at_referee(self):
        from shared import safe_stop
        from modes.loose import prover as lp
        cfg = projects.apply_quick({"loose": {"brainstorm": False}},
                                   strategist="Sonnet 5", architect="Opus 5", harness_mode="loose")
        params = dict(problem_file=str(Path(self.root, "problem.tex")), output_dir=self.root,
                      config=cfg, prompts_dir=str(Path(__file__).resolve().parents[1] / "prompts"),
                      claude_opts={})
        async def draft(*args, **kwargs):
            if kwargs["call_name"].startswith("loose_save_"):
                self.assertIn("Save your progress and stop", args[1])
                self.assertEqual(kwargs["claude_opts"]["continue_session_id"],
                                 self.call.await_args_list[0].kwargs["claude_opts"]["fixed_session_id"])
                return "QED_READY\nProof ready for review."
            safe_stop.request(self.root, "test")
            return "saved proof"
        self.call.side_effect = draft
        with patch.dict(model_runner._HB, dir=self.root, switch_run="test"):
            with self.assertRaises(safe_stop.SafeStop):
                await lp.run_loose_prover(**params)
            self.assertEqual(lp.load_state(self.root)["status"], "stopped")
            self.assertEqual(Path(self.root, "proof.md").read_text("utf8"), "saved proof")
        with patch.dict(model_runner._HB, dir=self.root, switch_run="new"), \
                patch.object(lp.proof_writeup, "run_independent_verifier", return_value=(True, "PASS")) as referee:
            self.assertEqual(await lp.run_loose_prover(**params), "saved proof")
            referee.assert_awaited_once()
            self.assertEqual(self.call.await_count, 2)

    async def test_loose_partial_checkpoint_resumes_same_round(self):
        from shared import safe_stop
        from modes.loose import prover as lp
        cfg = projects.apply_quick({"loose": {"brainstorm": False}}, strategist="Sonnet 5",
                                   architect="Opus 5", harness_mode="loose")
        params = dict(problem_file=str(Path(self.root, "problem.tex")), output_dir=self.root,
                      config=cfg, prompts_dir=str(Path(__file__).resolve().parents[1] / "prompts"),
                      claude_opts={})
        async def paused(provider, prompt, *args, **kwargs):
            self.assertIn(".qed-stop", prompt)
            safe_stop.request(self.root, "test")
            return "QED_PAUSED\nResume at lemma four"
        self.call.side_effect = paused
        with patch.dict(model_runner._HB, dir=self.root, switch_run="test"):
            with self.assertRaises(safe_stop.SafeStop):
                await lp.run_loose_prover(**params)
        self.call.assert_awaited_once()
        self.assertFalse(Path(self.root, "proof.md").exists())
        self.assertIn("lemma four", Path(self.root, "loose/main/progress_round_1.md").read_text("utf8"))
        self.call.side_effect = None
        self.call.return_value = "finished proof"
        with patch.dict(model_runner._HB, dir=self.root, switch_run="next"), \
                patch.object(lp.proof_writeup, "run_independent_verifier", return_value=(True, "PASS")):
            self.assertEqual(await lp.run_loose_prover(**params), "finished proof")
            self.assertIn("lemma four", self.call.await_args.args[1])
            self.assertEqual(self.call.await_args.kwargs["call_name"], "loose_prover_main_r1")

    async def test_checkpoint_cli_uses_real_prompt_in_original_session(self):
        from subprocess import CompletedProcess
        for provider in ("gemini", "codex"):
            calls = []
            def cli(prompt, cfg, cwd, timeout, resume, callback):
                calls.append((prompt, resume))
                if callback:
                    callback("session-one")
                data = ({"session_id": "session-one", "response": "saved"} if provider == "gemini"
                        else {"type": "item.completed", "item": {"type": "agent_message", "text": "saved"}})
                return CompletedProcess([], 0, json.dumps(data), "")
            session = {}
            with patch.dict(model_runner._HB, dir=self.root), \
                    patch.object(model_runner, f"run_{provider}_cli", side_effect=cli):
                run = getattr(model_runner, f"run_{provider}_agent")
                await run("prove", self.root, {}, progress_session=session, call_name="draft")
                await run("save and stop", self.root, {}, progress_session={**session, "saving": True},
                          call_name="checkpoint")
                self.assertEqual(calls, [("prove", ""), ("save and stop", "session-one")])

    async def abort_request(self, token, run="test", pid=1234):
        request = AsyncMock()
        request.json.return_value = dict(id=self.root, pid=pid, run=run, token=token)
        return json.loads((await server.api_abort_safe_stop(request)).body)

    async def test_abort_pending_stop_unblocks_queued_call(self):
        from shared import safe_stop
        self.beat.return_value = {"safe_stop": True, "abort_safe_stop": True, "switch_run": "test"}
        cfg = projects.config(self.root)
        with patch.dict(model_runner._HB, dir=self.root, switch_run="test"):
            self.assertTrue((await self.stop_request())["pending"])
            token = safe_stop.pending_id(self.root, "test")
            self.assertTrue(token)
            task = asyncio.create_task(model_runner.run_model_for_agent(
                cfg["tiers"]["worker"], "Solve", self.root, cfg, call_name="detail_prover_a1"))
            await asyncio.sleep(.1)
            self.call.assert_not_called()
            self.assertEqual(await self.abort_request(token), {"ok": True})
            self.assertEqual(await asyncio.wait_for(task, 2), "Check lemma seven")
            self.call.assert_called_once()
            self.stop.assert_not_called()
            self.start.assert_not_called()

    async def test_abort_rejects_stale_duplicate_and_committed_requests(self):
        from shared import safe_stop
        self.beat.return_value = {"safe_stop": True, "abort_safe_stop": True, "switch_run": "test"}
        await self.stop_request()
        token = safe_stop.pending_id(self.root, "test")
        for args in [(token, "previous"), (token, "test", 456), ("wrong",)]:
            self.assertIn("error", await self.abort_request(*args))
        self.assertEqual(await self.abort_request(token), {"ok": True})
        self.assertIn("error", await self.abort_request(token))
        await self.stop_request()
        second = safe_stop.pending_id(self.root, "test")
        self.assertNotEqual(token, second)
        self.assertIn("error", await self.abort_request(token))
        self.assertTrue(safe_stop.commit(self.root, "test", second))
        self.assertIn("error", await self.abort_request(second))
        self.assertTrue(safe_stop.requested(self.root, "test"))
        self.assertIsNone(safe_stop.pending_id(self.root, "test"))

    async def test_abort_during_loose_checkpoint_resumes_same_round(self):
        from modes.loose import prover as lp
        from shared import safe_stop
        self.beat.return_value = {"safe_stop": True, "abort_safe_stop": True, "switch_run": "test"}
        cfg = projects.apply_quick({"loose": {"brainstorm": False}}, strategist="Sonnet 5",
                                   architect="Opus 5", harness_mode="loose")
        saving, release = asyncio.Event(), asyncio.Event()
        async def simulate(provider, prompt, *args, call_name, **kwargs):
            if call_name.startswith("loose_save_"):
                saving.set()
                await release.wait()
                return "QED_PAUSED\nResume after lemma nine"
            if self.call.await_count == 1:
                await self.stop_request()
                return "draft"
            self.assertIn("Resume after lemma nine", prompt)
            self.assertEqual(call_name, "loose_prover_main_r1")
            return "finished proof"

        self.call.side_effect = simulate
        with patch.dict(model_runner._HB, dir=self.root, switch_run="test"), \
                patch.object(lp.proof_writeup, "run_independent_verifier", return_value=(True, "PASS")):
            task = asyncio.create_task(lp.run_loose_prover(
                problem_file=str(Path(self.root, "problem.tex")), output_dir=self.root,
                config=cfg, prompts_dir=str(Path(__file__).resolve().parents[1] / "prompts"), claude_opts={}))
            await asyncio.wait_for(saving.wait(), 5)
            token = safe_stop.pending_id(self.root, "test")
            self.assertTrue((await self.abort_request(token))["ok"])
            release.set()
            self.assertEqual(await asyncio.wait_for(task, 5), "finished proof")
            self.assertEqual(self.call.await_count, 3)
            self.assertTrue(Path(self.root, "loose/main/progress_round_1.md").exists())
            self.stop.assert_not_called()
            self.start.assert_not_called()

    async def test_final_stop_waits_for_siblings_and_then_commits(self):
        from shared import safe_stop
        with patch.dict(model_runner._HB, dir=self.root, switch_run="test"), \
                patch.dict(model_runner._ACTIVE, {88: {"call": "sibling"}}, clear=True):
            token = safe_stop.request(self.root, "test", reversible=True)
            with patch.object(safe_stop.time, "time", return_value=9999999999):
                task = asyncio.create_task(safe_stop.checkpoint())
                await asyncio.sleep(.1)
                self.assertFalse(task.done())
                self.assertEqual(safe_stop.pending_id(self.root, "test"), token)
                model_runner._ACTIVE.clear()
                with self.assertRaises(safe_stop.SafeStop):
                    await asyncio.wait_for(task, 2)
            self.assertFalse(safe_stop.abort(self.root, "test", token))
