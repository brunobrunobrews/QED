"""A Hybrid project saved by the Harness must be accepted by the program that runs it."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import server  # noqa: F401  (puts code/ on the path)
import projects
import yaml
from shared import settings, subprojects


class HybridLaunch(unittest.TestCase):
    def test_saved_hybrid_mode_reaches_the_pipeline(self):
        cfg = projects.apply_quick(projects.load_config(projects.ORIGINAL_CONFIG_PATH), harness_mode="hybrid")
        self.assertEqual(settings.research_mode(cfg), "hybrid")
        with tempfile.TemporaryDirectory() as folder:
            self.assertTrue(subprojects.enabled(folder, cfg))
            Path(folder, "config.yaml").write_text(yaml.safe_dump(cfg), encoding="utf8")
            # A missing problem file ends the run just after the settings are accepted.
            done = subprocess.run([sys.executable, str(Path(__file__).parents[1] / "code/pipeline.py"),
                                   "--input", str(Path(folder, "absent.tex")), "--output", str(Path(folder, "out")),
                                   "--config", str(Path(folder, "config.yaml"))],
                                  capture_output=True, text=True, encoding="utf8", errors="replace", timeout=90)
        self.assertNotIn("prover.mode must be", done.stdout + done.stderr)
        self.assertIn("absent.tex", done.stdout + done.stderr)


if __name__ == "__main__":
    unittest.main()
