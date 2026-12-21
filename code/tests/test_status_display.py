"""STATUS.md must name the attempt the run is actually on (the UI shows it)."""
import asyncio
import os
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

from modes.tight import prover as dp
from shared import strategist_panel


def status(out):
    import re
    text = open(os.path.join(out, "decomposition", "STATUS.md"), encoding="utf-8").read()
    pick = lambda k: re.search(rf"^\|\s*{k}\s*\|\s*(.+?)\s*\|$", text, re.M).group(1)
    return pick("State"), int(pick("Attempt"))


class StatusDisplay(unittest.TestCase):
    def test_new_logger_keeps_the_recorded_attempt(self):
        with tempfile.TemporaryDirectory() as out:
            dp.DecompositionLogger(out, "b1").update_status(state="PROVING", attempt=4)
            # A restart (Continue) creates a new logger before resume detection.
            dp.DecompositionLogger(out, "b1")
            self.assertEqual(status(out), ("STARTING", 4))

    @patch("shared.knowledge.map_event", AsyncMock(return_value=""))
    def test_panel_reports_its_own_attempt(self):
        with tempfile.TemporaryDirectory() as out:
            log = dp.DecompositionLogger(out, "b1")
            log.update_status(state="PROVING", attempt=4)

            async def stop_at_ideation(*a, **k):
                raise asyncio.CancelledError

            with patch.object(strategist_panel.safe_stop, "gather", stop_at_ideation):
                with self.assertRaises(asyncio.CancelledError):
                    asyncio.run(strategist_panel.run_panel(
                        out=out, mode="REFRAME", count=3, attempt=5,
                        problem_file=os.path.join(out, "problem.tex"), related_work_file="",
                        prompts_dir="", config={}, claude_opts={}, role_cfg={"provider": "codex"},
                        min_strategies=1, max_strategies=3, run_agent_fn=None,
                        load_prompt_fn=lambda *a, **k: "", instructions_fn=lambda *a: "",
                        claude_opts_for_role_fn=lambda *a: {}, decomp_logger=log))
            self.assertEqual(status(out), ("STRATEGIZING", 5))


if __name__ == "__main__":
    unittest.main()
