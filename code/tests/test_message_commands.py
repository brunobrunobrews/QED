import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hybrid.commands import parse


class OneLineMessages(unittest.TestCase):
    def check(self, text, args, body, **opts):
        verb, d = parse(text)
        self.assertEqual((d["args"], d["body"]), (args, body), text)
        for k, v in opts.items():
            self.assertEqual(d.get(k), v, text)

    def test_text_may_follow_the_address(self):
        # Seen in a live run: three of these stopped the whole project.
        self.check("ask @strategist_1 Please check the paper's proof.", ["@strategist_1"], "Please check the paper's proof.")
        self.check("ask @strategist_1: Please check: is it so?", ["@strategist_1"], "Please check: is it so?")
        self.check("ask researcher_j2 For your work, check it.", ["researcher_j2"], "For your work, check it.")
        self.check("ask @a @b --wait Check this.\nAnd that.", ["@a", "@b"], "Check this.\nAnd that.", wait=True)

    def test_documented_forms_are_unchanged(self):
        self.check("ask @a --wait\nIs it so?", ["@a"], "Is it so?", wait=True)
        self.check("ask a b\nIs it so?", ["a", "b"], "Is it so?")
        self.check("ask @a b\nIs it so?", ["@a", "b"], "Is it so?")
        self.check("post\n@a is right.", [], "@a is right.")
        self.check("post @a\nYes.", ["@a"], "Yes.")


if __name__ == "__main__":
    unittest.main()
