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

    def test_start_accepts_the_question_in_place(self):
        # Three of these in one turn nearly stopped a live run.
        for text, question, extra in (
            ("start investigation Is Euler's bound tight?", "Is Euler's bound tight?", {}),
            ("start investigation: Is it so?\nIf not, why?", "Is it so?\nIf not, why?", {}),
            ("start investigation --track T1 Is it so?", "Is it so?", {"track": "T1"}),
            ("start investigation Is it so? --track T1", "Is it so?", {"track": "T1"}),
            ("start investigation --with @a\nIs it so?\nwhy: It matters.", "Is it so?", {"with": ["@a"], "why": "It matters."}),
            ("start investigation --track T1\nquestion: Is it so?", "Is it so?", {"track": "T1"}),
        ):
            verb, d = parse(text)
            self.assertEqual((verb, d["args"], d.get("question")), ("start", ["investigation"], question), text)
            for k, v in extra.items():
                self.assertEqual(d.get(k), v, text)
        verb, d = parse("start project --mode hybrid --independent --panel 2\nquestion: Q\ncontext: C\nsuccess: S")
        self.assertEqual((d["args"], d["mode"], d["panel"], d["question"], d["context"]), (["project"], "hybrid", "2", "Q", "C"))
        self.assertNotIn("question", parse("start investigation")[1])

    def test_documented_forms_are_unchanged(self):
        self.check("ask @a --wait\nIs it so?", ["@a"], "Is it so?", wait=True)
        self.check("ask a b\nIs it so?", ["a", "b"], "Is it so?")
        self.check("ask @a b\nIs it so?", ["@a", "b"], "Is it so?")
        self.check("post\n@a is right.", [], "@a is right.")
        self.check("post @a\nYes.", ["@a"], "Yes.")


if __name__ == "__main__":
    unittest.main()
