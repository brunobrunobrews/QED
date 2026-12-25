"""Offline checks for the final provider commands, including legacy configs."""

import unittest
from unittest.mock import patch

from shared import model_runner as runner


class AgentSandboxTests(unittest.TestCase):
    def test_codex_fresh_and_resume(self):
        for session in ("", "previous"):
            cmd = runner.codex_command("prompt", {}, ".", session)
            self.assertEqual(cmd[cmd.index("--sandbox") + 1], "workspace-write")
            self.assertEqual(cmd[cmd.index("--ask-for-approval") + 1], "never")
            self.assertIn("sandbox_workspace_write.network_access=false", cmd)
            self.assertNotIn("--dangerously-bypass-approvals-and-sandbox", cmd)
            self.assertEqual("resume" in cmd, bool(session))
            self.assertLess(cmd.index("--"), cmd.index("prompt"))

    def test_claude_cannot_restore_code_tools(self):
        for requested, allowed in [([], ""), (["Bash", "Read", "PowerShell", "WebFetch"], "Read,WebFetch")]:
            cmd = runner.claude_cli_flags(dict(isolate=False, tools=requested,
                                               permission_mode="bypassPermissions"))
            self.assertIn("--restricted", cmd)
            self.assertIn("--strict-mcp-config", cmd)
            self.assertNotIn("bypassPermissions", cmd)
            self.assertEqual(cmd[cmd.index("--tools") + 1], allowed)
        # A read-only turn is never told it may not act.
        cmd = runner.claude_cli_flags(dict(tools=[], permission_mode="plan"))
        self.assertEqual(cmd[cmd.index("--permission-mode") + 1], "dontAsk")

    def test_no_cli_cuts_off_a_long_silent_thought(self):
        from kernel.providers import claude
        from shared import provider_sessions
        for session in ("", "previous"):
            text = " ".join(runner.codex_command("prompt", {}, ".", session))
            self.assertIn('model_provider="qed-openai"', text)
            self.assertIn("stream_idle_timeout_ms=2147483647", text)
        with patch.dict("os.environ", {"API_TIMEOUT_MS": "5"}):
            env = claude.claude_environment({})
        self.assertEqual((env["CLAUDE_ENABLE_STREAM_WATCHDOG"], env["CLAUDE_ENABLE_BYTE_WATCHDOG"], env["API_FORCE_IDLE_TIMEOUT"]),
                         ("0", "0", "0"))
        self.assertEqual(env["API_TIMEOUT_MS"], "5")        # the user's own choice stands
        # A conversation from before this change cannot switch provider, so its turn starts afresh from saved work.
        self.assertTrue(provider_sessions.lost("Cannot change this thread's model provider from `openai` to `qed-openai` on resume."))

    @patch.object(runner, "_run_gemini_process")
    @patch.object(runner, "_spawn_cli")
    def test_google_clients(self, spawn, run):
        spawn.return_value.stderr.read.return_value = ""
        spawn.return_value.stdout = []
        spawn.return_value.returncode = 0
        for cli in ("agy.exe", "gemini"):
            for mode in ("yolo", "plan"):
                for prompt in ("short", "x" * 7000):
                    runner.run_gemini_cli(prompt, dict(cli_path=cli, approval_mode=mode), ".")
                    cmd = (spawn if cli == "agy.exe" else run).call_args.args[0]
                    self.assertIn("--sandbox", cmd)
                    self.assertNotIn("--dangerously-skip-permissions", cmd)
                    self.assertNotIn("yolo", cmd)
                    self.assertEqual("plan" in cmd, mode == "plan")
