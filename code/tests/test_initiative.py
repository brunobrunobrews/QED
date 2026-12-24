"""Disposable families only. No live providers."""
import random
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from shared import board
from hybrid import actions
from hybrid import commands as cmd
from hybrid import wakes as dispatch
from hybrid import loop as engine
from store import jobs as db
from hybrid import initiative as i
from hybrid import events


class Pool(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.out=Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.out/"problem.tex").write_text("Theorem")
        self.cfg={"decomposition":{"research":{"chair_led":True},"strategist":{"count":3}}}
        dispatch.initialize(self.out,self.cfg)
        db.write(self.out,"sitting",dict(serial=2,mode="hybrid",number=4))
        turn=db.enqueue(self.out,"o","turn","orchestrator",{},target="strategist")
        db.save(self.out,dict(turn,state="done",started=1,number=1))
        self.msg=self.post("Can we separate two faces?")
        self.rng=random.Random(9)
        # Most of these tests are about ordinary leads.
        self.quiet=patch.object(i,"standing_leads",lambda *a: [])
        self.quiet.start()
        self.addCleanup(self.quiet.stop)

    def post(self,q,author="researcher"):
        return board.post(self.out,author,q,context={"thread":"discussion"})

    def person(self,role,addr=None,specialty=""):
        addr=addr or role
        row=dict(role=role,address=addr,seat=addr,created=1)
        if specialty:
            row["specialty"]=specialty
        db.write(self.out,"roster/"+db.key(addr),row)

    def assign(self,tid):
        for q in i.catalogue(self.out,board.read_all(self.out)):
            if q["status"] in ("open","reopened") and not q.get("track"):
                i.assign_track(self.out,"synthesizer","synthesizer",q["key"],tid)

    def draw(self,candidates=(),free=1):
        from store import tracks
        self.assign((tracks.all_tracks(self.out) or [dict(id=self.track())])[0]["id"])
        return i.offer(self.out,self.cfg,board.read_all(self.out),db.rows(self.out),list(candidates),free,self.rng)

    async def act(self,role,text):
        row=dict(target=role,role=role,id="turn",seat=role,line="work")
        return await actions.execute(self.out,self.cfg,row,*cmd.parse(text),role+text)

    def test_a_slow_opener_holds_nobody_back_once_a_track_exists(self):
        self.quiet.stop()
        opener=db.enqueue(self.out,"opening/peer/1","investigation","harness",dict(opening_peer=1),target="researcher_j1")
        db.save(self.out,dict(opener,state="running",started=1))
        look=lambda: i.offer(self.out,self.cfg,board.read_all(self.out),db.rows(self.out),[],3,self.rng)
        self.assertIsNone(look(),"nothing to join yet")
        from store import tracks
        tid=tracks.open_track(self.out,"synthesizer",title="Cuts",target="Every cut glues",bridge="Then the theorem follows",
                              kill_condition="A cut that never glues",plan="First missing step: A.")["id"]
        row=look()
        self.assertEqual((row["kind"],row["data"]["track"]),("investigation",tid))
        self.assertNotEqual(row["target"],"researcher_j1")
        self.quiet.start()

    async def test_priority_and_persistence(self):
        self.person("researcher","researcher_j1")
        self.person("decomposer",specialty="faces")
        self.person("strategist_2")
        self.assertEqual(self.draw(free=0),None)
        await self.act("connector","refer M2 @strategist_2\nKnows this reduction")
        j=self.draw()
        self.assertEqual(j["target"],"strategist_2")
        self.assertEqual(j["kind"],"investigation")
        j.update(number=2,state="running",started=2)
        with patch("hybrid.loop.ask",return_value="PASS Already addressed.") as provider:
            await engine.turn(self.out,self.cfg,None,j)
            self.assertIn("Can we separate",provider.call_args.args[5])
            self.assertTrue(j["declined"])
            self.assertEqual(provider.await_count,1)
        db.save(self.out,dict(j,finished=time.time()))
        dispatch.initialize(self.out,self.cfg)
        retry=self.draw()
        self.assertNotEqual(retry["target"],j["target"])
        db.save(self.out,dict(retry,state="done",declined=True,started=2,finished=time.time()))
        self.assertIsNone(self.draw())                               # two calls that left nothing: it rests
        self.assertFalse(any("Already addressed" in m["text"] for m in board.read_all(self.out)))
        self.assertEqual(retry["target"],"decomposer")
        await self.act("teacher","refer M2 @researcher_j1\nNew connection")
        self.assertEqual(self.draw()["target"],"researcher_j1")

    def track(self):
        from store import tracks
        return tracks.open_track(self.out,"strategist",title="Faces",target="Separate faces",
                                 bridge="Implies the theorem",kill_condition="A counterexample")["id"]

    def note(self,name,question):
        import json
        path=self.out/"research"/f"note-{name}.json"
        path.write_text(json.dumps(dict(question=question,actor="researcher",evidence="E",conditions="C",
                                        why="W",status="provisional")))
        return db.key(i.norm(question))

    async def test_old_note_can_join_a_track(self):
        tid=self.track()
        key=self.note("old","Does the old reduction reach the theorem?")
        self.note("other","Is the second reduction finite?")
        lead=lambda: next(q for q in i.catalogue(self.out,board.read_all(self.out)) if q["key"]==key)
        self.assertFalse(lead().get("qid"))
        shown=i.recommendation_context(self.out,self.cfg,"synthesizer")["open_leads"]
        self.assertIn(key,[q["key"] for q in shown])
        await self.act("synthesizer",f"track assign {key} {tid}")
        self.assertEqual((lead()["track"],lead()["source"]),(tid,"note-old"))
        self.assertTrue(lead()["qid"])
        shown=i.recommendation_context(self.out,self.cfg,"synthesizer")["open_leads"]
        self.assertEqual(shown[0]["key"],key)     # assigned leads leave the end of the page to the rest
        with self.assertRaises(ValueError):
            await self.act("lemma_verifier",f"track assign {db.key(i.norm('Is the second reduction finite?'))} {tid}")

    def pool(self,now=None):
        return {q["source"]:q for q in i.offer_pool(self.out,self.cfg,board.read_all(self.out),db.rows(self.out),now)}

    def test_an_unattached_lead_fades_and_a_track_restores_it(self):
        import time
        lead,now="M"+str(self.msg["id"]),time.time()
        self.assertEqual(round(self.pool()[lead]["track_weight"],2),i.UNATTACHED_WEIGHT)
        self.assertLess(self.pool(now+1800)[lead]["track_weight"],self.pool()[lead]["track_weight"])
        self.assertNotIn(lead,self.pool(now+3*3600))
        self.assign(self.track())
        self.assertEqual(self.pool(now+3*3600)[lead]["track_weight"],1.0)

    def test_a_human_question_never_fades(self):
        import time
        m=board.post(self.out,"human","Is the face even?",type="question",parse_mentions=False)
        self.assertIn("M"+str(m["id"]),self.pool(time.time()+9*3600))

    def finish(self,j,chosen=None,**fields):
        """End a draw. `chosen` names the lead it took up; a real report is posted unless report_ref is empty."""
        import time
        keys={x["source"]:x["key"] for x in j["data"]["sample"]}
        done=dict(j,state="done",started=time.time(),finished=time.time(),report_ref="M1",**fields)
        if chosen:
            done["choices"]={keys[chosen]:"open"}
        db.save(self.out,done)

    def take(self,source):
        with (patch.object(i,"one_track",lambda pool,rng: [q for q in pool if q["source"]==source]),
              patch.object(i,"untouched",lambda *a: [])):
            return i.offer(self.out,self.cfg,board.read_all(self.out),db.rows(self.out),[],1,self.rng)

    def branch(self,title,founder):
        from store import tracks
        return tracks.open_track(self.out,founder,title=title,target=title+" target",bridge="Gives the theorem",kill_condition="K")["id"]

    def hand(self,address,tid,state="ready",**fields):
        job=db.enqueue(self.out,f"ask/{address}/{tid}/{len(db.rows(self.out))}","turn","strategist",
                       dict(question="Fund it",track=tid),target=address,rank=1)
        db.save(self.out,dict(job,state=state,**fields))
        return db.job(self.out,job["id"])

    def dispatch(self,free=1,extra=()):
        ready=[j for j in db.rows(self.out) if j["state"]=="ready"]+list(extra)
        i.schedule(self.out,self.cfg,board.read_all(self.out),ready,free,0)
        return ready

    def test_a_new_branch_keeps_its_founder_ahead_of_new_assignments(self):
        import time
        self.quiet.stop()
        for n in (1,2,3):
            self.person("researcher",f"researcher_j{n}")
        old=self.branch("Budget","strategist")
        self.hand("researcher_j1",old,"done",started=1,finished=time.time(),report_ref="M1")
        # The founder opens the branch from its desk. It is not called away from work it is still doing.
        desk=self.hand("researcher_j2",old,"running",started=time.time()-60)
        new=self.branch("Swaps","researcher_j2")
        self.assertEqual(i.untouched(self.out,db.rows(self.out)),[])
        db.save(self.out,dict(desk,state="done",finished=time.time(),report_ref="M1"))
        # The Orchestrator fills every slot with work on the older track, the founder included.
        for n in (1,2,3):
            self.hand(f"researcher_j{n}",old)
        order=self.dispatch()
        first=order[0]
        self.assertEqual((first["target"],first["data"]["track"],first["data"]["founding"]),("researcher_j2",new,True))
        self.assertEqual([j["target"] for j in order].count("researcher_j2"),1)          # its assignment waits, unrefused
        self.assertEqual(sum(j["state"]=="ready" and j["actor"]=="strategist" for j in db.rows(self.out)),3)
        self.assertTrue(i.revalidate(self.out,first,board.read_all(self.out)))
        text=cmd.prompt(self.out,self.cfg,dict(first,number=1,role="researcher",seat="researcher#1"))
        self.assertIn("nobody has worked on it yet",text)
        self.assertEqual(i.untouched(self.out,db.rows(self.out)),[])                     # once, then it lives by its scent
        self.assertTrue(self.pool()["step/"+new]["active_neighbors"])                    # and a second colleague may join

    def test_a_branch_whose_founder_is_busy_calls_someone_else_and_people_come_first(self):
        import time
        self.quiet.stop()
        for n in (1,2):
            self.person("researcher",f"researcher_j{n}")
        new=self.branch("Swaps","researcher_j1")
        self.hand("researcher_j1","T9","running",started=time.time()+1)
        human=db.enqueue(self.out,"h","turn","human",dict(question="Please look"),target="researcher_j2",rank=1)
        self.assertEqual([j["id"] for j in self.dispatch()],[human["id"]])
        db.save(self.out,dict(human,state="done",started=1,finished=2))
        first=self.dispatch()[0]
        self.assertEqual((first["target"],first["data"]["track"]),("researcher_j2",new))
        self.assertNotIn("founding",first["data"])

    def test_a_branch_without_a_bridge_waits_for_its_scent(self):
        from store import tracks
        tracks.open_track(self.out,"researcher_j1",title="A",target="B",bridge="",kill_condition="K",plan="Test",exploratory=True)
        self.assertEqual(i.untouched(self.out,db.rows(self.out)),[])

    def test_matching_a_failure_pattern_moves_people_instead_of_calling_more(self):
        import time
        from store import immune,tracks
        self.quiet.stop()
        tid=self.track()
        tracks.update_plan(self.out,"synthesizer","synthesizer",tid,"First missing: every face pays.")
        other=self.branch("Swaps","researcher_j9")
        self.assign(tid)
        side="M"+str(self.msg["id"])
        now=time.time()
        for n in range(4):
            self.hand(f"researcher_j{n}",tid,"done",started=now,finished=now,report_ref="M1")
        weight=lambda s: i._item_weight(self.pool()[s])
        untagged=weight("step/"+tid)
        born={a["epitope"]:a["id"] for a in immune.all_antibodies(self.out)}
        gap=next(v for k,v in born.items() if "same gap" in k)
        immune.opsonize(self.out,"immune",tid,epitope="One weak step")
        before={s:weight(s) for s in ("step/"+tid,side,"mutate/"+tid,"step/"+other)}
        self.assertGreater(before["step/"+tid],untagged)             # a weak seam still calls people to it
        # Whoever recognises the pattern starts the response. No visit is needed first.
        immune.present(self.out,"synthesizer",tid,gap,why="M1 to M4 say the same",needs="A bound summed over all faces")
        after={s:weight(s) for s in before}
        self.assertLess(after["step/"+tid],before["step/"+tid]*0.7)  # calls fewer people to the same spot
        self.assertLess(after[side],before[side]*0.7)                # work does not just move next door
        self.assertGreater(after["mutate/"+tid],before["mutate/"+tid])
        self.assertAlmostEqual(after["step/"+other],before["step/"+other],places=2)
        # Whoever is sent there, and whoever sends them, sees what Immune found.
        job=self.hand("researcher_j1",tid)
        text=cmd.prompt(self.out,self.cfg,dict(job,number=1,role="researcher",seat="researcher#1"))
        self.assertIn("A bound summed over all faces",text)
        self.assertIn("or add one more of the same",text)
        seen={x["track"]:x for x in i.attention(self.out,db.rows(self.out))}
        self.assertEqual((seen[tid]["working_now"],seen[tid]["failure_patterns"][0]["needs"]),(["researcher_j1"],"A bound summed over all faces"))
        self.assertEqual((seen[other]["working_now"],seen[other]["attempts"]),([],0))
        # Immune confirms it or lifts it, and its judgment stands until the step changes.
        dormant=lambda: next(x for x in immune.danger_scan(self.out)["assessments"] if x["target"]==tid)["anergic"]
        immune.present(self.out,"immune",tid,gap,why="Confirmed",needs="A sum over components")
        self.assertTrue(dormant())
        self.assertEqual(immune.matched_patterns(self.out)[tid][0]["needs"],"A sum over components")
        immune.record_pass(self.out,"immune",tid,attempted="A",why="survived_probe",reopen_if="R")
        immune.present(self.out,"synthesizer",tid,gap,why="Again")
        self.assertEqual(immune.matched_patterns(self.out),{})
        immune.present(self.out,"immune",tid,gap,why="It is back")
        # Judging the bridge is another matter and does not end it. Neither do new words for the step.
        tracks.update_bridge(self.out,"immune","immune",tid,status="plausible",reason="It follows")
        self.assertIn(tid,immune.matched_patterns(self.out))
        time.sleep(0.02)
        t=tracks.update_plan(self.out,"synthesizer","synthesizer",tid,"Another step.",new_step=True)
        self.assertIn(tid,immune.matched_patterns(self.out))

        with patch("store.tracks.time.time",return_value=now+i.PHEROMONE_HALF_LIFE_S+60):
            self.assertEqual(immune.matched_patterns(self.out),{})   # nobody saw it again, so it faded
        immune.present(self.out,"synthesizer",tid,gap,why="The new step has the same gap")
        with patch("store.tracks.time.time",return_value=now+i.PHEROMONE_HALF_LIFE_S+60):
            self.assertIn(tid,immune.matched_patterns(self.out))

    def test_asking_for_help_calls_people_even_when_it_cites_a_verified_lemma(self):
        import time
        now=time.time()
        def pull(text,qid="Q1",reports=(),**m):
            q=dict(question="Q",source="step/T1",qid=qid,reports=list(reports))
            with patch.object(i,"_msg_ts",return_value=now):
                return i._compute_pheromone(q,messages=[dict(id=5,text=text,**m)],referrals=[],opsonizations=None,now=now,verified={"L4"})-1
        self.assertEqual(pull("Q1 follows from L4",type="post"),0)                      # an answer calls nobody
        self.assertGreater(pull("Q1: how do I use L4 here?",type="question"),0)
        self.assertGreater(pull("Q1: how do I use L4 here?",type="post",context=dict(thread="discussion")),0)
        self.assertGreater(pull("With L4 I still cannot close it",reports=["M5"],type="answer"),0)
        self.assertGreater(pull("L4 covers one case. Try the dual?",reports=["M3"],type="post",reply_to=3),0)
        self.assertEqual(pull("Q12 is stuck",type="post"),0)                            # another question altogether

    def test_a_lead_tires_instead_of_vanishing_and_rests_after_two_silent_calls(self):
        import time
        tid=self.track()
        self.assign(tid)
        ref="M"+str(self.msg["id"])
        lead=lambda: self.pool()[ref]
        now=time.time()
        self.assertEqual((lead()["freshness"],lead()["resting"]),(1.0,False))
        def took(n,ago,**fields):
            job=db.enqueue(self.out,f"took/{n}","investigation","harness",dict(sample=[lead()],track=tid),target=f"researcher_j{n}")
            db.save(self.out,dict(job,state="done",started=now-ago-1,finished=now-ago,**fields))
        fresh=i._item_weight(lead())
        for n in range(3):
            took(n,60,report_ref=ref)
        self.assertFalse(lead()["resting"])                          # three tries with a report, still on offer
        self.assertAlmostEqual(lead()["freshness"],0.5,places=1)
        self.assertLess(i._item_weight(lead()),fresh)
        for n in (3,4):
            took(n,4*i.PHEROMONE_HALF_LIFE_S)
        self.assertFalse(lead()["resting"])                          # silence long ago has worn off
        for n in (5,6):
            took(n,60)
        self.assertTrue(lead()["resting"])

    def test_thinking_aloud_about_a_lead_is_not_a_new_lead_and_a_question_keeps_its_track(self):
        tid=self.track()
        ctx=dict(research=True,track=tid)
        loud=board.post(self.out,"researcher_j1","Is the outer face even?",context=dict(ctx,from_lead=True))
        own=board.post(self.out,"researcher_j1","Is the inner face even?",context=ctx)
        found={q["source"]:q for q in i.catalogue(self.out,board.read_all(self.out))}
        self.assertFalse(any(s.startswith(f"M{loud['id']}") for s in found))
        self.assertEqual([q["track"] for s,q in found.items() if s.startswith(f"M{own['id']}")],[tid])

    def test_a_weak_spot_tag_wears_off_and_ends_when_its_step_really_moved(self):
        import time
        from store import immune,tracks
        tid=self.track()
        tracks.update_plan(self.out,"synthesizer","synthesizer",tid,"Missing: A.")
        immune.opsonize(self.out,"immune",tid,epitope="Weak seam")
        now=time.time()
        scent=lambda: [t["scent"] for t in immune.all_opsonizations(self.out,tid)]
        self.assertAlmostEqual(scent()[0],1.0,places=1)
        with patch("store.immune.time.time",return_value=now+i.PHEROMONE_HALF_LIFE_S):
            self.assertAlmostEqual(scent()[0],0.5,places=1)
        with patch("store.immune.time.time",return_value=now+6*i.PHEROMONE_HALF_LIFE_S):
            self.assertEqual(scent(),[])
        tracks.update_plan(self.out,"synthesizer","synthesizer",tid,"Missing: A, in other words.",new_step=True)
        self.assertEqual(len(scent()),1)
        time.sleep(0.02)
        tracks.confirm_move(self.out,"immune",tid,"Only A2 is left")
        self.assertEqual(scent(),[])
        self.assertEqual(len(immune.all_opsonizations(self.out,tid,active_only=False)),1)

    def test_new_words_for_a_step_do_not_wipe_what_was_learned(self):
        import time
        from store import immune,tracks
        self.quiet.stop()
        tid=self.branch("Budget","researcher_j9")
        old="First missing: every face pays."
        db.write(self.out,"tracks/"+tid,dict(tracks.get(self.out,tid),plan=old,created=1))
        now=time.time()
        jobs=[self.hand(f"researcher_j{n}",tid,"done",started=now-60,finished=now-50+n,report_ref="M1") for n in range(6)]
        gap=next(a["id"] for a in immune.all_antibodies(self.out) if "same gap" in a["epitope"])
        immune.present(self.out,"immune",tid,gap,why="They all stop there")
        weight=lambda s: i._item_weight(self.pool()[s])
        seen=lambda: next(a for a in immune.danger_scan(self.out,self.cfg)["assessments"] if a["target"]==tid)
        tired=lambda: tracks.step_state(tracks.get(self.out,tid),db.rows(self.out))["tired"]
        step,around=weight("step/"+tid),weight("mutate/"+tid)
        self.assertGreater(around,4*step)
        self.assertEqual((seen()["danger"],seen()["wake_ready"]),(0.0,False))
        # Whoever rewrites the plan cannot make people forget. It only asks Immune to look, and only once.
        tracks.update_plan(self.out,"synthesizer","synthesizer",tid,"A new name for it.",new_step=True,target="Contradict the restrictions")
        self.assertAlmostEqual(weight("step/"+tid),step,places=2)
        self.assertAlmostEqual(weight("mutate/"+tid),around,places=2)
        with patch.object(immune,"DEFAULT_COOLDOWN_SECONDS",0.0):
            asked=seen()
            self.assertEqual((asked["danger"],asked["next_stage"]),(asked["threshold"],1))   # not the whole life of the track
            row=dict(id="v",kind="turn",role="immune",target="immune",seat="immune",watch="immune",number=1,created=now,line="v",
                     data=dict(evidence=[dict(targets=[asked])],question="Judge"))
            packet=cmd.prompt(self.out,self.cfg,row)
            self.assertIn(old,packet)                                # it can compare the old words with the new
            immune.mark_auto_apoptosis(self.out,[dict(target=tid,revision=asked["revision"],stage=1)])
            self.assertEqual(seen()["next_stage"],0)
            immune.mark_auto_apoptosis(self.out,[dict(target=tid,revision=asked["revision"],stage=1)],looked=now-1)
            self.assertEqual(seen()["next_stage"],1)                 # reworded while it was reading: not seen yet
        # The memory fades from the rewording on, never at once and never by rewording again.
        half=i.PHEROMONE_HALF_LIFE_S
        db.write(self.out,"tracks/"+tid,dict(tracks.get(self.out,tid),step_at=now-half/2,reworded=[now-half,now-half/2]))
        for j in jobs:
            db.save(self.out,dict(db.job(self.out,j["id"]),started=now-2*half,finished=now-2*half))
        self.assertAlmostEqual(tired(),3.0,places=1)
        # Only Immune can say that less is left to prove. Then the step starts fresh.
        verdict=dict(attempted="Compared both",why="survived_probe",reopen_if="R",moved="Only degree four is left")
        with self.assertRaises(ValueError):
            immune.record_pass(self.out,"synthesizer",tid,**verdict)
        immune.record_pass(self.out,"immune",tid,**verdict)
        self.assertEqual((tired(),immune.matched_patterns(self.out)),(0,{}))
        self.assertNotIn("mutate/"+tid,self.pool())
        self.assertGreater(weight("step/"+tid),4*step)

    def test_reports_that_stop_call_people_less_and_less_to_the_same_step(self):
        import time
        now=time.time()
        report,reply=dict(id=5,text="It stops here",type="answer"),dict(id=6,text="Try the dual?",type="post",reply_to=5)
        def pull(messages,**fields):
            q=dict(question="Q",source="step/T1",track="T1",reports=["M5"],**fields)
            with patch.object(i,"_msg_ts",return_value=now):
                return i._compute_pheromone(q,messages=messages,referrals=[],opsonizations=None,now=now)-1
        shares=[i.tiredness(dict(tired=n),False)[1] for n in (1,3,19)]
        self.assertEqual(shares[0],1.0)                              # the first is news and calls a colleague
        step=[pull([report],share=s) for s in shares]
        around=[pull([report],share=1-s,mutate=True) for s in shares]
        self.assertTrue(step[0]>step[1]>step[2] and around[0]<around[1]<around[2])
        self.assertGreater(around[2],5*step[2])
        self.assertAlmostEqual(pull([reply],share=shares[2]),0.85)
        self.assertEqual(pull([reply],share=1,mutate=True),0)    # an idea still counts in full

    def test_a_strong_scent_makes_a_researcher_divide_and_the_crowd_stops_it(self):
        import time
        self.quiet.stop()
        self.person("researcher","researcher_j1")
        old=self.branch("Budget","strategist")
        new=self.branch("Swaps","researcher_j1")
        self.hand("researcher_j9",old,"done",started=1,finished=time.time(),report_ref="M1")
        first=self.dispatch()[0]
        db.save(self.out,dict(first,state="running",started=time.time()))
        self.hand("researcher_j2",old)
        def daughters():
            return [j for j in self.dispatch() if j["data"].get("daughter")]
        with patch.object(i.random,"Random") as chance:
            chance.return_value.random.return_value=0.99
            self.assertEqual(daughters(),[])                         # the scent has to be strong enough for this one
            chance.return_value.random.return_value=0.3
            child,=daughters()
            self.assertEqual((child["data"]["daughter"],child["data"]["track"]),(first["target"],new))
            self.assertNotEqual(child["target"],first["target"])
            self.assertEqual(self.dispatch()[0]["id"],child["id"])   # ahead of the new assignment, which stays in line
            self.assertTrue(i.revalidate(self.out,child,board.read_all(self.out)))
            text=cmd.prompt(self.out,self.cfg,dict(child,number=1,role="researcher",seat="researcher#1"))
            self.assertIn("You split off from @"+first["target"],text)
            db.save(self.out,dict(child,state="running",started=time.time()))
            self.assertEqual(daughters(),[])                         # one division each, and daughters do not divide
            self.assertEqual(sum(bool(j["data"].get("daughter")) for j in db.rows(self.out)),1)

    def test_a_calm_lead_divides_nobody(self):
        import time
        self.quiet.stop()
        tid=self.branch("Budget","strategist")
        for n in range(6):
            self.hand(f"researcher_j{n}",tid,"done",started=1,finished=time.time()-9*3600,report_ref="")
        job=self.take("step/"+tid)
        db.save(self.out,dict(job,state="running",started=time.time()))
        with patch.object(i,"SPROUT_PULL",0), patch.object(i.random,"Random") as chance:
            chance.return_value.random.return_value=0.0
            self.assertIsNone(i.divide(self.out,self.cfg,board.read_all(self.out),db.rows(self.out),[],1))

    def test_every_inherited_pattern_redirects_even_an_untried_track(self):
        from store import immune
        self.quiet.stop()
        tid=self.track()
        for a in immune.all_antibodies(self.out):
            with self.subTest(a["epitope"]):
                immune.present(self.out,"immune",tid,a["id"],why="It fits")
                pool=self.pool()
                self.assertIn(a["epitope"],pool["mutate/"+tid]["question"]) if len(immune.matched_patterns(self.out)[tid])==1 else None
                self.assertGreater(i._item_weight(pool["mutate/"+tid]),i._item_weight(pool["step/"+tid]))
                immune.record_pass(self.out,"immune",tid,attempted="A",why="survived_probe",reopen_if="R")
                self.assertNotIn("mutate/"+tid,self.pool())
        learned=immune.remember(self.out,"immune",epitope="A learned family",witness="W",source_ref="T1")
        immune.present(self.out,"synthesizer",tid,learned["id"],why="It fits")
        self.assertEqual(immune.matched_patterns(self.out),{})       # a learned family still means: come and look

    def test_nobody_can_lose_interest_in_the_theorem(self):
        from store import tracks
        self.quiet.stop()
        self.assertEqual(self.pool()["theorem"]["track_weight"],1.0)
        for _ in range(4):                                           # attempts and answers never use it up
            job=self.take("theorem")
            self.assertTrue(i.revalidate(self.out,job,board.read_all(self.out)))
            self.finish(job)
            db.save(self.out,dict(db.job(self.out,job["id"]),choices={job["data"]["sample"][0]["key"]:"resolved"}))
        tid=self.track()
        self.assertEqual(self.pool()["theorem"]["track_weight"],i.THEOREM_SCENT_MIN)
        tracks.update_bridge(self.out,"researcher_j1","researcher",tid,status="refuted",reason="A counterexample")
        self.assertGreater(self.pool()["theorem"]["track_weight"],0.5)
        self.assertNotIn("step/"+tid,self.pool())

    def test_a_missing_step_pulls_harder_while_work_goes_on_beside_it(self):
        self.quiet.stop()
        tid=self.track()
        self.assign(tid)
        step,side="step/"+tid,"M"+str(self.msg["id"])
        calm=self.pool()[step]["pheromone"]
        for n in range(2):
            self.finish(self.take(side))
        self.assertGreater(self.pool()[step]["pheromone"],calm+1)
        job=self.take(step)
        self.assertIn("2 other investigations of T1 finished since",job["data"]["question"])
        text=cmd.prompt(self.out,self.cfg,dict(job,number=1,role="researcher",seat="researcher#1"))
        self.assertIn("start where they stopped",text)
        self.finish(job)
        after=self.pool()
        self.assertEqual(after[step]["need"],0)                      # an honest attempt eases it
        self.assertGreater(after["theorem"]["track_weight"],i.THEOREM_SCENT_MIN)     # and makes another route likelier
        self.assertEqual(after[step]["previous_reports"],["M1"])
        for _ in range(3):
            self.finish(self.take(step))                             # attempts do not use it up
        self.assertIn(step,self.pool())

    def test_a_standing_lead_rests_after_two_silent_calls(self):
        import time
        self.quiet.stop()
        board.post(self.out,"researcher","close",reply_to=self.msg["id"],context={"verb":"thread"})
        def quiet():
            return i.exhausted(self.out,self.cfg,board.read_all(self.out),db.rows(self.out))
        jobs=[]
        for _ in range(2):
            self.assertFalse(quiet())
            jobs.append(self.take("theorem"))
            db.save(self.out,dict(jobs[-1],state="done",declined=True,started=time.time(),finished=time.time()))
        self.assertIsNone(self.take("theorem"))
        self.assertTrue(quiet())                                     # the Orchestrator gets its turn
        for j in jobs:
            db.save(self.out,dict(db.job(self.out,j["id"]),started=1,finished=time.time()-i.PHEROMONE_HALF_LIFE_S-1))
        self.assertTrue(self.take("theorem"))

    def test_first_flanking_lemma_wakes_and_repeated_side_lemmas_saturate(self):
        import json, time
        from store import questions, tracks
        self.quiet.stop()
        tid=self.track()
        tracks.update_plan(self.out,"synthesizer","synthesizer",tid,"Missing: A.")
        self.assign(tid)
        q2=questions.add(self.out,"researcher_j1","Does a second side property hold?",track=tid)
        q3=questions.add(self.out,"researcher_j1","Does a third side property hold?",track=tid)
        questions.write_state(self.out,"Brief")
        (self.out/"lemmas").mkdir(exist_ok=True)
        claims=[]
        def add_verified(lid):
            claims.append(dict(id=lid,ts="",author="a",statement=f"S {lid}",status="verified",
                scope="general",kind="lemma",depends=[],source=dict(attempt=0,strategy="s"),note=""))
            (self.out/"lemmas"/"lemmas.json").write_text(json.dumps(claims))
        for n in range(8):
            questions.record_state_read(self.out,f"researcher_j{n}")
        # 1st verified flanking lemma on T1 wakes STATE.md cleanly (no entry-ticket penalty).
        add_verified("L1")
        j1=self.take("M"+str(self.msg["id"]))
        self.finish(j1,banked=["L1"])
        self.assertTrue(questions.curation_delta(self.out,self.cfg)["needs_curation"])
        # Absorb L1 and L2 on the same unchanged plan; a 3rd side lemma saturates into linear aside.
        add_verified("L2")
        j2=self.take(q2["source"])
        self.finish(j2,banked=["L2"])
        questions.write_state(self.out,"Brief with L1 L2")
        for n in range(8):
            questions.record_state_read(self.out,f"researcher_j{n}")
        add_verified("L3")
        j3=self.take(q3["source"])
        self.finish(j3,banked=["L3"])
        self.assertFalse(questions.curation_delta(self.out,self.cfg)["needs_curation"])
        # A missing-step lemma still wakes immediately even when side lemmas have saturated.
        db.save(self.out,dict(db.job(self.out,j3["id"]),state="withdrawn"))
        j4=self.take("step/"+tid)
        self.finish(j4,banked=["L3"])
        self.assertTrue(questions.curation_delta(self.out,self.cfg)["needs_curation"])
        # Calling the step something else does not make old side lemmas news. From then on they fade.
        db.save(self.out,dict(db.job(self.out,j4["id"]),state="withdrawn"))
        db.save(self.out,dict(db.job(self.out,j3["id"]),state="done"))
        side=questions.curation_delta(self.out,self.cfg)
        time.sleep(0.02)
        tracks.update_plan(self.out,"synthesizer","synthesizer",tid,"Missing: A, in other words.",new_step=True)
        tracks.update_target(self.out,"synthesizer","synthesizer",tid,target_text="Separate faces, reworded",reason="Clearer")
        reworded=questions.curation_delta(self.out,self.cfg)
        self.assertFalse(reworded["needs_curation"])
        self.assertAlmostEqual(reworded["divergence"],side["divergence"],places=1)
        now,seen=time.time(),[]
        for halves in (0,1,4):
            with patch("store.questions.time.time",return_value=now+halves*i.PHEROMONE_HALF_LIFE_S):
                seen.append(questions.curation_delta(self.out,self.cfg))
        self.assertTrue(seen[0]["divergence"]<seen[1]["divergence"]<seen[2]["divergence"])
        self.assertTrue(seen[2]["needs_curation"])
        # A step that really moved clears them at once.
        t=tracks.confirm_move(self.out,"immune",tid,"Only A2 is left")
        db.write(self.out,"tracks/"+tid,dict(t,updated=0))
        moved=questions.curation_delta(self.out,self.cfg)
        self.assertTrue(moved["needs_curation"])
        self.assertAlmostEqual(moved["divergence"]-side["divergence"],1.25,places=2)

    def test_step_habituates_on_repeated_attempts_and_resets_on_plan_change(self):
        import time
        from store import tracks
        self.quiet.stop()
        tid=self.track()
        self.assign(tid)
        step="step/"+tid
        self.assertEqual(self.pool()[step]["track_weight"],1.0)
        for _ in range(3):
            self.finish(self.take(step))
        cooled=self.pool()
        self.assertAlmostEqual(cooled[step]["track_weight"],0.5,places=2)
        self.assertGreater(cooled["theorem"]["track_weight"],i.THEOREM_SCENT_MIN)
        # Adding a result to a plan moves nothing, and neither does calling the step new. Immune finds out whether it moved.
        db.write(self.out,"tracks/"+tid,dict(tracks.get(self.out,tid),plan="Missing: Q1.",plan_at=1,step_at=1))
        tracks.update_plan(self.out,"synthesizer","synthesizer",tid,"L2 done. Still missing: Q1.")
        self.assertAlmostEqual(self.pool()[step]["track_weight"],0.5,places=2)
        tracks.update_plan(self.out,"synthesizer","synthesizer",tid,"Weaker missing step.",new_step=True)
        self.assertAlmostEqual(self.pool()[step]["track_weight"],0.5,places=2)
        time.sleep(0.02)
        tracks.confirm_move(self.out,"immune",tid,"One case is left")
        self.assertEqual(self.pool()[step]["track_weight"],1.0)

    async def assigned(self,tid,flags="--missing-step"):
        await self.act("strategist",f"start investigation --track {tid} {flags}\nquestion: Does the step hold in general?")
        return max((j for j in db.rows(self.out) if j["kind"]=="investigation" and not j["data"].get("sample")),key=lambda j:j["created"])

    async def test_an_assignment_can_be_work_on_the_missing_step(self):
        from store import tracks
        self.quiet.stop()
        tid=self.track()
        self.assign(tid)
        tracks.update_plan(self.out,"synthesizer","synthesizer",tid,"First missing step: every face separates.")
        for _ in range(2):
            self.finish(self.take("M"+str(self.msg["id"])))
        state=lambda: tracks.views(self.out)[0]["step"]
        self.assertEqual((state()["attempts"],state()["beside"]),(0,2))
        job=await self.assigned(tid)
        text=cmd.prompt(self.out,self.cfg,dict(job,number=1,role="researcher",seat="researcher#1"))
        self.assertIn("every face separates",text)
        self.assertIn("start where they stopped",text)
        job.update(number=3,state="running",started=1)
        with patch("hybrid.loop.ask",return_value="It stops at the outer face."):
            await engine.turn(self.out,self.cfg,None,job)
        self.assertTrue(job["report_ref"])
        import time
        db.save(self.out,dict(job,finished=time.time()+1))
        self.assertEqual((state()["attempts"],state()["beside"],state()["reports"]),(1,0,[job["report_ref"]]))
        self.assertEqual(self.pool()["step/"+tid]["previous_reports"],[job["report_ref"]])
        # track beside is removed; revising the plan instead resets step accounting naturally.
        with self.assertRaises(ValueError):
            await self.act("synthesizer",f"track beside {tid} {job['report_ref']}\nIt studies one gadget.")
        await self.act("synthesizer",f"track plan {tid} --new-step\nRevised chain: bridge then degree-5.")
        self.assertEqual(state()["attempts"],1)
        t,_=await self.act("immune",f"antibody pass {tid}\nattempted: Compared both\nwhy: survived_probe\nreopen_if: R\nmoved: Only degree 5 is left")
        db.write(self.out,"tracks/"+tid,dict(tracks.get(self.out,tid),moved_at=time.time()+5))
        self.assertEqual((t["target"],state()["attempts"]),(tid,0))

    async def test_an_agent_returns_to_the_lead_it_left_open(self):
        self.quiet.stop()
        tid=self.track()
        self.person("researcher","researcher_j1")
        self.person("researcher","researcher_j2")
        step="step/"+tid
        with patch.object(i,"reusable_researcher",return_value="researcher_j1"):
            job=self.take(step)
        self.assertNotIn("returning",job["data"])
        self.finish(job)
        offer=lambda: i.offer(self.out,self.cfg,board.read_all(self.out),db.rows(self.out),[],1,self.rng)
        back=offer()                                                 # the first return is certain
        self.assertEqual((back["target"],back["data"]["returning"],[q["source"] for q in back["data"]["sample"]]),
                         ("researcher_j1","M1",[step]))
        text=cmd.prompt(self.out,self.cfg,dict(back,number=1,role="researcher",seat="researcher_j1"))
        self.assertIn("You left this open in `M1`",text)
        # Nothing new to try: the trail ends, and the lead is open to a different angle.
        self.finish(back,declined=True)
        self.assertNotIn("returning",(offer() or {"data":{}})["data"])

    def test_visits_tire_and_only_a_changed_step_refreshes(self):
        lead=dict(key="k",source="step/T1",track="T1",standing=True,track_weight=1.0)
        self.person("researcher","researcher_j1")
        def visits(n):
            return [dict(id=f"{trial}-{v}",kind="investigation",state="done",target="researcher_j1",started=1e9+v*10,finished=1e9+v*10+9,
                         report_ref="M1",data=dict(sample=[lead]),choices={"k":"open"}) for v in range(1,n+1)]
        def stays(n,q=lead):
            nonlocal trial
            total=0
            for trial in range(300):
                total+=bool(i.trail(self.out,self.cfg,visits(n),[q]))
            return total/300
        trial=0
        self.assertEqual(stays(1),1.0)
        self.assertAlmostEqual(stays(4),0.5,delta=0.1)
        self.assertLess(stays(1,dict(lead,track_weight=0.1)),0.2)     # a faint lead does not hold anyone
        self.assertLess(stays(1,dict(lead,share=0.1)),0.2)            # nor does a step where the whole group keeps stopping
        self.assertEqual(stays(1,dict(lead,share=0.1,mutate=True)),1.0)
        # Another track that calls louder competes, a quieter one or a crowded one does not.
        def beside(own=lead,**other):
            nonlocal trial
            total=0
            for trial in range(300):
                total+=bool(i.trail(self.out,self.cfg,visits(1),[own,dict(dict(lead,key="o",source="step/T2",track="T2"),**other)]))
            return total/300
        self.assertEqual(beside(track_weight=0.5),1.0)
        self.assertEqual(beside(company=1),1.0)
        self.assertAlmostEqual(beside(dict(lead,company=1)),0.5,delta=0.1)
        self.assertEqual(beside(dict(lead,company=1),resting=True),1.0)
        with patch.object(i,"step_moved",return_value={"T1":1e9+45}):
            self.assertEqual(stays(4),1.0)

    def test_looking_for_another_way_in_tires_too_and_recovers(self):
        import time
        from store import tracks
        self.quiet.stop()
        tid=self.branch("Budget","researcher_j9")
        now=time.time()
        for n in range(4):
            self.hand(f"researcher_j{n}",tid,"done",started=now-9,finished=now,report_ref="M1")
        source="mutate/"+tid
        lead=self.pool()[source]
        self.assertEqual(lead["freshness"],1.0)
        for n in range(3):
            db.save(self.out,dict(self.hand(f"researcher_j{n}",tid),kind="investigation",state="done",started=now-9,finished=now,report_ref="M1",
                                  data=dict(sample=[lead],track=tid),choices={lead["key"]:"open"}))
        self.assertAlmostEqual(self.pool()[source]["freshness"],0.5,places=2)
        # An edited plan is no new search. Only time brings it back.
        db.write(self.out,"tracks/"+tid,dict(tracks.get(self.out,tid),plan="The same gap in other words."))
        self.assertAlmostEqual(self.pool()[source]["freshness"],0.5,places=2)
        self.assertGreater(self.pool(now+2*i.PHEROMONE_HALF_LIFE_S)[source]["freshness"],0.7)

    def test_a_crowded_track_leaves_room_for_a_neglected_one(self):
        self.quiet.stop()
        busy,empty=self.branch("Budget","researcher_j9"),self.branch("Swaps","researcher_j9")
        for n in range(3):
            self.hand(f"researcher_j{n}",busy)
        pool=self.pool()
        self.assertEqual((pool["step/"+busy]["company"],pool["step/"+empty]["company"]),(3,0))
        self.assertAlmostEqual(i.call(pool["step/"+empty]),4*i.call(pool["step/"+busy]),places=2)

    def test_a_draw_prefers_the_fresh_and_bars_nobody(self):
        import time
        now=time.time()
        lead=dict(key="k",source="step/T1",track="T1",standing=True)
        self.person("researcher","researcher_j1")
        def job(ago,**fields):
            return dict(dict(id=str(ago),kind="investigation",state="done",target="researcher_j1",started=now-ago-9,
                             finished=now-ago,report_ref="M1",data=dict(sample=[lead]),choices={"k":"open"}),**fields)
        def drawn(jobs,moved=0.0):
            rng=random.Random(4)
            with patch.object(i,"step_moved",return_value={"T1":moved}):
                return sum(bool(i.reusable_researcher(self.out,self.cfg,jobs,[lead],rng)) for _ in range(400))/400
        self.assertEqual(drawn([]),1.0)
        self.assertEqual(drawn([job(1,choices={"other":"open"})]),1.0)     # only shown the lead
        three=[job(1),job(2),job(3)]
        self.assertAlmostEqual(drawn(three),0.5,delta=0.08)                 # otherwise a newcomer
        self.assertAlmostEqual(drawn([job(n+2*1800) for n in (1,2,3)]),0.8,delta=0.08)     # time passes
        self.assertEqual(drawn(three,moved=now),1.0)                        # the step changed
        passed=[job(1,declined=True,choices={})]
        self.assertEqual((drawn(passed),drawn(passed,moved=now)),(0.0,1.0))

    def test_a_step_someone_just_left_open_draws_a_second_colleague(self):
        self.quiet.stop()
        tid=self.track()
        self.person("researcher","researcher_j1")
        step="step/"+tid
        self.finish(self.take(step))
        # An open report rests on verified lemmas too. That does not make it an answer.
        report=board.post(self.out,"researcher_j1","By L1 it stops at the outer face.")
        for j in db.rows(self.out):
            if j.get("report_ref"):
                db.save(self.out,dict(j,report_ref="M"+str(report["id"])))
        self.take(step)
        with patch.object(i,"verified_ids",return_value={"L1"}):
            self.assertTrue(self.pool()[step]["active_neighbors"])
            beside=self.take(step)
            self.assertNotIn(step,self.pool(__import__("time").time()+7200))   # the scent evaporates
        text=cmd.prompt(self.out,self.cfg,dict(beside,number=1,role="researcher",seat="researcher#2"))
        self.assertIn("Someone is working on this right now",text)

    def test_more_side_questions_share_the_same_attention(self):
        self.quiet.stop()
        tid=self.track()
        for n in range(11):
            self.post(f"Is example number {n} the smallest?")
        self.assign(tid)
        pool=list(self.pool().values())
        side=sum(i._item_weight(q) for q in pool if q.get("track") and not q.get("standing"))
        self.assertAlmostEqual(side,i.STEP_HALF,delta=0.01)
        self.assertAlmostEqual(i._item_weight(self.pool()["step/"+tid]),1.0+i.SPROUT_PULL,delta=0.01)

    async def test_work_without_a_track_is_never_refused(self):
        await self.act("strategist","start investigation\nquestion: Is six next?")
        job=next(j for j in db.rows(self.out) if j["data"].get("question")=="Is six next?")
        from hybrid import commands
        text=commands.prompt(self.out,self.cfg,dict(job,number=1,role="researcher",seat="researcher#1"))
        self.assertIn("not attached to a track",text)

    def test_an_answer_does_not_attract_more_work(self):
        import json,time
        question=dict(question="Q",qid="Q1",source="M1")
        def scent(text,verified):
            m=dict(id=9,text=text,ts=time.time(),type="post")
            return i._compute_pheromone(question,messages=[m],referrals=[],opsonizations=[],now=time.time(),verified=verified)
        self.assertGreater(scent("Q1 is stuck on faces",{"L1"}),1.5)
        self.assertEqual(scent("L1 settles Q1",{"L1"}),1.0)
        self.assertGreater(scent("L1 settles Q1",set()),1.5)         # L1 lost its verification
        (self.out/"lemmas").mkdir(exist_ok=True)
        (self.out/"lemmas"/"lemmas.json").write_text(json.dumps([dict(id="L1",ts="",author="a",statement="S",status="verified",
            scope="general",kind="lemma",depends=[],source=dict(attempt=0,strategy="s"),note="")]))
        lead="M"+str(self.msg["id"])
        board.post(self.out,"researcher_j9","L1 answers this",reply_to=self.msg["id"],parse_mentions=False)
        self.assertEqual(self.pool()[lead]["pheromone"],1.0)
        board.post(self.out,"researcher_j9","The outer face breaks it",reply_to=self.msg["id"],parse_mentions=False)
        self.assertGreater(self.pool()[lead]["pheromone"],1.5)

    def test_a_track_share_ignores_how_many_questions_it_has(self):
        import random
        from collections import Counter
        def lead(name,track,weight):
            return dict(question=name,group=name,track=track,track_weight=weight)
        pool=[lead(f"b{n}","T2",0.2) for n in range(60)]+[lead("a","T1",1.0),lead("c","",0.5)]
        rng=random.Random(1)
        got=Counter()
        for _ in range(3400):
            picked=i.one_track(pool,rng)
            self.assertEqual(len({q["track"] for q in picked}),1)
            got[picked[0]["track"]]+=1
        for track,share in (("T1",1/1.7),("T2",0.2/1.7),("",0.5/1.7)):
            self.assertAlmostEqual(got[track]/3400,share,delta=0.04)

    def test_a_draw_belongs_to_one_track(self):
        from store import questions
        first,second=self.track(),self.track()
        for n,name in enumerate(("Is A finite?","Is B planar?","Is C cubic?","Is D acyclic?")):
            questions.add(self.out,"researcher_j9",name,track=(first,second)[n%2])
        job=self.draw()
        self.assertEqual({q.get("track") or "" for q in job["data"]["sample"]},{job["data"].get("track","")})

    def test_hot_question_keeps_its_second_colleague(self):
        for n in range(3):
            board.post(self.out,"researcher_j9",f"Remark {n}",reply_to=self.msg["id"],parse_mentions=False)
        first=self.draw()
        db.save(self.out,dict(first,state="running",started=1))
        second=self.draw()
        self.assertNotEqual((second["id"],second["target"]),(first["id"],first["target"]))
        self.assertTrue(second["data"]["sample"][0]["active_neighbors"])
        self.assertTrue(i.revalidate(self.out,second,board.read_all(self.out)))
        self.assertEqual(db.job(self.out,second["id"])["state"],"ready")

    async def test_disposition_review_and_reopen(self):
        job=self.draw()
        key=job["data"]["sample"][0]["key"]
        decision=f"disposition {key} superseded M2\nA stronger result"
        with self.assertRaises(ValueError):
            await self.act("methodologist",decision)
        receipt,_=await self.act("researcher_j2",decision)
        self.assertFalse(receipt["confirmed"])
        self.assertTrue(i.recommendation_context(self.out,self.cfg,"teacher")["disposition_requests"])
        await self.act("teacher",decision)
        self.assertFalse(i.revalidate(self.out,job,board.read_all(self.out)))
        self.assertFalse(self.draw())
        await self.act("teacher",f"disposition {key} reopened M2\nMissing case")
        self.assertTrue(self.draw())

    async def test_propose_and_duplicate_curation(self):
        q1,_=await self.act("researcher_j1","propose\nquestion: Does L17 transfer to odd order?\nwhy: Needed for step 2")
        q2,_=await self.act("researcher_j2","propose\nquestion: Can L17 be used for odd-order graphs?\nwhy: Same obstacle")
        self.assertEqual(q1["id"],"Q1")
        self.assertEqual(q2["id"],"Q2")
        await self.act("teacher",f"disposition {q2['id']} duplicate {q1['id']}\nSame mathematical question as {q1['id']}")
        from store import questions as question_queue
        open_ids=[q["id"] for q in question_queue.open_queue(self.out)]
        self.assertIn(q1["id"],open_ids)
        self.assertNotIn(q2["id"],open_ids)

    async def test_blocked_until_verified(self):
        with patch("shared.lemma_bank.load",return_value=[dict(id="L8",status="proposed")]):
            await self.act("teacher","disposition M2 blocked L8\nNeeds the bound.")
            self.assertIsNone(self.draw())
        with patch("shared.lemma_bank.load",return_value=[dict(id="L8",status="verified")]):
            self.assertTrue(self.draw()["data"]["sample"][0]["reopened"])

    async def test_critic_can_pass_without_review(self):
        await self.act("connector","refer M2 @adversarial\nTry a triangle")
        j=self.draw()
        j["number"]=5
        with patch("shared.private_review.challenge",return_value=dict(outcome="INCONCLUSIVE")):
            await engine.challenge_lead(self.out,self.cfg,None,j)
        self.assertTrue(j["declined"])
        self.assertNotIn("witness_review",j)
        db.save(self.out,j)
        self.assertNotEqual(self.draw()["target"],"adversarial")

    async def test_critic_and_independent_check(self):
        await self.act("synthesizer","refer M2 @immune\nTry the odd case")
        j=self.draw()
        self.assertEqual(j["target"],"immune")
        j["number"]=5
        with patch("shared.private_review.challenge",return_value=dict(outcome="CANDIDATE",evidence="witness",limitations="check")):
            await engine.challenge_lead(self.out,self.cfg,None,j)
        self.assertEqual(db.job(self.out,j["witness_review"])["kind"],"verify")
        self.assertIn("provisional",board.read_all(self.out)[-1]["text"])

    def test_review_details_on_demand(self):
        (self.out/"problem.tex").write_text("long text "*500)
        row=dict(target="methodologist",role="methodologist",seat="methodologist",id="r",number=3,
                 watch="methodologist",kind="turn",data=dict(evidence=[dict(incident="duplicate",details="x"*8000)]))
        prompt=cmd.prompt(self.out,self.cfg,row)
        self.assertIn("duplicate",prompt)
        self.assertNotIn("x"*100,prompt)
        self.assertNotIn("long text",prompt)
        self.assertEqual(cmd.context(self.out,self.cfg,row,["review"])["evidence"],row["data"]["evidence"])

    async def test_finding_emits_open_question_to_queue(self):
        from store import questions as question_queue
        job=db.enqueue(self.out,"live","investigation","harness",{},target="researcher_j1")
        job.update(number=9,role="researcher",seat="researcher#1",state="running",line="topic")
        db.save(self.out,job)
        await actions.execute(
            self.out,self.cfg,job,
            *cmd.parse("finding\nclaim: Cut is even\nconditions: planar\nevidence: parity\nnext: test dual\nopen_question: Does L42 require parity?"),
            "find1",
        )
        qs=question_queue.open_queue(self.out)
        self.assertTrue(any("Does L42 require parity?" in q["question"] for q in qs))

    async def test_release_handoff_and_resolution(self):
        self.post("Is there a planar example?")
        self.post("Can the dual help?")
        job=self.draw()
        job.update(number=3,state="running",started=3)
        first,second,third=job["data"]["sample"]
        with patch("hybrid.loop.ask",return_value="A OPEN\nB RESOLVED\nHere is my partial result."):
            await engine.turn(self.out,self.cfg,None,job)
        db.save(self.out,job)
        dispatch.initialize(self.out,self.cfg)
        again=self.draw()
        leads={q["key"]:q for q in again["data"]["sample"]}
        self.assertEqual(set(leads),{first["key"],third["key"]})
        self.assertEqual(leads[first["key"]]["previous_reports"],[job["report_ref"]])
        self.assertFalse(leads[third["key"]]["attempts"])
        self.assertEqual(job["target"],again["target"])               # the third was only shown to them
        self.assertIsNone(self.draw())
        from hybrid import method_watch
        snapshot=method_watch.collaboration(self.out,db.rows(self.out))
        self.assertEqual([q["status"] for q in snapshot["investigations"][0]["choices"]],["open","resolved"])

    def test_active_selection_and_interruption(self):
        self.post("Is another approach possible?")
        job=self.draw()
        job.update(state="running",started=2)
        i.record_choice(job,"A TAKE\nI need a check.")
        db.save(self.out,job)
        other=self.draw()
        self.assertEqual(other["data"]["sample"][0]["key"],job["data"]["sample"][1]["key"])
        self.assertIsNone(self.draw())
        db.save(self.out,dict(job,state="failed"))
        self.assertEqual(self.draw()["data"]["sample"][0]["key"],job["data"]["sample"][0]["key"])

    def test_rejection_and_unmarked_text(self):
        job=self.draw()
        i.record_choice(job,"An example says A RESOLVED")
        self.assertNotIn("choices",job)
        db.save(self.out,dict(job,state="rejected"))
        self.assertIsNone(self.draw())

    async def test_specialists_and_exclusions(self):
        for role in ["teacher","connector","methodologist","extractor","cartographer","network",
                     "strategy_judge","lemma_verifier","structural_verifier","adversarial","strategist",
                     "key_prover","decomposer","strategist_1","literature_survey","regulator"]:
            self.person(role,specialty="faces" if role=="key_prover" else "")
        self.assertEqual({r["role"] for r in i.idle_people(self.out,self.cfg,[])},
                         {"decomposer","strategist_1","key_prover","literature_survey","regulator"})
        await self.act("teacher","refer M2 @lemma_verifier\nCheck")
        self.assertEqual(self.draw()["target"],"key_prover")
        self.post("What about two different faces?")
        self.assertTrue(self.draw()["target"].startswith("researcher_j"))

    def test_notices_do_not_reserve_idle_colleagues(self):
        self.person("researcher","researcher_j1")
        db.write(self.out,"deliveries/passive",dict(state="pending",target="researcher_j1",message=7))
        self.assertTrue(i.idle_people(self.out,self.cfg,[]))
        turn=db.enqueue(self.out,"reply","turn","human",dict(message=8),target="researcher_j1")
        self.assertFalse(i.idle_people(self.out,self.cfg,[turn]))

    def test_reference_is_not_prior_exposure(self):
        work=db.enqueue(self.out,"previous","investigation","strategist",
                        dict(question="Different question",body="Compare M2"),target="decomposer")
        db.save(self.out,dict(work,state="done",started=1))
        self.assertIsNotNone(self.draw())

    def test_shared_capacity_and_nonoverlap(self):
        for n in range(8):
            self.post(f"Can graph {n} be reduced?",f"researcher_j{n+1}")
        self.assign(self.track())
        queue=[]
        i.schedule(self.out,self.cfg,board.read_all(self.out),queue,3,0)
        self.assertEqual(len(queue),3)
        self.assertEqual(len({j["target"] for j in queue}),3)
        self.assertEqual(len({q["key"] for j in queue for q in j["data"]["sample"]}),9)
        self.assertIsNone(self.draw())

    def test_human_priority_and_commission_lottery(self):
        j=db.enqueue(self.out,"urgent","investigation","human",{},target="researcher_j1")
        self.assertIsNone(self.draw([j]))
        j["actor"]="strategist"
        j["started"]=1
        self.assertIsNone(self.draw([j]))
        j.pop("started")
        with patch.object(self.rng,"choice",return_value=False):
            self.assertIsNone(self.draw([j]))
        with patch.object(self.rng,"choice",return_value=True):
            self.assertIsNotNone(self.draw([j]))

    def test_approval_close_reopen(self):
        with patch("shared.family_chair.human_review",return_value=True):
            j=self.draw()
            self.assertEqual(j["state"],"approval")
            self.assertIsNone(self.draw())
            db.decisions(self.out,[dict(id=j["id"],revision=1,action="approve")])
        def change(action):
            board.post(self.out,"researcher",action,reply_to=self.msg["id"],context=dict(verb="thread"))
        change("close")
        self.assertFalse(i.revalidate(self.out,db.job(self.out,j["id"]),board.read_all(self.out)))
        self.assertEqual(db.job(self.out,j["id"])["state"],"withdrawn")
        change("reopen")
        self.assertNotEqual(self.draw()["id"],j["id"])

    def test_protected_sources_and_group_balance(self):
        board.post(self.out,"human","Private?",to=["teacher"],type="question")
        board.post(self.out,"researcher","Next idea? Try this",context={"research":True})
        for n in range(10):
            self.post(f"Does A imply property {n}?")
        self.post("A different approach?", "strategist_1")
        self.post("Another direction?", "key_prover")
        items=self.draw()["data"]["sample"]
        self.assertEqual(len(items),4)
        self.assertEqual(len({x["author"] for x in items}),3)
        self.assertFalse(any(q["question"]=="Private?" for q in items))

    def test_no_draw_during_opening_or_closure(self):
        j=db.enqueue(self.out,"reading","reading","harness",{})
        self.assertIsNone(self.draw())
        db.save(self.out,dict(j,state="done"))
        db.write(self.out,"closure",dict(state="closing"))
        self.assertIsNone(self.draw())

    def test_quorum_sensing_throng_attractant_crowding_and_evaporation(self):
        # 1. Cold routine question stays strictly solo when occupied (k=1, pheromone=1.0 < 1.8)
        cold_job = db.enqueue(
            self.out, "solo/1", "investigation", "harness",
            dict(question="Is every bridgeless cubic graph planar?", thread=f"M{self.msg['id']}"),
            target="researcher_j1",
        )
        cold_job.update(state="running")
        db.save(self.out, cold_job)
        pool = i.catalogue(self.out, board.read_all(self.out))
        avail_cold = list(i.available(pool, db.rows(self.out), [], messages=board.read_all(self.out)))
        self.assertEqual(avail_cold, [])

        # 2. Hot locus (active replies + opsonization seam) naturally pulls a 2nd Explorer with active_neighbors & pheromone/(1+k^2)
        board.post(self.out, "researcher_j1", "Found a 3-edge-cut obstruction on n=20", reply_to=self.msg["id"])
        board.post(self.out, "key_prover", "Does cyclic 5-connectivity block that cut?", reply_to=self.msg["id"])
        msgs = board.read_all(self.out)
        pool2 = i.catalogue(self.out, msgs)
        avail_hot = list(i.available(pool2, db.rows(self.out), [], messages=msgs))
        self.assertEqual(len(avail_hot), 1)
        item = avail_hot[0]
        self.assertGreaterEqual(item["pheromone"], i.THRONG_PHEROMONE_MIN)
        self.assertAlmostEqual(item["quorum_weight"], round(item["pheromone"] / 2.0, 3))
        self.assertEqual([n["address"] for n in item["active_neighbors"]], ["researcher_j1"])

        # 3. Natural evaporation: 6 hours later with no new replies, pheromone decays below threshold and locus cools back to solo
        avail_cooled = list(i.available(pool2, db.rows(self.out), [], messages=msgs, now=i._msg_ts(msgs[-1]) + 21600))
        self.assertEqual(avail_cooled, [])

        # 4. Membrane ceiling: once MAX_THRONG_CELLS (3) are active, crowding saturates completely
        for idx in (2, 3):
            extra = db.enqueue(
                self.out, f"solo/{idx}", "investigation", "harness",
                dict(question="Is every bridgeless cubic graph planar?", thread=f"M{self.msg['id']}"),
                target=f"researcher_j{idx}",
            )
            extra.update(state="running")
            db.save(self.out, extra)
        avail_full = list(i.available(pool2, db.rows(self.out), [], messages=msgs))
        self.assertEqual(avail_full, [])
