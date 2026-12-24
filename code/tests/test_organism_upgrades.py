"""Tests for the 4 organism upgrades from the Grotzsch autopsy:
1. Track attribution on ask/start, blocking ask @verifier, synaptic wake summation, policy-refusal recovery, STATE.md heading cleanup.
2. Track-native Horizontal Gene Transfer in discovery.py.
3. Living Counterexample Petri Dish (harvesting + zero-token screening in review.py).
4. Polya reflex (mutate/T# standing lead in initiative.py).
"""
from __future__ import annotations

from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import AsyncMock, patch

from kernel.runtime import ModelRunnerError, UsageLimitError
from shared import agent_workspace
from store import questions
from hybrid import actions, commands as cmd, discovery, events as network_events, initiative, loop, mail, review, wakes
from shared import agent_runner, board, lemma_bank as bank
from store import immune as immune_store, jobs as db, petri as petri_store, tracks as track_store


def _cfg():
    return {
        "prover": {"mode": "hybrid"},
        "decomposition": {
            "lemma_bank": {"enabled": True, "independent_verify": True},
            "parallel": {"max_concurrent_agents": 4},
            "strategist": {"enabled": True, "count": 3},
            "research": {"chair_led": True, "adversarial": True},
        },
    }


class OrganismUpgradesTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = Path(self.tmp.name)
        (self.out / "problem.tex").write_text("Every triangle-free planar graph is 3-colorable.\n", encoding="utf8")
        self.cfg = _cfg()
        db.write(self.out, "sitting", dict(mode="hybrid", serial=1, cursor=0, waiting=""))
        for seat, role, addr in (
            ("strategist#1", "strategist", "strategist"),
            ("synthesizer#1", "synthesizer", "synthesizer"),
            ("researcher#1", "researcher", "researcher_j1"),
            ("researcher#2", "researcher", "researcher_j2"),
            ("strategist_1#1", "strategist_1", "strategist_1"),
            ("strategist_2#1", "strategist_2", "strategist_2"),
        ):
            db.write(self.out, "roster/" + db.key(seat), dict(seat=seat, role=role, address=addr))

    def tearDown(self):
        self.tmp.cleanup()

    def _row(self, role="strategist", target="strategist", kind="turn", number=1, line=1):
        return dict(id="I" + "a" * 24, role=role, target=target, seat=f"{role}#1", kind=kind, number=number, line=line, data={})

    async def test_blocks_ask_to_blind_referee_and_infers_track_on_start_and_ask(self):
        t1 = track_store.open_track(
            self.out, "researcher_j1",
            title="Pentagon reduction", target="Reducible pentagon",
            leverage="Local coloring swaps", bridge="Euler count forces pentagon",
            kill_condition="Realizable exception", plan="Prove 4-deg3 pentagon reducible.",
        )
        # 1. ask @detailed_verifier is rejected cleanly.
        with self.assertRaises(ValueError) as ctx:
            await actions.execute(
                self.out, self.cfg, self._row(),
                *cmd.parse("ask @detailed_verifier\nPlease verify M62."),
                "s/ref",
            )
        self.assertIn("Blind Referees", str(ctx.exception))

        # 2. start investigation with "Track: T1" in prose (no --track flag) auto-infers track=T1.
        rec, _ = await actions.execute(
            self.out, self.cfg, self._row(),
            *cmd.parse("start investigation --with @researcher_j1\nquestion: Track: T1 Question: Does 2-swap close 2222?"),
            "s/start1",
        )
        job = db.job(self.out, rec["id"])
        self.assertEqual(job["data"].get("track"), t1["id"])

        # 3. Bare prose mention (no Track: T1 header) is NOT guessed by regex — Messenger decides!
        await actions.execute(
            self.out, self.cfg, self._row(),
            *cmd.parse("ask @researcher_j1\nTest whether T1's pentagon reduction handles 2222."),
            "s/ask1",
        )
        await actions.execute(
            self.out, self.cfg, self._row(),
            *cmd.parse("ask @researcher_j2\nForget T1, try a completely new algebraic route."),
            "s/ask2",
        )
        wakes.route(self.out, self.cfg)
        t_j1 = next(j for j in db.rows(self.out) if j["kind"] == "turn" and j["target"] == "researcher_j1")
        t_j2 = next(j for j in db.rows(self.out) if j["kind"] == "turn" and j["target"] == "researcher_j2")
        self.assertIsNone(t_j1["data"].get("track"))
        self.assertIsNone(t_j2["data"].get("track"))

        # Messenger classifies t_j1 -> T1 and t_j2 ("Forget T1...") -> null, and caches each decision.
        messenger_calls = []
        async def fake_messenger(**kw):
            messenger_calls.append(kw["call_name"])
            q = kw["prompt"]
            return '{"track": null}' if "Forget T1" in q else '{"track": "T1"}'

        with agent_runner.use(fake_messenger):
            wakes.seat(self.out, t_j1)
            wakes.seat(self.out, t_j2)
            self.assertEqual(await mail.classify_track(self.out, self.cfg, None, t_j1), t1["id"])
            self.assertEqual(await mail.classify_track(self.out, self.cfg, None, t_j2), "")
            # Second call is a cache hit (no repeat Messenger call).
            self.assertEqual(await mail.classify_track(self.out, self.cfg, None, t_j1), t1["id"])
        self.assertEqual(len(messenger_calls), 2)
        self.assertEqual(t_j1["data"].get("track"), t1["id"])
        self.assertIsNone(t_j2["data"].get("track"))

        # Completing the Messenger-classified turn increments tracks.views used_total AND feeds immune.danger_scan!
        now = time.time()
        db.save(self.out, dict(t_j1, state="done", started=now, finished=now + 1))
        db.save(self.out, dict(t_j2, state="done", started=now, finished=now + 1))
        view = track_store.views(self.out)[0]
        self.assertEqual(view["used_total"], 1)
        scan = immune_store.danger_scan(self.out)
        self.assertGreaterEqual(scan["assessments"][0]["breakdown"]["turns_on"], 1)
        # What the Orchestrator asked is an attempt at the step, and a first attempt is healthy.
        self.assertEqual((view["step"]["attempts"], scan["assessments"][0]["breakdown"]["stalled_turns"]), (1, 0))

    async def test_synaptic_summation_coalesces_sibling_ask_answers(self):
        # Strategist sends 2 sibling asks in the same sitting execution Iaaa...
        sitting_row = self._row()
        m1, _ = await actions.execute(self.out, self.cfg, sitting_row, *cmd.parse("ask @researcher_j1\nCheck alpha."), "s/a1")
        m2, _ = await actions.execute(self.out, self.cfg, sitting_row, *cmd.parse("ask @researcher_j2\nCheck beta."), "s/a2")
        wakes.route(self.out, self.cfg)
        j1 = next(j for j in db.rows(self.out) if j["target"] == "researcher_j1")
        j2 = next(j for j in db.rows(self.out) if j["target"] == "researcher_j2")
        # Reply 1 finishes while j2 is still running -> held for sibling summation!
        db.save(self.out, dict(j1, state="done", finished=time.time()))
        board.post(self.out, "researcher_j1", "Alpha holds.", to=["strategist"], reply_to=int(m1[1:]), type="answer", context={"verb": "reply"})
        wakes.route(self.out, self.cfg)
        ready_mid = list(wakes.ready(self.out, self.cfg, board.read_all(self.out), {j2["id"]}))
        self.assertFalse(any(j["target"] == "strategist" for j in ready_mid))
        # Once j2 finishes and replies, BOTH answers coalesce into ONE strategist sitting!
        db.save(self.out, dict(j2, state="done", finished=time.time()))
        board.post(self.out, "researcher_j2", "Beta holds.", to=["strategist"], reply_to=int(m2[1:]), type="answer", context={"verb": "reply"})
        wakes.route(self.out, self.cfg)
        ready_end = list(wakes.ready(self.out, self.cfg, board.read_all(self.out), set()))
        strat_sittings = [j for j in ready_end if j["target"] == "strategist"]
        self.assertEqual(len(strat_sittings), 1)
        self.assertEqual(len(strat_sittings[0]["data"]["events"]), 2)

    async def test_policy_refusal_routes_once_to_actual_author(self):
        original = board.post(self.out,"researcher_j1","Private question",to=["researcher_j2"],type="question")
        job = db.enqueue(self.out, "inv/p1", "turn", "researcher_j1",
                         dict(message=original["id"], message_from="researcher_j1", question=original["text"]),
                         target="researcher_j2")
        job.update(number=1, role="researcher", seat="researcher#2", state="running", started=time.time())
        err = ModelRunnerError("codex", "turn_failed", "Invalid prompt: flagged for usage policy.")
        with patch("hybrid.loop.ask", new=AsyncMock(side_effect=err)) as ask:
            await loop.run_one(self.out, self.cfg, None, "", {}, None, job)
        ask.assert_awaited_once()
        self.assertEqual(job["state"],"failed")
        loop.request_revision(self.out, job)
        messages = board.read_all(self.out)
        self.assertEqual(len(messages),2)
        self.assertEqual(messages[-1]["to"],["researcher_j1"])
        self.assertNotIn("Private question",messages[-1]["text"])
        wakes.route(self.out,self.cfg)
        response = next(j for j in db.rows(self.out) if j["target"] == "researcher_j1")
        response.update(number=2)
        loop.request_revision(self.out,response)
        self.assertEqual(board.read_all(self.out)[-1]["to"],["human"])

    async def test_generated_prompt_refusal_does_not_replay_on_continue(self):
        j = db.enqueue(self.out,"sitting/1","turn","orchestrator",dict(question="Programme update"),target="strategist")
        j.update(number=3,role="strategist",seat="strategist#1",state="running")
        with patch("hybrid.loop.perform",new=AsyncMock(side_effect=ModelRunnerError("codex","invalid_prompt","Declined"))):
            await loop.run_one(self.out,self.cfg,None,"",{},None,j)
        self.assertEqual(board.read_all(self.out)[-1]["to"],["human"])
        wakes.recover_failed_turn(self.out,db.rows(self.out))
        self.assertEqual(db.rows(self.out,"wake"),[])

    async def test_quota_brake_reaches_supervisor(self):
        j=db.enqueue(self.out,"brake","investigation","harness",{},target="researcher_j1")
        j.update(number=1,role="researcher",state="running")
        with patch("hybrid.loop.perform",new=AsyncMock(side_effect=UsageLimitError("codex","quota_brake","Brake"))):
            with self.assertRaises(UsageLimitError):
                await loop.run_one(self.out,self.cfg,None,"",{},None,j)
        self.assertNotIn(j["state"],db.FINAL)

    async def test_automatic_evidence_is_public_and_provisional(self):
        entry = bank.add(self.out,"researcher_j1","Every square is even.",0,0,0)
        bank.independent_result(self.out,entry,"VERIFIED","Correct.","Count four.",{})
        board.post(self.out,"researcher_j1","Proof using L1.",context=dict(research=True))
        board.post(self.out,"researcher_j1","Private note",to=["researcher_j2"],context=dict(research=True))
        data=dict(statement="Example", proof="Use M1.")
        with patch("shared.private_review.check_claim",new=AsyncMock(return_value=("VERIFIED","Yes"))) as check:
            result = await review.verify_claim(self.out,self.cfg,None,data)
            self.assertEqual(check.await_args.args[-1],{"L1":entry["statement"]})
            self.assertIn("Proof using L1.",check.await_args.args[-2])
            self.assertNotIn("researcher_j1",check.await_args.args[-2])
            self.assertEqual(bank.get(self.out,result["bank_id"])["depends"],["L1"])
            with self.assertRaisesRegex(ValueError,"not public"):
                await review.verify_claim(self.out,self.cfg,None,dict(data,proof="Use M2."))
            check.assert_awaited_once()

    def test_current_bank_overlay_does_not_consume_changes(self):
        entry = bank.add(self.out,"researcher_j1","Every square is even.",0,0,0)
        questions.write_state(self.out,"L1 was pending at the last reading.")
        bank.independent_result(self.out,entry,"VERIFIED","Correct.","Count four.",{})
        questions.refresh_verdicts(self.out,bank.load(self.out))
        for text in (questions.read_state(self.out),questions.state_path(self.out).read_text("utf8")):
            self.assertIn("Verified · L1",text)
            self.assertNotIn("Proposed · L1",text)
            self.assertEqual(text.count("BANK_STATUS:START"),1)
        self.assertEqual(questions.curation_delta(self.out,self.cfg)["new_verified"],["L1"])

    def test_overdue_methodologist_precedes_ordinary_work(self):
        j=db.enqueue(self.out,"watch/efficiency","turn","orchestrator",dict(watch="methodologist"),target="methodologist")
        db.save(self.out,dict(j,created=time.time()-301))
        db.enqueue(self.out,"new","investigation","strategist",{},target="researcher_j1")
        candidate=next(wakes.ready(self.out,self.cfg,[],{}))
        self.assertEqual(candidate["id"],j["id"])
        self.assertTrue(wakes.overdue_review(candidate))

    def test_strip_empty_headings_cleans_state_md(self):
        raw = "### STATE.md — Proof state\n\nT1 holds.\n\n### Track plans\n\n\n### Queue assignments\n\n### Material connection\n\n**Status:** Open."
        cleaned = wakes._strip_empty_headings(raw)
        self.assertNotIn("### Track plans", cleaned)
        self.assertNotIn("### Queue assignments", cleaned)
        self.assertIn("### Material connection", cleaned)
        self.assertIn("**Status:** Open.", cleaned)
        nested = "# UPDATE\n\n## Track One\n### Evidence\nL1\n\n## Track Two\n### Evidence\nL2"
        for title in ("# UPDATE","## Track One","## Track Two"):
            self.assertIn(title,wakes._strip_empty_headings(nested))

    def test_track_native_gene_transfer_in_discovery(self):
        t1 = track_store.open_track(
            self.out, "researcher_j1",
            title="Primal pentagons", target="Extend 2222 coloring",
            leverage="Kempe swaps", bridge="Forces reducible pentagon",
            kill_condition="Unavoidable exception", plan="Step 1: resolve 2222 pattern.",
        )
        t2 = track_store.open_track(
            self.out, "researcher_j2",
            title="Dual cut signing", target="Balanced mod-3 signs",
            leverage="4-cut uncrossing", bridge="Mod-3 flow integrates to 3-coloring",
            kill_condition="Cut counterexample", plan="Step 1: uncross 4-cuts.",
        )
        # Verified lemma from T2 enters Bank without any manual checkpoint/resume_when.
        item = bank.add(self.out, "researcher_j2", "Crossing 4-cuts partition terminals into pairs.", 1, 1, 1)
        bank.independent_result(self.out, item, "VERIFIED", "Sound.", "Submodularity proof.", {})
        job = db.enqueue(self.out,"t2-proof","investigation","harness",dict(track=t2["id"]),target="researcher_j2")
        db.save(self.out,dict(job,state="done",banked=[item["id"]]))
        board.post(self.out,"researcher_j2","Report",context=dict(research=True,execution=job["id"]))
        old = db.enqueue(self.out,"old-report","investigation","strategist",dict(question="Track: T1\nQuestion: Why?"),target="researcher_j1")
        db.save(self.out,dict(old,state="done",report_ref="M2"))
        board.post(self.out,"researcher_j1","Pre-upgrade report",context=dict(research=True))
        pairs = discovery.packet(self.out, network_events.records(self.out))
        self.assertFalse(any(p["interest"]=="track/T1" and p["source"]=="M2" for p in pairs))
        self.assertFalse(any(p["interest"]=="track/T2" and p["source"] in ("M1","L1") for p in pairs))
        self.assertTrue(any(p["interest"]=="track/T1" and p["source"]=="M1" for p in pairs))
        t1_pairs = [p for p in pairs if p["interest"] == "track/" + t1["id"] and p["source"] == item["id"]]
        self.assertEqual(len(t1_pairs), 1)
        # Connect it via Synthesizer and confirm offer appears, then invalidates when T1 moves to a new step!
        synth_row = dict(self._row("synthesizer", "synthesizer"), watch="synthesizer", comparisons=pairs)
        cid = network_events.connect(
            self.out, synth_row,
            dict(args=[t1_pairs[0]["id"]], why="Dual 4-cut parity translates directly to 2222 boundary constraints.",
                 test="Test whether T2's 4-cut parity rules out T1's 2222 coloring."),
        )
        offers = list(discovery.offers(self.out, board.read_all(self.out), network_events.records(self.out)))
        self.assertTrue(any(o["connection"] == cid for o in offers))
        # Moving T1 to a new step invalidates the old cross-track connection cleanly.
        t1_new = track_store.update_plan(self.out, "synthesizer", "synthesizer", t1["id"], "New step 2.", new_step=True)
        db.write(self.out, "tracks/" + t1["id"], dict(t1_new, step_at=time.time() + 5))
        offers_after = list(discovery.offers(self.out, board.read_all(self.out), network_events.records(self.out)))
        self.assertFalse(any(o["connection"] == cid for o in offers_after))

    async def test_petri_dish_screens_and_auto_harvests_refutations(self):
        # Culture a living counterexample specimen (pendant pentagon).
        spec = petri_store.add(
            self.out, "immune",
            title="Pendant pentagon (L1)",
            code="def specimen():\n    return {'cycle': 5, 'pendants': 4, 'extendable': False}",
            source="L1",
            summary="Coloring w=0, pendants=2 fails to extend.",
        )
        self.assertEqual(spec["id"], "P1")
        self.assertTrue(spec["executable"])

        # Candidate verify check claiming every specimen is extendable is dissolved in 0 LLM tokens!
        with patch("shared.private_review.check_claim", new=AsyncMock()) as referee_mock:
            res = await review.verify_claim(
                self.out, self.cfg, None,
                dict(
                    statement="Every 5-cycle patch extends.",
                    proof="Assume extension.",
                    check="def test_claim(g):\n    return g['extendable']\n",
                ),
            )
            self.assertEqual(res["status"], "dissolved_by_petri")
            self.assertEqual(res["petri"]["specimen"], "P1")
            referee_mock.assert_not_awaited()
        self.assertEqual(petri_store.get_specimen(self.out, "P1")["hits"], 1)

        # A REFUTED verify with an executable check auto-harvests P2 into the Petri Dish!
        with patch("shared.private_review.check_claim", new=AsyncMock(return_value=("REFUTED", "Counterexample graph."))):
            res2 = await review.verify_claim(
                self.out, self.cfg, None,
                dict(
                    statement="Universal pairing always signs.",
                    proof="Try pairing.",
                    check="def specimen():\n    return {'regions': 4}\nprint('built')",
                ),
            )
            self.assertEqual(res2["verdict"], "REFUTED")
        self.assertEqual(len(petri_store.all_specimens(self.out)), 2)

    def test_real_monty_pass_incompatible_and_failure(self):
        petri_store.add(self.out,"immune",title="Euler's test",code="SPECIMEN = 2")
        for body,outcome in [("x==2","passed"), ("x['missing']","inconclusive"),
                             ("None","inconclusive"),("x==3","counterexample")]:
            result=petri_store.screen(self.out,f"def test_claim(x):\n    return {body}",agent_workspace.run_check)
            self.assertEqual(result["outcome"],outcome)
        self.assertEqual(petri_store.get_specimen(self.out,"P1")["hits"],1)

    def test_polya_reflex_fires_on_tired_track_and_clears_on_new_step(self):
        t1 = track_store.open_track(
            self.out, "researcher_j1",
            title="Bare pentagon induction", target="Reduce pentagon",
            leverage="Kempe swaps", bridge="Euler count",
            kill_condition="Unreducible patch", plan="Prove bare pentagon reducible.",
        )
        advisories = track_store.sampling_advisories(self.out, cfg=self.cfg)
        # Fresh track (0 attempts): no mutate/T1 lead yet.
        leads0 = initiative.standing_leads(self.out, advisories, [])
        self.assertFalse(any(l["source"] == "mutate/" + t1["id"] for l in leads0))
        # After STEP_HALF (3) attempts on the unchanged step, the Polya reflex activates!
        step_lead = next(l for l in leads0 if l["source"] == "step/" + t1["id"])
        now = time.time()
        jobs = []
        for n in range(track_store.STEP_HALF):
            j = db.enqueue(self.out, f"st/{n}", "investigation", "harness", dict(sample=[step_lead]), target="researcher_j1")
            j = dict(j, state="done", started=now + n, finished=now + n + 0.5, choices={step_lead["key"]: "open"}, report_ref=f"M{n+1}")
            db.save(self.out, j)
            jobs.append(j)
        leads3 = initiative.standing_leads(self.out, advisories, jobs)
        mut = next((l for l in leads3 if l["source"] == "mutate/" + t1["id"]), None)
        self.assertIsNotNone(mut)
        self.assertTrue(mut["mutate"])
        self.assertEqual(initiative.visits(jobs,"researcher_j1",mut),[])
        self.assertGreater(mut["need"], 0.5)
        self.assertIn("What did they all lack or assume", mut["question"])
        # Whoever takes it sees the plan, the attempts, and which other ways in were already tried.
        def visit(n):
            return db.enqueue(self.out, f"mu/{n}", "investigation", "harness", dict(question=mut["question"], sample=[mut]), target=f"researcher_j{n}")
        def seat(row):
            return cmd.prompt(self.out, self.cfg, dict(row, number=1, role="researcher", seat="researcher#1"))
        first = visit(2)
        text = seat(first)
        self.assertIn("Prove bare pentagon reducible.", text)
        self.assertIn("which hypothesis does the argument never use?", text)
        self.assertNotIn("Reporting where the argument stops does not end your part", text)    # that guide is for the step itself
        db.save(self.out, dict(first, state="done", started=now + 5, finished=now + 6, choices={mut["key"]: "open"},
                               report_ref="M9", result="I worked backwards from the bound. Left to prove: one inequality."))
        self.assertIn("I worked backwards from the bound.", seat(visit(3)))
        # It looks elsewhere, so it does not tire the step. Immune still counts it when it asks about circling.
        rows = db.rows(self.out)
        self.assertEqual(track_store.step_state(track_store.get(self.out, t1["id"]), rows)["attempts"], 3)
        seen = next(a for a in immune_store.danger_scan(self.out, self.cfg)["assessments"] if a["target"] == t1["id"])
        self.assertEqual(seen["circling"]["attempts"], 4)
        # New words for the step leave the reflex on. A step that Immune finds has moved clears it.
        t1_moved = track_store.update_plan(self.out, "synthesizer", "synthesizer", t1["id"], "Precolored 5-cycle induction.", new_step=True)
        self.assertTrue(any(l["source"] == "mutate/" + t1["id"] for l in initiative.standing_leads(self.out, advisories, jobs)))
        db.write(self.out, "tracks/" + t1["id"], dict(t1_moved, moved_at=now + 10))
        leads_after = initiative.standing_leads(self.out, advisories, jobs)
        self.assertFalse(any(l["source"] == "mutate/" + t1["id"] for l in leads_after))


if __name__ == "__main__":
    unittest.main()
