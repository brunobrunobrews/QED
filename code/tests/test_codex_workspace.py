"""Offline tests. No provider calls or real sandbox launches."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from shared import model_runner as runner
import pipeline


class CodexWorkspaceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name

    @patch.object(runner.time, "sleep")
    @patch.object(runner, "_probe_codex_workspace")
    def test_transient_access_denial_retries_only_the_preflight(self, probe, sleep):
        with patch.object(os, "name", "nt"):
            probe.side_effect = [OSError("Access is denied."), None]
            runner.check_codex_workspace({}, self.root)
            self.assertEqual(probe.call_count, 2)
            probe.side_effect = PermissionError("access denied")
            with self.assertRaisesRegex(runner.ModelRunnerError, "workspace_unavailable"):
                runner.check_codex_workspace({}, os.path.join(self.root, "other"))
            self.assertEqual(probe.call_count, 5)

    @patch.object(runner, "_spawn_cli")
    @patch.object(runner, "check_codex_workspace")
    def test_only_child_loses_desktop_registration(self, check, spawn):
        spawn.return_value.stdout = []
        spawn.return_value.stderr.read.return_value = ""
        with patch.dict(os.environ, CODEX_WINDOWS_REGISTERED_CORE="1"), patch.object(os, "name", "nt"):
            for resume in ("", "session"):
                runner.run_codex_cli("test", {}, self.root, resume=resume)
                check.assert_called_with({}, self.root)
                self.assertNotIn("CODEX_WINDOWS_REGISTERED_CORE", spawn.call_args.kwargs["env"])
                self.assertEqual(os.environ["CODEX_WINDOWS_REGISTERED_CORE"], "1")
                self.assertIn("workspace-write", spawn.call_args.args[0])

    @patch.object(runner, "_spawn_cli")
    @patch.object(subprocess, "run")
    def test_failure_stops_before_model_and_can_recover(self, run, spawn):
        def probe(cmd, **kwargs):
            self.assertIn("sandbox_workspace_write.network_access=false", cmd)
            self.assertNotIn("CODEX_WINDOWS_REGISTERED_CORE", kwargs["env"])
            folder = os.path.join(self.root, os.listdir(self.root)[0])
            with open(os.path.join(folder, "input"), "rb") as src:
                with open(os.path.join(folder, "output"), "wb") as dst:
                    dst.write(src.read())
            return subprocess.CompletedProcess(cmd, 0)

        with patch.dict(os.environ, SystemRoot="C:/Windows"), patch.object(os, "name", "nt"):
            run.return_value = subprocess.CompletedProcess([], 1, "", runner._PROVISIONING_ERROR)
            with self.assertRaisesRegex(runner.ModelRunnerError, "workspace_unavailable"):
                runner.run_codex_cli("test", {}, self.root)
            spawn.assert_not_called()
            self.assertEqual(os.listdir(self.root), [])
            run.side_effect = probe
            runner.check_codex_workspace({}, self.root)
            runner.check_codex_workspace({}, self.root)
            self.assertEqual(run.call_count, 2)
            self.assertEqual(os.listdir(self.root), [])

    def test_zero_exit_cannot_mask_tool_failure(self):
        for stderr, reply in [(runner._PROVISIONING_ERROR, "Done"), ("", runner._PROVISIONING_ERROR)]:
            event = {"type": "item.completed", "item": {"type": "agent_message", "text": reply}}
            result = subprocess.CompletedProcess([], 0, json.dumps(event), stderr)
            with self.assertRaisesRegex(runner.ModelRunnerError, "workspace_unavailable"):
                runner.parse_codex_result(result)

    def test_old_duplicate_failure_is_not_a_completed_survey(self):
        folder = Path(self.root) / "related_info"
        folder.mkdir()
        for name in ("difficulty_evaluation.md", "related_work.md"):
            (folder / name).write_text("Difficulty: Hard. The shell failed before it could read problem.tex")
        self.assertFalse(pipeline.literature_survey_complete(self.root))
        (folder / "difficulty_evaluation.md").write_text("Difficulty: Hard")
        (folder / "related_work.md").write_text("Reviewed sources")
        self.assertTrue(pipeline.literature_survey_complete(self.root))
