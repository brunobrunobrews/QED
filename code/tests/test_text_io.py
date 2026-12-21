"""Run files are UTF-8 whatever the locale: run.sh does not set PYTHONUTF8."""
import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UI = os.path.join(os.path.dirname(HERE), "ui")
MATH = "Let ∀ε>0, χ(G)≤4 — Kempe ⇒ ∎"

PROBE = r"""
import os, sys, tempfile, yaml
sys.path[:0] = [{here!r}, {ui!r}]
from modes.tight import prover as dp
import pipeline
import utils
d = tempfile.mkdtemp()
p = os.path.join(d, "x.md")
dp.write_file(p, {math!r})
assert dp.read_file(p) == {math!r}
os.makedirs(os.path.join(d, "prompts"))
with open(os.path.join(d, "prompts", "t.md"), "w", encoding="utf-8") as f:
    f.write("<<x>> " + {math!r})
assert dp.load_prompt(os.path.join(d, "prompts"), "t.md", x=1) == "1 " + {math!r}
assert pipeline.load_prompt(os.path.join(d, "prompts"), "t.md", x=1) == "1 " + {math!r}
assert utils.read_file(p) == {math!r}
y = os.path.join(d, "c.yaml")
with open(y, "w", encoding="utf-8") as f:
    f.write("note: " + {math!r} + "\n")
assert utils.load_config(y)["note"] == {math!r}
print("OK")
"""


class TextIO(unittest.TestCase):
    def test_round_trip_without_utf8_mode(self):
        env = {**os.environ, "PYTHONUTF8": "0", "PYTHONIOENCODING": "utf-8"}
        code = PROBE.format(here=HERE, ui=UI, math=MATH)
        r = subprocess.run([sys.executable, "-X", "utf8=0", "-c", code], env=env,
                           capture_output=True, text=True, encoding="utf-8")
        self.assertIn("OK", r.stdout, r.stderr[-2000:])


if __name__ == "__main__":
    unittest.main()
