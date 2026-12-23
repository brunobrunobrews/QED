"""What the Synthesizer settles is settled, and nobody is offered it again."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

from hybrid import commands, initiative, loop, review, wakes
from shared import board
from store import jobs as db
from store import questions


class Curation(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.out = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.out / "problem.tex").write_text("Goal", encoding="utf8")
        self.cfg = {"decomposition": {"research": {"chair_led": True}}}
        wakes.initialize(self.out, self.cfg)
        db.write(self.out, "sitting", dict(db.read(self.out, "sitting"), serial=1))
        (self.out / "lemmas").mkdir()
        (self.out / "lemmas" / "lemmas.json").write_text(json.dumps([dict(id=i, ts="", author="researcher_j1", statement=i,
            status="verified", scope="general", kind="lemma", depends=[], independent=dict(verdict="VERIFIED", evidence="Argument."), source=dict(attempt=0, strategy="s"), note="") for i in ("L1", "L2")]))
        for n in range(1, 6):
            questions.add(self.out, "researcher_j1", f"Is claim {n} true?")

    def turn_row(self, key):
        row = db.enqueue(self.out, key, "turn", "orchestrator", dict(sources=[key], watch="synthesizer"), target="synthesizer")
        return dict(row, number=1, role="synthesizer", seat="synthesizer#1", watch="synthesizer")

    def leads(self):
        return [q for q in initiative.catalogue(self.out, board.read_all(self.out)) if q["status"] in ("open", "reopened")]

    async def test_decisions_count_however_they_are_written(self):
        reply = ("L1 settles two questions.\n\n```text\ndisposition Q1 resolved L1\nThe lemma states the same claim.\n\n"
                 "disposition Q2 duplicate Q1\nBoth ask the same.\n```\n\n- disposition Q3 superseded L1–L2 — A stronger result.\n\n"
                 "```qed\ndisposition Q4 resolved L2\nSettled.\ndisposition Q5 resolved L9\nNo such lemma.\n```\nClosing line.")
        row = self.turn_row("a")
        with patch("hybrid.loop.ask", new=AsyncMock(return_value=reply)) as ask:
            await loop.turn(self.out, self.cfg, None, row)
        db.save(self.out, row)
        self.assertEqual(ask.await_count, 1)
        self.assertEqual({q["id"]: q["status"] for q in questions.all_questions(self.out)},
                         {"Q1": "resolved", "Q2": "duplicate", "Q3": "superseded", "Q4": "resolved", "Q5": "open"})
        self.assertEqual([q["qid"] for q in self.leads()], ["Q5"])
        brief = db.read(self.out, "account")["statement"]
        self.assertIn("L1 settles two questions.", brief)
        self.assertIn("Closing line.", brief)
        self.assertNotIn("disposition", brief)
        self.assertEqual(row["state"], "done", "a refusal must not ask for a second reply that replaces the brief")
        again = self.turn_row("b")
        self.assertIn("Cite existing public messages", commands.prompt(self.out, self.cfg, again).split("# Reference")[0])

    async def test_the_synthesizer_can_have_two_conflicting_lemmas_reread(self):
        reply = ("L1 and L2 cannot both be right.\n\n```qed\nverify L1 --against L2\ndisposition Q1 resolved L2\nSettled.\n```\n"
                 "```text\nverify L2 --against L1\n```\n```qed\nverify\nstatement: X\nproof: Y\n```\nClosing line.")
        row = self.turn_row("a")
        with patch("hybrid.loop.ask", new=AsyncMock(return_value=reply)) as ask:
            await loop.turn(self.out, self.cfg, None, row)
        self.assertEqual((ask.await_count, row["state"]), (1, "done"), "the brief is written, so nothing waits for the Referees")
        self.assertIn("Closing line.", db.read(self.out, "account")["statement"])
        self.assertNotIn("--against", db.read(self.out, "account")["statement"])
        checks = [j for j in db.rows(self.out) if j["kind"] == "verify"]
        self.assertEqual([(j["data"]["args"], j["data"]["against"]) for j in checks], [(["L1"], "L2")])
        db.save(self.out, row)
        heard = commands.prompt(self.out, self.cfg, self.turn_row("b"))
        self.assertIn("already rereading L2 beside L1", heard)
        self.assertIn("Explorers verify lemmas", heard)

        db.save(self.out, dict(checks[0], state="done"))
        db.write(self.out, review.conflict(self.out, ["L1", "L2"])[1], dict(verdict="REEXAMINED"))
        again = self.turn_row("c")
        with patch("hybrid.loop.ask", new=AsyncMock(return_value="Brief.\n```qed\nverify L1 --against L2\n```")):
            await loop.turn(self.out, self.cfg, None, again)
        self.assertEqual(len([j for j in db.rows(self.out) if j["kind"] == "verify"]), 1)
        self.assertIn("neither has changed", str(again["conversation"]))

    async def test_ordinary_prose_is_not_a_decision(self):
        text = "Disposition Q1 remains open.\nThe disposition Q2 resolved L1 was wrong."
        self.assertEqual(commands.curation(text, []), (text, []))

    def test_a_posted_follow_up_is_the_same_question(self):
        board.post(self.out, "researcher_j1", "claim: A bound.\nopen_question: Is claim 1 true?", context=dict(research=True))
        self.assertEqual([q["qid"] for q in self.leads()], ["Q1", "Q2", "Q3", "Q4", "Q5"])

    async def test_probe_contract_can_evolve_with_the_missing_step(self):
        from hybrid import actions, method_watch
        from store import tracks, immune
        row = dict(id="a", role="researcher", target="researcher_j1", line="a", data={})
        async def act(command):
            return (await actions.execute(self.out, self.cfg, row, *commands.parse(command), "src"))[0]
        with self.assertRaisesRegex(ValueError, "plan"):
            await act("track open --exploratory\ntitle: Dual\ntarget: Translate\nkill: No distinction")
        first = await act("track open --exploratory\ntitle: Dual\ntarget: Translate\nkill: No distinction\nplan: Test a cut")
        self.assertTrue(first["exploratory"])
        with self.assertRaisesRegex(ValueError, "bridge"):
            await act("track bridge T1 verified\nSeems fine")
        edited = await act("track plan T1\nTest the cut")
        self.assertEqual(immune.target_revision("track",first), immune.target_revision("track",edited))
        method_watch.publish(self.out, dict(id="m",target="methodologist",data={}), "**UPDATE — change target**")
        new = await act("track plan T1 --new-step\nplan: Missing cut lemma\ntarget: New target\nbridge: Reduction\nleverage: Fewer cases\nkill: Counterexample")
        self.assertEqual(new["target"], "New target")
        self.assertFalse(new["exploratory"])
        self.assertEqual(new["history"][-1]["previous"]["target"], "Translate")
        self.assertNotEqual(immune.target_revision("track",first), immune.target_revision("track",new))
        updated = tracks.update_plan(self.out,"synthesizer","synthesizer","T1","Different wording")
        self.assertEqual(immune.target_revision("track",new), immune.target_revision("track",updated))
        self.assertTrue(any(r["event"].get("methodology") for r in db.rows(self.out,"wake")))
        changes = method_watch.review_context(self.out,self.cfg,[])["outcomes"]
        self.assertEqual(changes[-1]["contract_changes"][-1]["action"],"revise_plan")

    def test_methodologist_can_correct_earlier_advice_in_a_separate_conversation(self):
        from hybrid import method_watch
        m = dict(ts="2026-12-01 09:00:00", **{"from":"methodologist"}, to=["strategist"])
        messages = [dict(m, id=158, context={"methodology":True}, text="**UPDATE** Retire T1"),
                    dict(m, id=165, context={}, text="M158 relied on a bad witness.", reply_to=164),
                    dict(m, id=166, context={}, text="M158 private aside", to=["researcher_j2"])]
        outcome, = method_watch.advice_outcomes(messages, [], [], viewer="strategist")
        self.assertEqual([m["ref"] for m in outcome["follow_up"]], ["M165"])

    def test_letters_and_queue_ids_name_the_right_lead(self):
        sample = [q for q in self.leads() if q["qid"] in ("Q4", "Q1")][::-1]
        text = initiative.description(sample)
        self.assertIn("\nA (Q4) ", text)
        for reply, want in (("A OPEN\nx", "Q4"), ("Q1 OPEN\nx", "Q1"), ("Q2 OPEN\nx", None)):
            row = dict(data=dict(sample=sample, question=text))
            initiative.record_choice(row, reply)
            self.assertEqual(list(row.get("choices", {})), [q["key"] for q in sample if q["qid"] == want])

    async def test_each_track_keeps_its_own_plan(self):
        from store import tracks
        ids = [tracks.open_track(self.out, "researcher_j1", title=t, target="A", bridge="A gives the goal", kill_condition="K",
                                 plan=f"{t} chain")["id"] for t in ("Flows", "Discharging")]
        row = self.turn_row("c")
        with patch("hybrid.loop.ask", new=AsyncMock(return_value="Both need L3.\n```text\ntrack plan T1\nL1 verified.\nMissing: Q2.\n```")):
            await loop.turn(self.out, self.cfg, None, row)
        self.assertEqual([tracks.get(self.out, t)["plan"] for t in ids], ["L1 verified.\nMissing: Q2.", "Discharging chain"])
        state = questions.read_state(self.out)
        self.assertIn("Missing: Q2.", state)
        self.assertIn("Discharging chain", state)

    async def test_every_decision_in_a_shared_block_counts(self):
        from store import tracks
        tid = tracks.open_track(self.out, "researcher_j1", title="Flows", target="A", bridge="A gives the goal", kill_condition="K",
                                plan="Old")["id"]
        row = self.turn_row("d")
        answer = ("Q4 repeats Q1.\n```qed\ndisposition Q4 duplicate Q1\nSame question.\n\n"
                  f"track plan {tid}\n1. L1 holds.\n2. Missing: Q2.\ntrack assign Q2 {tid}\n```")
        with patch("hybrid.loop.ask", new=AsyncMock(return_value=answer)):
            await loop.turn(self.out, self.cfg, None, row)
        self.assertEqual([e.get("error") for e in row["conversation"][-1]["effects"]], [None] * 3)
        self.assertEqual(tracks.get(self.out, tid)["plan"], "1. L1 holds.\n2. Missing: Q2.")
        body = "post @all\nWe could write\ntrack plan T1\nand see."
        self.assertEqual(commands.extract(f"```qed\n{body}\n```")[1], [body])

    def test_presenting_an_inherited_antibody_wakes_immune_once(self):
        from store import immune, tracks
        born = immune.all_antibodies(self.out)
        self.assertEqual([a["id"] for a in born], ["A1", "A2", "A3", "A4"])
        wakes.initialize(self.out, self.cfg)
        self.assertEqual(len(immune.all_antibodies(self.out)), 4)     # Continue adds no copies
        tid = tracks.open_track(self.out, "researcher_j1", title="Finite cases for every n", target="Every n, not a small case",
                                bridge="B", kill_condition="K")["id"]
        tracks.update_bridge(self.out, "researcher_j1", "researcher", tid, status="verified", reason="Classical")
        for n in range(3):                       # a longer run would alarm Immune by itself
            job = db.enqueue(self.out, f"n{n}", "investigation", "harness", dict(question=f"n={n}?", track=tid), target="researcher_j2")
            db.save(self.out, dict(job, state="done", finished=job["created"] + 1, banked=["L1"]))
        def danger():
            return immune.danger_scan(self.out)["assessments"][0]
        self.assertEqual((danger()["next_stage"], danger()["matched_antibodies"]), (0, []))     # words alone never wake it
        immune.present(self.out, "synthesizer", tid, "A1", why="Only cases, no general step")
        self.assertEqual(danger()["next_stage"], 1)
        immune.mark_wake_issued(self.out, [(tid, danger()["revision"], 1)])
        immune.record_pass(self.out, "immune", tid, attempted="Looked", why="survived_probe", reopen_if="New bridge")
        self.assertTrue(immune.present(self.out, "strategist", tid, "A1", why="Again")["already_presented"])
        self.assertEqual(danger()["next_stage"], 0)

    async def test_a_refused_invitation_keeps_the_brief(self):
        row = self.turn_row("a")
        reply = "T1 needs a separation argument.\n\n```qed\nthread open discussion --with @researcher_j1\n```"
        with patch("hybrid.loop.ask", new=AsyncMock(return_value=reply)) as ask:
            await loop.turn(self.out, self.cfg, None, row)
        db.save(self.out, row)
        self.assertEqual((ask.await_count, row["state"]), (1, "done"))
        self.assertIn("separation argument", db.read(self.out, "account")["statement"])
        again = commands.prompt(self.out, self.cfg, self.turn_row("b"))
        self.assertIn("thread open discussion --with @researcher_j1: Write the message on the lines below the command.", again)

    def researcher(self, key, **data):
        job = db.enqueue(self.out, key, "investigation", "harness", dict(question="Q?", **data), target="researcher_j1")
        return dict(job, number=1, role="researcher", seat="researcher#1", state="running", started=1)

    async def test_a_finished_report_never_waits_for_a_filing_mistake(self):
        row = self.researcher("r1")
        reply = "The step holds for every face.\n\n```qed\ntrack bridge T9 plausible\n```"
        with patch("hybrid.loop.ask", new=AsyncMock(return_value=reply)):
            await loop.turn(self.out, self.cfg, None, row)
        db.save(self.out, row)
        self.assertEqual(row["state"], "done")
        self.assertIn("The step holds", [m for m in board.read_all(self.out) if "M" + str(m["id"]) == row["report_ref"]][0]["text"])
        self.assertIn("track bridge T9 plausible: ", commands.prompt(self.out, self.cfg, self.researcher("r2")))

    async def test_a_failing_check_is_answered_now_and_cannot_lose_the_report(self):
        row = self.researcher("r1")
        reply = "The step holds for every face.\n\n```qed\nask @nobody\nWhy?\n```"
        states = []
        with patch("hybrid.loop.ask", new=AsyncMock(return_value=reply)):
            for _ in range(8):
                await loop.turn(self.out, self.cfg, None, row)
                states.append(row["state"])
                if row["state"] != "ready":
                    break
        self.assertEqual((states[0], states[-1]), ("ready", "done"))
        self.assertTrue(row["report_ref"])

    def test_a_question_can_be_filed_in_either_order(self):
        from store import tracks
        tid = tracks.open_track(self.out, "researcher_j1", title="T", target="G", bridge="B", kill_condition="K")["id"]
        import asyncio
        from hybrid import actions
        row = dict(self.turn_row("a"), role="researcher", target="researcher_j1", watch="")
        asyncio.run(actions.execute(self.out, self.cfg, row, *commands.parse(f"track assign {tid} Q3"), "x"))
        self.assertEqual({q["id"]: q.get("track") for q in questions.all_questions(self.out)}["Q3"], tid)

    def test_assigned_attempts_tire_a_step_and_wake_a_dormant_immune(self):
        import time
        from store import immune, tracks
        tid = tracks.open_track(self.out, "researcher_j1", title="T", target="G", bridge="B", kill_condition="K")["id"]
        tracks.update_plan(self.out, "synthesizer", "synthesizer", tid, "Missing: fund every vertex.")
        cfg = {**self.cfg, "network": {"immune_cooldown_s": 0}}
        clock = [time.time() + 1]
        def assigned(n):
            clock[0] += 1
            m = board.post(self.out, f"researcher_j{n}", f"The budget, restated ({n}).", type="answer")
            job = db.enqueue(self.out, f"a{n}", "turn", "strategist", dict(question="Fund it", track=tid), target=f"researcher_j{n}")
            db.save(self.out, dict(job, state="done", created=clock[0], finished=clock[0], report_ref="M" + str(m["id"]), result=m["text"]))
        def seen():
            return next(a for a in immune.danger_scan(self.out, cfg)["assessments"] if a["target"] == tid)
        def probed():
            clock[0] += 1
            with patch("store.immune.time.time", return_value=clock[0]):
                immune.record_pass(self.out, "immune", tid, attempted="Looked", why="survived_probe", reopen_if="New step")
        for n in range(1, 4):
            assigned(n)
        self.assertEqual(tracks.views(self.out)[0]["step"]["attempts"], 3)
        self.assertIn("mutate/" + tid, [q["source"] for q in initiative.offer_pool(self.out, cfg, board.read_all(self.out), db.rows(self.out))])
        probed()
        self.assertEqual((seen()["danger"], seen()["wake_ready"]), (0.0, False))     # a probe answers for earlier work
        assigned(4), assigned(5)
        self.assertEqual((seen()["danger"], seen()["wake_ready"]), (2.0, False))
        assigned(6)
        first = seen()
        self.assertTrue(first["wake_ready"])                                        # three more, and the step has not moved
        self.assertEqual(len(first["circling"]["work"]), 3)
        row = db.enqueue(self.out, "imm", "turn", "harness", dict(watch="immune", evidence=[dict(targets=[first])]), target="immune")
        text = commands.prompt(self.out, cfg, dict(row, number=1, role="immune", seat="immune#1", watch="immune"))
        self.assertIn("The budget, restated (6).", text)
        self.assertIn("Only saying it again", text)
        probed()
        self.assertFalse(seen()["wake_ready"])                                      # looked at once, not over and over
        for n in range(7, 10):
            assigned(n)
        self.assertNotEqual(seen()["generation"], first["generation"])              # a second round is a new wake

    def test_an_older_project_receives_only_the_inherited_antibody_it_lacks(self):
        from store import immune
        (immune._base(self.out) / "research/hybrid/antibodies/A2.json").unlink()
        immune.inherit(self.out)
        born = immune.all_antibodies(self.out)
        self.assertEqual(sorted(a["epitope"] for a in born), sorted(e for e, _ in immune.INHERITED))
        self.assertEqual(len({a["id"] for a in born}), 4)

    def test_no_prompt_hints_at_the_proof_under_test(self):
        from shared import prompt_text
        root = Path(prompt_text.__file__).resolve().parents[2] / "prompts" / "hybrid"
        for path in root.glob("*.md"):
            self.assertNotIn("precolor", path.read_text(encoding="utf-8-sig").lower(), path.name)

    def immune_visit(self, key="imm"):
        from store import immune, tracks
        tid = tracks.open_track(self.out, "researcher_j1", title="T", target="G", bridge="G gives the theorem", kill_condition="K")["id"]
        row = db.enqueue(self.out, key, "turn", "harness", dict(watch="immune", evidence=[dict(targets=[dict(target=tid, revision="r", stage=0, next_stage=1)])]), target="immune")
        return tid, dict(row, number=1, role="immune", seat="immune#1", watch="immune", state="running", started=row["created"])

    async def test_a_visit_that_judges_nothing_is_asked_once_and_keeps_its_report(self):
        from store import tracks
        tid, row = self.immune_visit()
        text = commands.prompt(self.out, self.cfg, row)
        self.assertNotIn("No closing command is needed", text)
        self.assertEqual(text.count("Your Four Clean Exits"), 1)
        with patch("hybrid.loop.ask", new=AsyncMock(side_effect=["A new lemma about cycles.", f"```qed\ntrack bridge {tid} plausible\nG at once gives the theorem.\n```"])) as ask:
            await loop.turn(self.out, self.cfg, None, row)
            self.assertEqual(row["state"], "ready")
            self.assertIn(tid + ": its bridge is still untested", row["answers"][-1]["awaiting"])
            await loop.turn(self.out, self.cfg, None, row)
        self.assertEqual((ask.await_count, row["state"]), (2, "done"))
        self.assertEqual(tracks.get(self.out, tid)["bridge_status"], "plausible")
        self.assertIn("A new lemma about cycles.", db.read(self.out, "insights/" + row["id"])["statement"])

    async def test_immune_is_reminded_once_and_not_at_all_after_a_verdict(self):
        tid, row = self.immune_visit()
        with patch("hybrid.loop.ask", new=AsyncMock(return_value="Nothing to add.")) as ask:
            await loop.turn(self.out, self.cfg, None, row)
            await loop.turn(self.out, self.cfg, None, row)
        self.assertEqual((ask.await_count, row["state"]), (2, "done"))
        tid, row = self.immune_visit("imm2")
        seam = f"The bridge misses a case.\n\n```qed\nantibody opsonize {tid}\nepitope: The bridge assumes connectivity\nseverity: partial\nwitness: Two disjoint copies\n```"
        with patch("hybrid.loop.ask", new=AsyncMock(return_value=seam)) as ask:
            await loop.turn(self.out, self.cfg, None, row)
        self.assertEqual((ask.await_count, row["state"]), (1, "done"))

    def test_the_synthesizer_sees_which_bridges_nobody_judged(self):
        from store import tracks
        tid, _ = self.immune_visit()
        tracks.open_track(self.out, "researcher_j2", title="Probe", target="X", bridge="", plan="P", kill_condition="K", exploratory=True)
        self.assertEqual([t["track"] for t in tracks.untested_bridges(self.out)], [tid])
        self.assertIn("bridge: `none yet`", tracks.render_markdown(self.out))
        self.assertIn("G gives the theorem", commands.prompt(self.out, self.cfg, self.turn_row("a")).split("untested_bridges".replace("_", " ").capitalize())[1][:300])
        tracks.update_bridge(self.out, "synthesizer", "synthesizer", tid, status="plausible", reason="Direct")
        self.assertEqual(tracks.untested_bridges(self.out), [])


if __name__ == "__main__":
    unittest.main()
