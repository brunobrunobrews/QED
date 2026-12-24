"""The strategy map knows which agents worked on each route."""
import unittest
from unittest.mock import patch

import server  # noqa: F401  (puts code/ on the path)
import agent_map


def call(name, **activity):
    return {"call": name, "activity": activity} if activity else {"call": name}


class AgentMapTest(unittest.TestCase):
    def test_groups_calls_by_route(self):
        entries = [
            call("key_prover_a2_r1_p1"),
            call("key_prover_a2_r1_p1"),
            call("regulator_decide_a2_r1_p1"),
            call("strategy_judge_a1_ST1"),
            call("decomposer_create", handle="decomposer", attempt=2),
            call("strategist_1_map_ideate"),
            call("private_teacher_1a2b3c"),
        ]
        with patch.object(agent_map.strategies, "assignments", return_value={"1": "ST1", "2": "ST2"}):
            m = agent_map.agents("unused", entries)
        st2 = {a["handle"]: a for a in m["routes"]["ST2"]}
        # A prover's assignment stays its own address; other roles are addressed by role.
        self.assertEqual(st2["key_prover_a2_r1_p1"]["calls"], 2)
        self.assertEqual(st2["key_prover_a2_r1_p1"]["role"], "key_prover")
        self.assertIn("regulator", st2)
        self.assertIn("decomposer", st2)
        self.assertEqual(st2["decomposer"]["attempts"], [2])
        self.assertEqual([a["handle"] for a in m["routes"]["ST1"]], ["strategy_judge"])
        self.assertEqual({a["handle"] for a in m["family"]}, {"strategist_1", "synthesizer"})

    def test_proposers_plan_their_routes(self):
        plan = {"strategies": [{"id": "ST1", "proposed_by": "Strategist 2 and Strategist 3"}]}
        with patch.object(agent_map.strategies, "assignments", return_value={}), \
                patch.object(agent_map.strategies, "load_map", return_value=plan):
            m = agent_map.agents("unused", [call("strategist_2_map_ideate")])
        self.assertEqual([(a["handle"], a.get("proposed")) for a in m["routes"]["ST1"]],
                         [("strategist_2", True), ("strategist_3", True)])
        self.assertEqual([a["handle"] for a in m["family"]], ["strategist_2"])


if __name__ == "__main__":
    unittest.main()


class MentionKinds(unittest.TestCase):
    def test_roles_agents_and_groups_are_told_apart(self):
        import tempfile
        from shared import board
        with tempfile.TemporaryDirectory() as out:
            board.post(out, "orchestrator", "Check STEP2", to=["key_prover_a1_r1_p1"])
            cfg = {"decomposition": {"strategist": {"enabled": True, "count": 3}}}
            kinds = {m["name"]: m["kind"] for m in server._mentions(out, cfg)}
        self.assertEqual(kinds["literature_survey"], "role")
        self.assertEqual(kinds["strategy_judge"], "role")
        self.assertEqual(kinds["key_prover_a1_r1_p1"], "agent")
        self.assertEqual(kinds["provers"], "group")
        self.assertNotIn("strategist_4", kinds)



class AgentCount(unittest.TestCase):
    def test_retries_and_seats_are_one_agent_each_other_call_is_its_own(self):
        from agents_panel import agent_key
        keys = lambda entries, role: {agent_key(e, role) for e in entries}
        retry = [call("regulator_decide_a2_r1_p1", attempt=2)] * 2
        self.assertEqual(len(keys(retry, "regulator")), 1)
        attempts = [call("decomposer_create", attempt=3), call("decomposer_create", attempt=4)]
        self.assertEqual(len(keys(attempts, "decomposer")), 2)
        self.assertEqual(keys([call("turn_teacher_5"),call("turn_teacher_7")], "teacher"), {"teacher"})
        reviews = [call("private_teacher_aa"), call("private_teacher_bb")]
        self.assertEqual(len(keys(reviews, "teacher")), 2)
        seat = [call("strategist_chair_map"), call("hybrid_strategist_3")]
        self.assertEqual(len(keys(seat, "strategist")), 1)
        loose = [call("loose_prover_main_r1"), call("loose_prover_main_r2")]
        self.assertEqual(len(keys(loose, "loose_prover")), 1)
        same = [call("key_prover_a8_r3_p1"), call("hybrid_key_prover_x", address="key_prover_a8_r3_p1")]
        self.assertEqual(keys(same, "key_prover"), {"key_prover_a8_r3_p1"})
