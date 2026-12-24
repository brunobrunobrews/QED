"""A statement the work needs and nobody has proved. Disposable families only. No live providers."""
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from hybrid import actions
from hybrid import commands as cmd
from hybrid import initiative as i
from hybrid import review
from hybrid import wakes as dispatch
from shared import board
from shared import lemma_bank as bank
from store import assumptions, immune
from store import jobs as db
from store import map as research_map
from store import questions, tracks

BOUND = "Every critical graph with n vertices has at least 5n/3 edges."


class Assumed(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.out = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.out / "problem.tex").write_text("Every flat graph is 3-colorable.")
        self.cfg = {"decomposition": {"research": {"chair_led": True}, "strategist": {"count": 3}}}
        dispatch.initialize(self.out, self.cfg)
        db.write(self.out, "sitting", dict(serial=2, mode="hybrid", number=4))
        for title in ("Flows", "Cuts"):
            tracks.open_track(self.out, "strategist", title=title, target=title + " always work", bridge="Implies the theorem",
                              kill_condition="A counterexample", plan="First missing step: a bound.")
        self.row = dict(target="researcher_j1", role="researcher", id="turn", seat="researcher#1", line="work", data={})

    async def act(self, text, **row):
        verb, d = cmd.parse(text)
        return (await actions.execute(self.out, self.cfg, dict(self.row, **row), verb, d, "s/" + text))[0]

    async def check(self, text, verdict="VERIFIED", assumes=(), **data):
        with patch("shared.private_review.ask", new=AsyncMock(return_value=dict(verdict=verdict, reason="Because.", assumes=list(assumes)))) as referee:
            return await review.verify_claim(str(self.out), self.cfg, None, cmd.parse(text)[1] | data), referee

    async def referee(self, verdict="VERIFIED"):
        """Run the bridge checks that are waiting, and let the sensors read the answers."""
        jobs = [j for j in db.rows(self.out) if j["origin"].startswith("bridge/") and j["state"] == "ready"]
        for j in jobs:
            with patch("shared.private_review.ask", new=AsyncMock(return_value=dict(verdict=verdict, reason="Because."))) as asked:
                result = await review.verify_claim(str(self.out), self.cfg, None, dict(j["data"]))
            db.save(self.out, dict(j, state="done", result=result, finished=time.time()))
            self.asked = asked.await_args.args[5]
        dispatch.scan(self.out, self.cfg)
        return [j["data"]["track"] for j in jobs]

    def leads(self, kind):
        pool = i.offer_pool(self.out, self.cfg, board.read_all(self.out), db.rows(self.out))
        return [q for q in pool if q["source"].startswith(kind + "/")]

    async def assume(self, track="T1", statement=BOUND):
        return await self.act(f"assume --track {track}\nstatement: {statement}\nwhy: It beats the count.")

    async def test_one_entry_for_everything_that_waits(self):
        for bad in (f"assume\nstatement: {BOUND}", "assume --track T1\nwhy: It helps.",
                    "assume --track T1\nstatement: Every flat  graph is 3-colorable."):
            with self.assertRaises(ValueError):
                await self.act(bad)
        with self.assertRaisesRegex(ValueError, "assume --track T1"):
            questions.add(self.out, "researcher_j1", "Is the bound true?", track="T1")
            await self.act("disposition Q1 blocked Q1\nNeeds the bound.", role="synthesizer", target="synthesizer")
        self.assertEqual((await self.assume())["id"], "L1")
        again = await self.assume("T2")
        self.assertEqual((again["id"], again["needed_by"]), ("L1", ["T1", "T2"]))
        await self.act("disposition Q1 blocked L1\nIt asks for the bound.", role="synthesizer", target="synthesizer")
        self.assertEqual(questions.sync(self.out)[0]["status"], "blocked")
        row, = assumptions.open_ones(self.out)
        self.assertEqual((row["tracks"], row["questions"]), (["T1", "T2"], ["Q1"]))
        with self.assertRaisesRegex(ValueError, "Only its author"):
            await self.act("assume withdraw L1\nNo use.", target="researcher_j9")
        await self.act("assume withdraw L1\nNothing needs it.")
        self.assertEqual(questions.sync(self.out)[0]["status"], "reopened", "nothing may wait for a statement that is gone")
        self.assertEqual(assumptions.open_ones(self.out), [])

    async def test_a_refuted_statement_holds_nothing_back(self):
        await self.assume()
        questions.add(self.out, "researcher_j1", "Is the bound true?", track="T1")
        await self.act("disposition Q1 blocked L1\nIt asks for the bound.", role="synthesizer", target="synthesizer")
        await self.check("verify --depends L1\nstatement: Flat graphs work.\nproof: Count.")
        await self.check("verify L1\nproof: Here is a counterexample.", "REFUTED")
        self.assertEqual(questions.sync(self.out)[0]["status"], "reopened")
        self.assertEqual(self.leads("assumed"), [])
        self.assertEqual(bank.get(self.out, "L2")["status"], "verified", "an implication survives its premise")

    async def test_building_on_it_is_checked_as_an_implication(self):
        await self.assume()
        result, referee = await self.check("verify --depends L1\nstatement: Flat graphs work.\nproof: Count the edges.")
        self.assertEqual(result["assumes"], ["L1"])
        claim, deps = (referee.await_args.args[5][k] for k in ("statement", "verified_dependencies"))
        self.assertTrue(claim.startswith("Assume:\n- " + BOUND) and claim.endswith("Then:\nFlat graphs work."))
        self.assertEqual(deps, {}, "an assumed statement is never given to a Referee as a fact")
        self.assertEqual(research_map.query(self.out, "what-if", ["L1"])["follows"][0]["id"], result["bank_id"])
        with self.assertRaisesRegex(ValueError, "Only current verified"):
            await self.act("submit --depends L1\nproof: Done.")
        with self.assertRaisesRegex(ValueError, "assumes what it proves"):
            await self.check("verify L1 --depends L1\nproof: Clear.")

    async def test_the_pieces_become_one_whole_proof(self):
        with self.assertRaisesRegex(ValueError, "Use submit"):
            await self.check("verify --theorem\nproof: Everything is clear.")
        pool = lambda: [q for q in i.offer_pool(self.out, self.cfg, board.read_all(self.out), db.rows(self.out)) if q.get("whole")]
        self.assertEqual(pool(), [], "nothing to put together yet")
        await self.assume()
        lemma, _ = await self.check("verify\nstatement: The other case works.\nproof: Look.")
        few, = pool()
        for n in range(4):
            await self.check(f"verify\nstatement: Case {n} works.\nproof: Look.")
        lead, = pool()
        self.assertGreater(i.call(lead), i.call(few), "results that nobody has put together build its pull")
        self.assertLess(lead["pheromone"], i.THRONG_PHEROMONE_MIN, "one person writes it")
        self.assertEqual((lead["track"] if "track" in lead else "", i.side_of(lead)), ("", "whole"), "it is no track's own work")
        await self.check("verify --theorem --depends L1\nproof: One case is missing.", "INSUFFICIENT")
        self.assertEqual(assumptions.whole_proofs(self.out), [], "a draft with a gap is not a whole proof")
        self.assertIn("Because.\n\nOne case is missing.", assumptions.drafts_markdown(self.out), "but the next writer reads it")
        # The better draft uses more lemmas than the one that failed.
        proof, _ = await self.check(f"verify --theorem --depends L1,{lemma['bank_id']}\nproof: Both cases are done.")
        self.assertEqual([p["needs"] for p in assumptions.whole_proofs(self.out)], [["L1"]])
        text = (db.folder(self.out) / "WHOLE_PROOF.md").read_text("utf8")
        self.assertIn("Both cases are done.", text)
        self.assertNotIn("One case is missing.", text)
        row = db.enqueue(self.out, "n", "investigation", "harness", dict(sample=[lead], question=i.description([lead])), target="researcher_j5")
        self.assertIn("Both cases are done.", cmd.prompt(self.out, self.cfg, dict(row, role="researcher", seat="researcher#5", number=1)))
        db.save(self.out, dict(row, state="withdrawn"))
        self.assertIn(BOUND, questions.read_state(self.out).split("## Track Contracts")[0], "everyone reads what is missing")
        self.assertIn("from it alone", self.leads("assumed")[0]["track_tension"])
        proved, _ = await self.check(f"verify L1 --depends {lemma['bank_id']}\nproof: Now it is easy.")
        self.assertEqual((proved["bank_id"], proved["status"], bank.get(self.out, "L1")["kind"]), ("L1", "verified", "lemma"))
        self.assertEqual(self.leads("assumed"), [])
        self.assertIn(proof["bank_id"], pool()[0]["question"])
        self.assertIn("`submit`", questions.read_state(self.out))

    async def cases(self, text, answers):
        """Each Referee answers for the first marked words it finds in the claim or proof it was given."""
        async def ask(*args, **kwargs):
            material = args[5]
            verdict = next((v for mark, v in answers.items() if mark in str({k: v for k, v in material.items() if k != "verified_dependencies"})), "VERIFIED")
            return dict(verdict=verdict, reason="Judged " + verdict, assumes=[])
        with patch("shared.private_review.ask", new=ask):
            return await review.verify_claim(str(self.out), self.cfg, None, cmd.parse(text)[1])

    WHOLE = ("verify --theorem\nproof: Small or large, so every graph.\n"
             "case: Small flat graphs work.\nproof: Try them. SMALLPROOF\n"
             "case: Large flat graphs work.\nproof: Hope. LARGEPROOF\n"
             "case: Odd flat graphs work.")

    async def test_a_gap_stops_only_its_own_case(self):
        said = await self.cases(self.WHOLE, {"LARGEPROOF": "INSUFFICIENT"})
        small, large, odd = (c["id"] for c in said["cases"])
        self.assertEqual([c["status"] for c in said["cases"]], ["verified", "open", "open"])
        self.assertEqual(said["still_needs"], [large, odd])
        self.assertEqual({q["source"] for q in self.leads("assumed")}, {f"assumed/{large}", f"assumed/{odd}"}, "each open case draws people")
        text = (db.folder(self.out) / "WHOLE_PROOF.md").read_text("utf8")
        for part in ("Small or large", "SMALLPROOF", "LARGEPROOF", "Judged INSUFFICIENT", f"{small}, proved", f"{odd}, open"):
            self.assertIn(part, text)
        await self.cases(f"verify {large}\nproof: Now by induction.", {})
        self.assertEqual([p["needs"] for p in assumptions.whole_proofs(self.out)], [[odd]], "one case is repaired without the rest")
        await self.cases(f"verify {odd}\nproof: By parity.", {})
        self.assertIn("`submit`", questions.read_state(self.out))

    async def test_cases_that_do_not_cover_the_theorem_leave_nothing_behind(self):
        said = await self.cases(self.WHOLE, {"every graph.": "INSUFFICIENT"})
        self.assertEqual(said["verdict"], "INSUFFICIENT")
        self.assertEqual((assumptions.open_ones(self.out), assumptions.whole_proofs(self.out)), ([], []))
        self.assertIn("LARGEPROOF", assumptions.drafts_markdown(self.out), "the next writer still reads it")
        with self.assertRaisesRegex(ValueError, "above the first case"):
            await self.cases("verify --theorem\ncase: Small flat graphs work.", {})
        with self.assertRaisesRegex(ValueError, "neither verified"):
            await self.cases("verify --theorem\nproof: All.\ncase: New flat graphs work.\ncase: L99", {})
        self.assertEqual(assumptions.open_ones(self.out), [])

    async def test_a_case_may_name_what_the_bank_already_has(self):
        lemma, _ = await self.check("verify\nstatement: Small flat graphs work.\nproof: Look.")
        await self.assume()
        said = await self.cases(f"verify --theorem\nproof: Both kinds.\ncase: {lemma['bank_id']}\ncase: Large flat graphs work.\nuses: L2\nproof: Count.", {})
        self.assertEqual(said["cases"][0], dict(id=lemma["bank_id"], status="verified"))
        self.assertEqual(said["still_needs"], ["L2"], "a case proved from the bound needs only the bound")

    async def test_putting_it_together_rests_until_there_is_more(self):
        for n in range(3):
            await self.check(f"verify\nstatement: Case {n} works.\nproof: Look.")
        pool = lambda: [q for q in i.offer_pool(self.out, self.cfg, board.read_all(self.out), db.rows(self.out)) if q.get("whole")]
        lead, = pool()
        row = db.enqueue(self.out, "w", "investigation", "harness", dict(sample=[lead], question=i.description([lead])), target="researcher_j5")
        text = cmd.prompt(self.out, self.cfg, dict(row, role="researcher", seat="researcher#5", number=1))
        self.assertIn("Case 2 works.", text)
        self.assertIn("verify --theorem", text)
        db.save(self.out, dict(row, state="done", started=time.time(), finished=time.time() + 1, report_ref="M1"))
        self.assertEqual(pool(), [], "an attempt uses the pull up")
        with patch.object(bank.time, "time", return_value=time.time() + 5):
            await self.check("verify\nstatement: Case 9 works.\nproof: Look.")
        self.assertIn("1 verified result ", pool()[0]["track_tension"])

    async def test_what_is_missing_follows_the_checked_results(self):
        await self.assume()
        for given in ("L1", "L1"):
            await self.check(f"verify --theorem --depends {given}\nproof: Count.")
        other = await self.assume("T2", "Every critical graph is 2-connected.")
        await self.check(f"verify --theorem --depends L1,{other['id']}\nproof: Count twice.")
        needs = lambda: [p["needs"] for p in assumptions.whole_proofs(self.out)]
        self.assertEqual(needs(), [["L1"]], "a proof that needs more is no closer")
        await self.check(f"verify L1 --depends {other['id']}\nproof: Ears.")
        self.assertEqual(needs(), [[other["id"]]], "one gap was reduced to another")
        await self.check(f"verify {other['id']} --depends L1\nproof: Back again.")
        self.assertEqual(len(needs()), 1, "a circle proves nothing")
        self.assertTrue(needs()[0])

    async def test_a_bridge_is_verified_only_by_a_referee(self):
        dispatch.scan(self.out, self.cfg)
        said = await self.act("track bridge T1 verified\nIt is a standard reduction.")
        self.assertEqual(said["bridge_status"], "plausible", "one voice is not enough")
        dispatch.scan(self.out, self.cfg)
        self.assertEqual(sorted(await self.referee()), ["T1", "T1", "T2"], "the first wording, the fresh claim and the other track")
        self.assertEqual([tracks.get(self.out, t)["bridge_status"] for t in ("T1", "T2")], ["verified", "verified"])
        self.assertIn("achieved in full: ", self.asked["statement"])
        self.assertTrue(self.asked["statement"].endswith("Every flat graph is 3-colorable."))
        self.assertEqual({n for p in assumptions.whole_proofs(self.out) for n in p["needs"]}, {"T1", "T2"})
        self.assertEqual(await self.referee(), [], "each wording is checked once")
        with self.assertRaisesRegex(ValueError, "--against"):
            await self.act("track bridge T1 refuted\nI doubt it.")
        await self.act("track target T1 target: Fewer flows work")
        self.assertEqual(tracks.get(self.out, "T1")["bridge_status"], "untested")
        self.assertEqual([p["needs"] for p in assumptions.whole_proofs(self.out)], [["T2"]], "the old proof was about the old target")
        dispatch.scan(self.out, self.cfg)
        self.assertEqual(await self.referee("INSUFFICIENT"), ["T1"])
        track = tracks.get(self.out, "T1")
        self.assertEqual((track["phase"], track["bridge_status"]), ("probe", "untested"))
        self.assertIn("did not accept", track["bridge_note"])

    async def test_a_referee_names_what_a_result_only_assumes(self):
        result, _ = await self.check("verify\nstatement: Flat graphs work, provided " + BOUND + "\nproof: Count.", assumes=[BOUND, "Every flat graph is 3-colorable."], track="T1")
        self.assertEqual(result["assumes"], ["L2"], "the theorem itself is no assumption")
        row, = assumptions.open_ones(self.out)
        self.assertEqual((row["statement"], row["tracks"], row["results"]), (BOUND, ["T1"], [result["bank_id"]]))
        self.assertEqual(research_map.query(self.out, "what-if", ["L2"])["follows"][0]["id"], result["bank_id"])
        self.assertEqual(len(self.leads("assumed")), 1)

    async def test_its_pull_adds_up_and_tires_by_its_own_attempts(self):
        await self.assume()
        alone, = self.leads("assumed")
        await self.assume("T2")
        for n in range(3):
            q = questions.add(self.out, "researcher_j1", f"Does the bound hold in case {n}?", track="T2")
            await self.act(f"disposition {q['id']} blocked L1\nIt asks for the bound.", role="synthesizer", target="synthesizer")
        shared, = self.leads("assumed")
        self.assertGreater(shared["pheromone"], alone["pheromone"])
        self.assertGreater(i.call(shared), i.call(alone), "and it is heard in the choice between tracks")
        work = lambda n, **x: db.save(self.out, dict(db.enqueue(self.out, f"w{n}", "investigation", "harness",
            dict(sample=[shared], question=i.description([shared]), track=shared["track"]), target=f"researcher_j{n}"), started=time.time(), **x))
        work(5, state="running")
        beside, = self.leads("assumed")
        self.assertEqual(len(beside["active_neighbors"]), 1, "a second pair of hands is welcome")
        work(6, state="done", finished=time.time(), report_ref="M1")
        tired, = self.leads("assumed")
        self.assertLess(tired["freshness"], shared["freshness"])
        track = tracks.get(self.out, shared["track"])
        self.assertEqual(tracks.step_state(track, db.rows(self.out))["attempts"], 0, "not an attempt on the track's own step")
        with patch.object(immune, "matched_patterns", lambda out: {shared["track"]: [dict(id="A5", pattern="Circling")]}):
            self.assertEqual(self.leads("assumed")[0]["track_weight"], tired["track_weight"])

    async def test_a_restated_theorem_loses_its_pull(self):
        await self.assume()
        before, = self.leads("assumed")
        restates = next(a["id"] for a in immune.all_antibodies(self.out) if "restates" in a["epitope"])
        await self.act(f"antibody present L1 {restates}\nwhy: It is the theorem again.\nneeds: A mechanism.", role="synthesizer", target="synthesizer")
        after, = self.leads("assumed")
        self.assertLess(i.call(after), i.call(before) * 0.6)
        self.assertGreater(i.call(after), 0)
        self.assertIn("A mechanism.", after["note"])
        await self.act("antibody pass L1\nattempted: Compared both.\nwhy: survived_probe\nreopen_if: It changes.", role="immune", target="immune")
        self.assertEqual(i.call(self.leads("assumed")[0]), i.call(before))

    async def test_a_counterexample_goes_to_a_blind_referee(self):
        await self.assume()
        visit = dict(role="immune", target="immune", started=time.time(), data=dict(evidence=[dict(targets=[dict(target="L1")])]))
        self.assertTrue(immune.unjudged(self.out, visit))
        with self.assertRaisesRegex(ValueError, "witness"):
            await self.act("antibody challenge L1", **visit)
        for n, (verdict, status) in enumerate((("VERIFIED", "proposed"), ("INSUFFICIENT", "proposed"), ("REFUTED", "refuted"))):
            sent = await self.act(f"challenge L1\nwitness: The graph K4 number {n} breaks it.", **visit)
            job = db.job(self.out, sent["execution"])
            with patch("shared.private_review.ask", new=AsyncMock(return_value=dict(verdict=verdict, reason="Because.", assumes=[]))):
                await review.private_check(self.out, self.cfg, None, 1, "verify", job["data"])
            self.assertEqual(bank.get(self.out, "L1")["status"], status)
        self.assertEqual(immune.unjudged(self.out, visit), [])
        with self.assertRaisesRegex(ValueError, "still open"):
            await self.act("antibody challenge L1\nwitness: Again.", **visit)

    async def test_colleagues_are_told(self):
        await self.assume()
        lead, = self.leads("assumed")
        row = db.enqueue(self.out, "w", "investigation", "harness", dict(sample=[lead], question=i.description([lead]), track="T1"),
                         target="researcher_j5")
        text = cmd.prompt(self.out, self.cfg, dict(row, role="researcher", seat="researcher#5", number=1))
        self.assertIn("assumed_not_proved", text)
        self.assertIn("verify --theorem", text)
        self.assertIn(BOUND, text)


if __name__ == "__main__":
    unittest.main()
