"""Offline regression tests for panel recovery without model-side file access."""
import tempfile
import unittest
from pathlib import Path

import strategist_panel as panel
import strategies
from decomposition_prover import load_prompt


class PanelRecovery(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = tmp.name
        self.problem = Path(tmp.name, "problem.tex")
        self.problem.write_text("original theorem", encoding="utf8")
        self.folder = Path(panel.panel_dir(self.out))
        self.folder.mkdir(parents=True)
        self.calls = []

    async def run_round(self, blocked=False):
        async def agent(call_name, prompt, **kwargs):
            self.calls.append(call_name)
            self.assertIn("original theorem", prompt)
            if call_name.endswith("_ideate"):
                return "route from " + call_name
            for i in range(1, 4):
                self.assertIn(f"route from strategist_{i}_map_ideate", prompt)
            if call_name.endswith("_critique"):
                if blocked and call_name.startswith("strategist_2_"):
                    return "**BLOCKED (see board).**\n\nPentagon observation"
                return "review from " + call_name
            for i in range(1, 4):
                self.assertIn(f"review from strategist_{i}_map_critique", prompt)
            return "```yaml\nstrategies:\n  - id: ST1\n    name: Example\n```\n# Ideas"

        return await panel.run_panel(
            out=self.out, mode="MAP", count=3, attempt=1,
            problem_file=str(self.problem), related_work_file="",
            prompts_dir=str(Path(__file__).resolve().parents[1] / "prompts"),
            config={}, claude_opts={}, role_cfg={"provider": "codex"},
            min_strategies=1, max_strategies=5, run_agent_fn=agent,
            load_prompt_fn=load_prompt, instructions_fn=lambda *_: "",
            claude_opts_for_role_fn=lambda *_: {})

    async def test_retry_only_failed_review_then_synthesize(self):
        with self.assertRaisesRegex(RuntimeError, "critique_2"):
            await self.run_round(blocked=True)
        self.assertNotIn("strategist_chair_map", self.calls)
        archived, = self.folder.glob("*.blocked")
        self.assertIn("Pentagon observation", archived.read_text())
        self.calls.clear()
        self.assertTrue(await self.run_round())
        self.assertEqual(self.calls, ["strategist_2_map_critique", "strategist_chair_map"])
        self.assertEqual(Path(panel.ideas_file(self.out)).read_text(), "# Ideas")

    def test_legacy_failure_is_archived(self):
        path = self.folder / "map_a1_critique_1.md"
        path.write_text("**BLOCKED (see board).** Failed to read peers.")
        self.assertFalse(panel._cached(str(path)))
        self.assertFalse(path.exists())
        self.assertEqual(len(list(self.folder.glob("*.blocked"))), 1)

    def test_missing_proposal_stops_review(self):
        with self.assertRaisesRegex(RuntimeError, "missing.md"):
            panel.critique_packet(str(self.problem), [str(self.folder / "missing.md")])

    def test_failed_synthesis_preserves_existing_map(self):
        path = Path(strategies.map_file(self.out))
        previous = "strategies: [{id: ST1}]"
        path.write_text(previous)
        for reply in ("**BLOCKED**", "strategies: []", "invalid"):
            with self.assertRaises(RuntimeError):
                panel._save_synthesis(self.out, panel.ideas_file(self.out), reply, previous)
            self.assertEqual(path.read_text(), previous)
