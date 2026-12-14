"""The server starts from its launcher, with no PYTHONPATH (the tests set one)."""
import os
import subprocess
import sys
import unittest
from pathlib import Path

UI = Path(__file__).resolve().parent


class EntrypointTest(unittest.TestCase):
    def test_server_imports_without_pythonpath(self):
        env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
        done = subprocess.run([sys.executable, "-c", "import server, projects; projects.quick({})"],
                              cwd=UI, env=env, capture_output=True, text=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr[-2000:])


if __name__ == "__main__":
    unittest.main()
