"""Stop controls stay out of agent workspaces even during the abort window."""
import asyncio
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from shared import model_runner as mr
from shared import safe_stop


class PrivateStop(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(tmp, "project")
        self.root.mkdir()
        self.enterContext(patch.object(safe_stop, "_control_base", return_value=Path(tmp, "controls")))
        self.enterContext(patch.dict(mr._HB))
        self.enterContext(patch.object(mr, "_ACTIVE", {1: {"call": "hybrid_strategist_1"}}))
        mr.set_run_dir(str(self.root))
        self.run = mr.run_id()
        mr.write_heartbeat()

    def test_scheduler_fault_keeps_failure_site_and_system_error(self):
        try:
            error = OSError(12, "Resource exhausted")
            error.winerror = 1450
            raise error
        except OSError as exc:
            safe_stop.record_fault(self.root, self.run, exc, "scheduler")
        path, = (self.root / "research/diagnostics").glob("*-scheduler.json")
        fault = json.loads(path.read_text(encoding="utf8"))
        self.assertEqual(fault["winerror"], 1450)
        self.assertEqual(fault["run"], self.run)
        self.assertIn("raise error", fault["traceback"])

    async def test_abort_leaves_no_workspace_signal(self):
        token = safe_stop.request(self.root, self.run, reversible=True)
        ctx = safe_stop.current_call.set(1)
        try:
            task = asyncio.create_task(safe_stop.checkpoint())
            await asyncio.sleep(0)
            self.assertFalse(task.done())
            mr.write_heartbeat()
            self.assertEqual([p.name for p in self.root.iterdir()], ["heartbeat.json"])
            beat = json.loads((self.root / "heartbeat.json").read_text())
            self.assertEqual(beat["active"], [{"call": "hybrid_strategist_1"}])
            self.assertTrue(safe_stop.abort(self.root, self.run, token))
            await asyncio.wait_for(task, 2)
        finally:
            safe_stop.current_call.reset(ctx)
        self.assertFalse(safe_stop.requested(self.root, self.run))

    async def test_only_current_private_marker_can_stop(self):
        (self.root / ".qed-stop").write_text(self.run)
        self.assertFalse(safe_stop.requested(self.root, self.run))
        safe_stop.request(self.root, self.run)
        with self.assertRaises(safe_stop.SafeStop):
            await safe_stop.checkpoint()
        mr.set_run_dir(str(self.root))
        self.assertFalse(safe_stop.requested(self.root, mr.run_id()))

    def test_standalone_loose_keeps_save_protocol(self):
        mr.set_run_dir(str(self.root), loose=True)
        safe_stop.request(self.root, mr.run_id())
        self.assertEqual((self.root / ".qed-stop").read_text(), mr.run_id())
        self.assertFalse(safe_stop.requested(self.root, self.run))

    async def test_queued_verification_releases_waiting_caller_without_committing(self):
        from hybrid import mailbox as qed_mailbox
        from store import jobs as db
        token=safe_stop.request(self.root,self.run,reversible=True)
        async def queued(*args):
            await safe_stop.checkpoint()
        with patch.object(qed_mailbox,"check",queued):
            reply=await asyncio.wait_for(qed_mailbox.live_check(self.root,{},dict(id="parent",target="researcher"),
                {}, "verify",dict(statement="P",proof="evidence"),"sample"),timeout=1)
        self.assertEqual(db.job(self.root,reply["execution"])["state"],"ready")
        self.assertFalse(safe_stop.defer_mailbox_verify.get())
        self.assertTrue(safe_stop.abort(self.root,self.run,token))

    def test_weekly_brake_requests_non_abortable_wrap_up_for_current_launch(self):
        safe_stop.quota_brake(self.root)
        state = safe_stop.stop_state(self.root, self.run)
        self.assertTrue(safe_stop.requested(self.root, self.run))
        self.assertTrue(state["brake"])
        self.assertTrue(state["wrap_up"])
        self.assertFalse(state.get("token"))

    def test_no_fallback_when_control_location_is_unsafe(self):
        with patch.object(safe_stop, "_control_base", return_value=self.root):
            with self.assertRaises(ValueError):
                safe_stop.request(self.root, self.run)
        self.assertFalse(list(self.root.glob(".qed-stop*")))
