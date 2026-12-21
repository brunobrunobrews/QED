"""Offline checks for Override Give Up and the runner resume cursor."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import server
from modes.tight import branches
import projects
from modes.tight import strategies
from modes.tight.prover import detect_decomposition_resume


class OverrideTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        projects.save_config(self.root, {"decomposition": {
            "strategist": {"enabled": True}, "parallel": {"branches": 2}}})

    def failed(self, name):
        n = branches.allocate(self.root, name)
        proof = Path(self.root, "decomposition", f"attempt_{n}", "revision_1", "proof_1")
        proof.mkdir(parents=True)
        (proof.parent / "decomposition.yaml").write_text("steps: []")
        (proof / "structural_verification.md").write_text("FAIL")
        (proof / "regulator_decision.md").write_text("Decision: GIVE_UP")
        self.assertEqual(detect_decomposition_resume(self.root, n)["resume_point"], "give_up")
        return n

    async def override(self):
        with patch.object(server, "_start_run") as launch, patch.object(projects, "running", return_value=False):
            result = await server._perform_override_give_up(self.root)
            launch.assert_called_once_with(self.root)
        return result["next_attempt"]

    async def test_recover_empty_override(self):
        self.failed("b1")
        Path(self.root, "decomposition", "attempt_2", "revision_1", "proof_1").mkdir(parents=True)
        self.assertEqual(await self.override(), 2)
        self.assertEqual(branches.current(self.root, "b1"), 2)
        self.assertEqual(detect_decomposition_resume(self.root, 2)["resume_point"], "decompose")
        self.assertEqual(detect_decomposition_resume(self.root, 1)["resume_point"], "give_up")
        self.assertEqual(strategies.consume_continue(self.root)["extra_strategies"], 0)

    async def test_parallel(self):
        self.failed("b1")
        self.failed("b2")
        self.failed("b3")
        self.assertEqual(await self.override(), 4)
        self.assertEqual(branches.attempts_of(self.root, "b1"), [1, 5])
        self.assertEqual(branches.attempts_of(self.root, "b2"), [2, 4])
        self.assertEqual(branches.attempts_of(self.root, "b3"), [3])

    async def test_serial(self):
        self.assertEqual(await self.override(), 1)
        self.assertEqual(detect_decomposition_resume(self.root)["resume_point"], "decompose")

    async def test_old_server_override_on_runner_start(self):
        from modes.tight.prover import _recover_pending_override
        self.failed("b1")
        for n in (2, 3):
            Path(self.root, "decomposition", f"attempt_{n}", "revision_1", "proof_1").mkdir(parents=True)
        _recover_pending_override(self.root, ["b1"])
        self.assertEqual(branches.current(self.root, "b1"), 1)
        Path(self.root, "proof_effort_summary.md").write_text("previous")
        server.board.post(self.root, "human",
                          "Human overrode GIVE_UP and granted +5 attempts (budget now 14; advancing to attempt 3).",
                          type="event")
        for _ in range(2):
            _recover_pending_override(self.root, ["b1"])
        self.assertEqual(branches.attempts_of(self.root, "b1"), [1, 3])
        self.assertEqual(detect_decomposition_resume(self.root, 3)["resume_point"], "decompose")
        archived = Path(self.root, "decomposition/attempt_1/summary_before_override_3.md")
        self.assertEqual(archived.read_text(), "previous")
        self.assertFalse(Path(self.root, "proof_effort_summary.md").exists())
