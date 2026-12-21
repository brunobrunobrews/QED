"""Hybrid shows its organs' names and only its own agents; Tight keeps its own."""
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch

import agents_panel
import projects
import server


class HybridNames(unittest.TestCase):
    def controls(self, mode):
        cfg = projects.apply_quick(projects.load_config(projects.ORIGINAL_CONFIG_PATH), harness_mode=mode)
        return cfg, server._quick_controls(cfg)

    def test_names_follow_the_mode(self):
        for mode, lead, scout in (("hybrid", "Attention Allocator", "Explorer"), ("tight", "Orchestrator", "Researcher")):
            cfg, quick = self.controls(mode)
            labels = {a["id"]: a["label"] for a in quick["agents"]}
            self.assertEqual((labels["chair"], labels["researcher"]), (lead, scout))
            self.assertEqual(agents_panel.title("strategist", cfg), lead)

    def test_agent_cards_show_each_organ_once_and_no_tight_roles(self):
        cfg, _ = self.controls("hybrid")
        with tempfile.TemporaryDirectory() as out:
            names = [r["name"] for r in agents_panel.agent_rows(out, {"active": []}, cfg)]
        self.assertEqual(len(names), len(set(names)), names)
        self.assertIn("Field Synthesizer", names)
        self.assertNotIn("Decomposer", names)

    def test_a_project_opens_while_an_agent_is_working(self):
        cfg, _ = self.controls("hybrid")
        with tempfile.TemporaryDirectory() as out:
            Path(out, "problem.tex").write_text("Goal", encoding="utf8")
            projects.save_config(out, cfg)
            beat = {"active": [{"call": "turn_researcher_j1_2", "started": 1}], "state": "running"}
            with patch("projects.heartbeat", return_value=beat), patch("projects.running", return_value=True):
                view = server.build_project_snapshot(out)
        self.assertIn("Explorer", str(view))

    def test_immune_shows_its_model(self):
        _, quick = self.controls("hybrid")
        immune = next(a for a in quick["agents"] if a["id"] == "immune")
        self.assertIsInstance(immune["model"], str)
        self.assertIn(immune["model"], quick["models"])

    def test_page_and_server_use_the_same_names(self):
        page = (Path(server.WEB_DIST).parent / "src/lib/roles.ts").read_text(encoding="utf8")
        names = dict(re.findall(r"^  (\w+): '([^']+)'", page.split("HYBRID_NAMES")[1].split("};")[0], re.M))
        for role, name in agents_panel.HYBRID_NAME.items():
            if role in names:
                self.assertEqual(names[role], name, role)


if __name__ == "__main__":
    unittest.main()
