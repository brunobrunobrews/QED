"""What the Synthesizer settles is settled, and nobody is offered it again."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

from hybrid import actions, commands, initiative, loop, review, wakes
from shared import board
from store import jobs as db
from store import questions
from store import tracks as track_store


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
        self.assertIn("L9 is not a message, question or Bank ID.", commands.prompt(self.out, self.cfg, again).split("# Reference")[0])

    def test_a_plan_that_loses_a_route_or_its_chain_leaves_the_fuller_one_in_view(self):
        t = track_store.open_track(self.out, "synthesizer", title="Charges", target="Every deficit is paid", bridge="Then nothing is left",
                                   kill_condition="A deficit nobody pays", plan="L1 gives A. First missing step: B.")
        def write(command):
            return actions._execute_track(self.out, self.cfg, dict(id="p", target="strategist", role="strategist"), commands.parse(command)[1], "s")
        kept = lambda: track_store.views(self.out)[0].get("fuller_plan", {}).get("plan", "")
        both = "L1 gives A. First missing step: B.\nDual: L2 gives C. First missing step: D."
        write("track plan T1\nL1 and L3 give A. First missing step: B, weaker.")
        self.assertEqual(kept(), "", "an ordinary update loses nothing")
        write("track plan T1\n" + both)
        self.assertIn("Did a route", str(write("track plan T1\nTry B on a small case next.")))
        self.assertEqual(kept(), both)
        self.assertIn("Dual: L2 gives C", track_store.render_markdown(self.out))
        lead = db.enqueue(self.out, "step", "investigation", "opportunities/x",
                          dict(question="?", track="T1", **{"missing-step": True}), target="researcher_j1")
        self.assertIn("Dual: L2 gives C", commands.prompt(self.out, self.cfg, dict(lead, number=1, role="researcher", seat="researcher#1")))
        write("track plan T1\nL1 gives A. First missing step: B.")
        self.assertEqual(kept(), both, "one of its two routes is still nowhere")
        track_store.open_track(self.out, "synthesizer", title="Dual", target="Every cut glues", bridge="Then flows glue",
                               kill_condition="A cut that never glues", plan="L2 gives C. First missing step: D.")
        self.assertEqual(kept(), "", "the second route has its own track")
        write("track plan T1\nTry B on a small case next.")
        self.assertIn("First missing step: B.", kept())
        write("track plan T1\nplan: Rest here.\nwhy: L4 shows B is false.")
        self.assertEqual(kept(), "")

    async def test_a_duplicate_track_is_merged_and_a_refusal_reaches_the_next_visit(self):
        route = dict(target="Some orientation counts", bridge="Then it colors", kill_condition="None counts")
        for title in ("Counting", "Counting again"):
            track_store.open_track(self.out, "researcher_j1", title=title, plan="First missing step: B.", **route)
        actions._execute_track(self.out, self.cfg, dict(target="synthesizer", role="synthesizer"), commands.parse("track assign Q1 T2")[1], "s")
        asked = db.enqueue(self.out, "ask", "turn", "strategist", dict(question="Close the duplicate."), target="synthesizer")
        with patch("hybrid.loop.ask", new=AsyncMock(return_value="Same route.\n\n```qed\ntrack close T2 T1\nSame target.\n```")):
            asked = dict(asked, number=1, role="synthesizer", seat="synthesizer#1")
            await loop.turn(self.out, self.cfg, None, asked)
        db.save(self.out, asked)
        visit = self.turn_row("a")
        self.assertIn("track close T4 duplicate T3 with the reason", commands.prompt(self.out, self.cfg, visit).split("# Reference")[0])
        reply = "Now merged.\n\n```qed\ntrack plan T1\nL1 gives A. First missing step: B.\ntrack close T2 duplicate T1\nSame target and step.\n```"
        with patch("hybrid.loop.ask", new=AsyncMock(return_value=reply)):
            await loop.turn(self.out, self.cfg, None, visit)
        first, second = track_store.views(self.out)
        self.assertEqual((first["phase"], second["phase"], second["superseded_by"]), ("probe", "retired", "T1"))
        self.assertEqual({q["id"]: q.get("track") for q in questions.all_questions(self.out)}["Q1"], "T1")
        self.assertIn("continues in T1", track_store.render_markdown(self.out))
        pool = initiative.offer_pool(self.out, self.cfg, board.read_all(self.out), db.rows(self.out))
        self.assertEqual([q["source"] for q in pool if q["source"].startswith("step/")], ["step/T1"])
        for role, command in (("researcher", "track close T1 duplicate T2\nx"), ("synthesizer", "track close T1 duplicate T2\nx"),
                              ("synthesizer", "track close T1 duplicate T1\nx")):
            with self.assertRaises(ValueError):
                actions._execute_track(self.out, self.cfg, dict(target=role, role=role), commands.parse(command)[1], "s")

    async def test_the_synthesizer_sees_the_field_when_a_colleague_asks_and_can_split_a_plan(self):
        route = dict(target="Every deficit is paid", bridge="Then nothing is left over", kill_condition="A deficit nobody pays")
        t = track_store.open_track(self.out, "researcher_j1", title="Charges", plan="L1 gives A. First missing step: B.", **route)
        self.assertNotIn("two_routes", track_store.views(self.out)[0])
        track_store.update_plan(self.out, "strategist", "strategist", t["id"],
                                "L1 gives A. First missing step: B.\nDual route: L2 gives C. First missing step: D.")
        row = db.enqueue(self.out, "ask", "turn", "strategist", dict(question="Is Q1 settled by L1?"), target="synthesizer")
        asked = commands.prompt(self.out, self.cfg, dict(row, number=1, role="synthesizer", seat="synthesizer#1"))
        for seen in ("Dual route: L2 gives C", "two_routes", '"statement": "L1"', "Is claim 1 true?"):
            self.assertIn(seen, asked)
        reply = ("The plan holds two routes.\n\n```qed\ntrack plan T1\nL1 gives A. First missing step: B.\n"
                 "track open\ntitle: Dual\ntarget: Every cut glues\nleverage: Few signatures\nbridge: Then flows glue\nkill: A cut that never glues\n"
                 "plan: L2 gives C. First missing step: D.\n```")
        row = self.turn_row("a")
        with patch("hybrid.loop.ask", new=AsyncMock(return_value=reply)):
            await loop.turn(self.out, self.cfg, None, row)
        first, second = track_store.views(self.out)
        self.assertEqual((first["plan"], second["plan"]), ("L1 gives A. First missing step: B.", "L2 gives C. First missing step: D."))
        self.assertFalse("two_routes" in first or "two_routes" in second)
        pool = {q["source"]: q for q in initiative.offer_pool(self.out, self.cfg, board.read_all(self.out), db.rows(self.out))}
        self.assertIn("step/" + second["id"], pool)
        self.assertEqual([b["id"] for b in initiative.untouched(self.out, db.rows(self.out)) if b["id"] == second["id"]], [second["id"]])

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

    def test_a_reason_beside_a_track_decision_is_read_like_one_below_it(self):
        for command, args, want in (
            ("track verdict T5 retire: M89 shows it can't work", "verdict T5 retire M89", dict(body="M89 shows it can't work")),
            ("track verdict T5 retire M89 and L27 show it", "verdict T5 retire M89", dict(body="M89 and L27 show it")),
            ("track verdict T5: retire because it's done", "verdict T5 retire", dict(body="because it's done")),
            ("track verdict T1 pivot It fails\ntitle: A", "verdict T1 pivot", dict(title="A", body="It fails\ntitle: A")),
            ("track bridge T5 verified [L27, M45]: it lifts", "bridge T5 verified L27 M45", dict(body="it lifts")),
            ("track bridge T5 plausible bridge: X gives Y", "bridge T5 plausible", dict(bridge="X gives Y")),
            ("track target T4 target: For every G", "target T4", dict(target="For every G")),
            ("track close T4 duplicate of T3: same step", "close T4 duplicate T3", dict(body="same step")),
        ):
            data = commands.parse(command)[1]
            self.assertEqual(data["args"], args.split(), command)
            self.assertEqual({k: data.get(k) for k in want}, want, command)

    def test_saying_how_a_target_gives_the_theorem_gives_a_new_track_its_bridge(self):
        def act(role, command):
            return actions._execute_track(self.out, self.cfg, dict(target=role, role=role), commands.parse(command)[1], "s")
        for title in ("Forcing", "Lifting", "Counting"):
            act("researcher", f"track open --exploratory\ntitle: {title}\ntarget: {title} holds\nkill: It fails\nplan: Test it")
        with self.assertRaisesRegex(ValueError, "no bridge yet"):
            act("immune", "track bridge T1 verified [L1]\nSeems fine")
        judged = act("immune", "track bridge T1 plausible [L1]\nForcing X contradicts L1, so no counterexample exists.")
        self.assertEqual((judged["bridge"], judged["bridge_status"], judged["bridge_refs"], judged["exploratory"]),
                         ("Forcing X contradicts L1, so no counterexample exists.", "plausible", ["L1"], False))
        self.assertIn("T1", [t["id"] for t in initiative.untouched(self.out, [])], "the branch now calls somebody")
        self.assertEqual(act("strategist", "track bridge T2: Lifting colors G.")["bridge_status"], "untested")
        self.assertEqual(act("immune", "track bridge T3 verified [L2]\nbridge: L2 colors G.")["bridge_status"], "plausible",
                         "only a blind Referee makes it verified")
        with self.assertRaisesRegex(ValueError, "after bridge:"):
            act("strategist", "track bridge T1: This needs another look.")
        self.assertEqual(track_store.get(self.out, "T1")["bridge"], judged["bridge"], "a remark never replaces a stated bridge")

    async def test_immune_hands_over_the_cases_a_target_leaves_out(self):
        track_store.open_track(self.out, "researcher_j1", title="Cycles", target="Cycles separate", bridge="", kill_condition="K",
                               plan="Test it", exploratory=True)
        row = dict(id="v", number=1, target="immune", role="immune", seat="immune", watch="immune", kind="turn", data=dict(question="Judge"))
        for n, command in enumerate((
            "track bridge T1 plausible\nWith a proof for graphs without such cycles, separation gives the theorem.",
            "propose\nquestion: Is every graph without a separating cycle colorable?\nwhy: T1 leaves it out\ntrack: T1",
        )):
            verb, data = commands.parse(command)
            await actions.execute(self.out, self.cfg, row, verb, data, f"v/{n}")
        self.assertEqual(track_store.get(self.out, "T1")["bridge_status"], "plausible")
        self.assertIn(("Is every graph without a separating cycle colorable?", "T1", "open"),
                      [(q["question"], q["track"], q["status"]) for q in questions.open_queue(self.out)])

    def test_a_plan_beside_its_command_is_read_like_one_below_it(self):
        plan = "L13’s bound isn't enough; prove |R|-8 \\le 0. Stop Q2/Q5."
        for command, want in (
            (f"track plan T1 {plan}", dict(body=plan)),
            (f"track plan T1: {plan}\nThen Q8.", dict(body=plan + "\nThen Q8.")),
            (f"track plan T1 --new-step {plan}", {"body": plan, "new-step": True}),
            (f"track plan T1 {plan} --new-step", {"body": plan, "new-step": True}),
            (f"track plan T1 plan: {plan}\ntarget: A", dict(plan=plan, target="A")),
            (f"track plan T1 {plan}\ntarget: A", dict(plan=plan, target="A")),
        ):
            verb, data = commands.parse(command)
            self.assertEqual((verb, data["args"]), ("track", ["plan", "T1"]))
            self.assertEqual({k: data.get(k) for k in want}, want, command)
        self.assertNotIn("new-step", commands.parse(f"track plan T1 {plan}")[1])
        self.assertEqual(commands.parse("track plan T1 --new-step\nA")[1], {"args": ["plan", "T1"], "body": "A", "new-step": True})

    def test_what_a_pattern_needs_is_its_own_field(self):
        data = commands.parse("antibody present T1 A6\nwhy: M1 and M2 stop there.\nneeds: A bound over all faces")[1]
        self.assertEqual((data["why"], data["needs"]), ("M1 and M2 stop there.", "A bound over all faces"))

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
        self.assertEqual([a["id"] for a in born], ["A1", "A2", "A3", "A4", "A5"])
        wakes.initialize(self.out, self.cfg)
        self.assertEqual(len(immune.all_antibodies(self.out)), 5)     # Continue adds no copies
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

    def test_news_that_arrives_while_the_synthesizer_writes_is_still_news(self):
        import time
        from store import tracks
        for q in questions.all_questions(self.out):
            db.write(self.out, "questions/" + q["key"], dict(q, created=1.0))
        news = lambda: {k: v for k, v in questions.curation_delta(self.out, self.cfg).items() if k in ("track_shifts", "uncurated_questions")}
        began = time.time()
        time.sleep(0.02)
        tid = tracks.open_track(self.out, "researcher_j1", title="T", target="G", bridge="B", kill_condition="K")["id"]
        questions.add(self.out, "researcher_j2", "Does the new route reach n = 7?")
        questions.flag_state_stale(self.out, "researcher_j2", "The brief misses the new route")
        questions.write_state(self.out, "The brief.", seen_at=began)
        self.assertIn(tid, str(news()))
        self.assertEqual(news()["uncurated_questions"], ["Q6"])
        self.assertEqual(len(db.read(self.out, "field")["stale_flags"]), 1)
        questions.write_state(self.out, "The brief, with the route.", seen_at=time.time())
        self.assertNotIn(tid, str(news()))
        self.assertEqual(db.read(self.out, "field")["stale_flags"], [])
        time.sleep(0.02)
        tracks.update_plan(self.out, "synthesizer", "synthesizer", tid, "Missing: X.")      # its own edits are not news for it
        tracks.update_target(self.out, "synthesizer", "synthesizer", tid, target_text="A sharper G", reason="Sharper")
        self.assertNotIn(tid, str(news()))

    def test_the_account_lasts_until_it_is_rewritten(self):
        import asyncio
        import time
        from hybrid import actions
        from hybrid import wakes as dispatch
        row = lambda n: dict(self.turn_row(f"s{n}"), role="synthesizer", target="synthesizer", watch="synthesizer", started=time.time())
        wake = lambda: {k: v for k, v in questions.curation_delta(self.out, self.cfg).items() if k in ("divergence", "needs_curation")}
        def reply(n, text):
            time.sleep(0.02)
            turn = row(n)
            plain, blocks = commands.curation(*commands.extract(text))
            got = [asyncio.run(actions.execute(self.out, self.cfg, turn, *commands.parse(b), f"{n}/{i}"))[0] for i, b in enumerate(blocks)]
            dispatch.publish(self.out, turn, plain)
            return got
        account = lambda: db.read(self.out, "account")
        reply(1, "L120 settles the case without quads.")
        reply(2, "L185 is assumed.")
        self.assertEqual(questions.notes(self.out, account()), ["L120 settles the case without quads.", "L185 is assumed."])
        # Two commands in one block stay two commands, and a line such as "plan:" is part of the account.
        saved, _ = reply(3, "Rewrote the account.\n```qed\nstate\nL120 with L185 settles T1.\nplan: quads remain.\nplan: then done.\n\ntrack assign Q3 T1\n```") \
            if self.with_track() else ()
        self.assertEqual(saved["no_longer_named"], [])
        before = wake()
        for n in (4, 5):
            reply(n, f"News {n}.")
        state = questions.read_state(self.out)
        self.assertIn("L120 with L185 settles T1.\nplan: quads remain.\nplan: then done.", state)
        self.assertIn("News 5.", state)
        self.assertNotIn("News 4.", state)
        self.assertEqual(questions.notes(self.out, account()), ["Rewrote the account.", "News 4.", "News 5."])
        self.assertEqual(wake(), before, "a longer account changes nothing about when the Synthesizer wakes")
        reply(6, "PASS")
        self.assertIn("L120 with L185", questions.read_state(self.out))
        saved, = reply(7, "```qed\nstate\nL185 is what is left.\n```")
        self.assertEqual(saved["no_longer_named"], ["L120", "T1"])
        self.assertEqual(account()["left_out"], ["L120 with L185 settles T1."])
        self.assertNotIn("News 5.", questions.read_state(self.out))
        text = commands.prompt(self.out, self.cfg, row(8))
        self.assertIn("left_out", text.split("inputs", 1)[-1])
        with self.assertRaisesRegex(ValueError, "stays as it is"):
            reply(9, "```qed\nstate\n```")
        self.assertIn("L185 is what is left.", questions.read_state(self.out))

    def with_track(self):
        from store import tracks
        return tracks.open_track(self.out, "researcher_j1", title="T", target="G", bridge="B", kill_condition="K")

    def test_every_finished_report_reaches_the_synthesizer(self):
        import time
        questions.write_state(self.out, "Brief.", seen_at=time.time() - 5)
        for n in range(14):
            db.save(self.out, dict(db.enqueue(self.out, f"r{n}", "investigation", "harness", dict(question="Q"), target=f"researcher_j{n}"),
                                   state="done", started=1, finished=time.time() + n / 1000, report_ref=f"M9{n:02}", result=f"Finding number {n}."))
        text = commands.prompt(self.out, self.cfg, dict(self.turn_row("s"), role="synthesizer", target="synthesizer", watch="synthesizer"))
        self.assertIn("Finding number 13.", text)
        self.assertIn("Finding number 2.", text)
        self.assertIn("M900", text)      # older ones are named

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
        self.assertTrue(0 < seen()["danger"] < seen()["threshold"])
        self.assertFalse(seen()["wake_ready"])
        assigned(6)
        first = seen()
        self.assertGreaterEqual(first["danger"], first["threshold"])
        self.assertTrue(first["wake_ready"])                                        # three more, and the step has not moved
        self.assertEqual(len(first["circling"]["work"]), 3)
        row = db.enqueue(self.out, "imm", "turn", "harness", dict(watch="immune", evidence=[dict(targets=[first])]), target="immune")
        text = commands.prompt(self.out, cfg, dict(row, number=1, role="immune", seat="immune#1", watch="immune"))
        self.assertIn("The budget, restated (6).", text)
        self.assertIn("Only saying it again", text)
        self.assertIn("signs of progress", text)
        self.assertIn("attempts that keep reaching the same gap", text)
        self.assertIn("A clash inside a proof by contradiction is the goal", text)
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
        self.assertEqual(len({a["id"] for a in born}), 5)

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
