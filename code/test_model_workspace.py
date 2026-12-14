"""Provider smoke checks without model calls or project files."""
import json
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

import smoke_test


class ModelWorkspaceTests(unittest.TestCase):
    def test_provider_file_round_trip(self):
        for provider, client in (("claude", "claude"), ("codex", "codex"),
                                 ("gemini", "agy"), ("gemini", "gemini")):
            with self.subTest(client=client):
                folders = []

                def simulate(prompt, config, cwd, **kwargs):
                    folder = Path(cwd)
                    folders.append(folder)
                    value = (folder / "input.txt").read_text("ascii")
                    self.assertNotIn(value, prompt)
                    (folder / "output.txt").write_text(value + "\n", encoding="ascii")
                    message = "SMOKE_TEST_OK"
                    data = {"claude": {"result": message}, "gemini": {"response": message},
                            "codex": {"type": "item.completed",
                                      "item": {"type": "agent_message", "text": message}}}
                    return subprocess.CompletedProcess([], 0, json.dumps(data[provider]), "")

                def claude(cmd, **kwargs):
                    self.assertIn("--restricted", cmd)
                    self.assertIn("Read", cmd[cmd.index("--tools") + 1])
                    self.assertIn("Write", cmd[cmd.index("--tools") + 1])
                    return simulate(cmd[-1], {}, kwargs["cwd"])

                with patch.object(smoke_test, "check_claude_settings"), \
                        patch.object(smoke_test.subprocess, "run", side_effect=claude), \
                        patch.object(smoke_test, "run_gemini_cli", side_effect=simulate), \
                        patch.object(smoke_test, "run_codex_cli", side_effect=simulate):
                    smoke_test.check_model_workspace(provider, {"cli_path": client})
                self.assertEqual(len(folders), 1)
                self.assertFalse(folders[0].exists())

    def test_success_message_without_correct_file_fails(self):
        for content in (None, "wrong"):
            def simulate(prompt, config, cwd, **kwargs):
                if content is not None:
                    Path(cwd, "output.txt").write_text(content)
                return subprocess.CompletedProcess([], 0, '{"response":"SMOKE_TEST_OK"}', "")

            with patch.object(smoke_test, "run_gemini_cli", side_effect=simulate):
                with self.assertRaisesRegex(RuntimeError, "Workspace check failed"):
                    smoke_test.check_model_workspace("gemini", {})
