"""Directed Board messages are marked read only once the call that saw them returns."""
import tempfile
import unittest

from shared import agent_runner
from shared import board


class DeliveryTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = tmp.name
        board.post(self.out, "human", "Check the boundary case first.", to=["detail_prover"])

    async def ask(self, reply):
        seen = []

        def answer(call):
            seen.append(call.get("instructions") or "")
            if isinstance(reply, Exception):
                raise reply
            return reply

        with agent_runner.use(agent_runner.Scripted({"detail_prover": answer})):
            try:
                await agent_runner.call({"provider": "claude"}, "Prove it.", self.out, {},
                                        call_name="detail_prover_a1_r1_p1")
            except RuntimeError:
                pass
        return seen[0]

    async def test_failed_call_gets_the_message_again(self):
        self.assertIn("Check the boundary case", await self.ask(RuntimeError("usage limit")))
        self.assertIn("Check the boundary case", await self.ask("done"))
        self.assertNotIn("Check the boundary case", await self.ask("done"))


class TornLineTest(unittest.TestCase):
    def test_a_post_after_a_cut_off_line_survives(self):
        with tempfile.TemporaryDirectory() as out:
            board.post(out, "human", "first")
            with open(board._paths(out)[0], "a", encoding="utf-8") as f:
                f.write('{"id": 2, "text": "cut of')
            board.post(out, "human", "after the crash")
            self.assertEqual([m["text"] for m in board.read_all(out)], ["first", "after the crash"])


if __name__ == "__main__":
    unittest.main()
