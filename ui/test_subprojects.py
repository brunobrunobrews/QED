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

import server
import safe_stop
import board
import decomposition_prover as dp
import model_runner
import projects
import strategies
import subproject_manager as manager
import subprojects as sp


class Delegation(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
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
        (self.plan / "decomposition.yaml").write_text("steps:\n- id: STEP8\n  statement: Hard lemma\n")
        (self.plan / "proof_1").mkdir()
        (self.plan / "proof_1/key_steps.md").write_text("counterexample from attempt one")
        (self.path / "strategies/strategies.yaml").write_text(yaml.safe_dump({
            "strategies": [{"id": k, "name": k} for k in ("ST1", "ST2", "ST3")]}))
        sp.write(self.path / "strategies/status.json", {
            "assignments": {"1": "ST1", "2": "ST2"},
            "strategies": {"ST1": {"attempts": [1], "status": "blocked", "judgments": [
                {"verdict": "BLOCKED", "attempt": 1, "gap": "STEP8 unresolved"}]},
                "ST2": {"attempts": [2], "status": "active"}}})
        sp.write(self.path / "decomposition/branches.json", {
            "next": 4, "branches": {"b1": {"status": "running", "attempts": [1, 3]},
                                     "b2": {"status": "running", "attempts": [2]}}})
        self.payload = dict(strategy="ST1", step="STEP8", theorem="The missing lemma.",
                            context="Original failed exchange.")
        self.reply = "Only this lemma remains.\n```qed-subproject\n" + json.dumps(self.payload) + "\n```"
        self.start = Mock()

    def propose(self):
        return sp.propose(self.root, self.cfg, "strategist", self.payload, direct=True)[0]

    def sync(self, action=None):
        manager.sync(self.root, self.start, request_id=sp.requests(self.root)[0]["id"], action=action)
        return sp.requests(self.root)[0]

    def result(self, row):
        sp.write(manager.child_path(row) / "subproject_result.json",
                 dict(request=row["id"], theorem=row["theorem"], proof="verified child proof"))
        self.sync()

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
                dp, "run_model_for_agent", AsyncMock(return_value=self.reply)) as call:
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
                dp, "run_model_for_agent", AsyncMock(return_value=self.reply)) as call:
            task = asyncio.create_task(choose())
            await asyncio.sleep(0)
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
                               self.payload | {"theorem": "A strictly smaller lemma"}, direct=True)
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

    async def test_released_child_is_independent(self):
        root, child, grandchild = self.make_tree()
        self.sync("release")
        self.assertTrue((await self.stop(root))["ok"])
        self.assertEqual(self.active, {child, grandchild})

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
            self.assertEqual((await server.api_start(req)).status_code, 200)
            start.assert_called_once_with(grandchild)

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
