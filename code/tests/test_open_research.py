"""Offline tests of opening continuity, initiative and process review."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from shared import board
from hybrid import actions
from hybrid import commands as cmd
from hybrid import wakes as dispatch
from hybrid import wakes as evidence
from store import jobs as db
from hybrid import method_watch
from shared import method_observations
from hybrid import events as net_events
from hybrid import opening as net
from hybrid import wakes as watcher_effort


class Research(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.out=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.cfg={"decomposition":{"research":{"chair_led":True},"strategist":{"count":3}}}
        (self.out/"problem.tex").write_text("The problem")
        dispatch.initialize(self.out,self.cfg)

    async def act(self,actor,text,source=None):
        row=dict(id="root",data={},target=actor,role=board.base_handle(actor),seat=actor,line=actor)
        return (await actions.execute(self.out,self.cfg,row,*cmd.parse(text),source or actor+text))[0]

    def ready(self):
        return list(dispatch.ready(self.out,self.cfg,board.read_all(self.out),{}))

    async def test_survey_precedes_readings_and_handoff_follows(self):
        from hybrid import loop as hybrid_engine
        from shared import knowledge
        import pipeline
        calls=[]
        (self.out/"human_help").mkdir(exist_ok=True)
        (self.out/"human_help"/"after_opening.md").write_text("Old route details")
        async def survey():
            self.assertFalse(db.rows(self.out))
            calls.append(1)
            folder=self.out/"related_info"
            folder.mkdir()
            (folder/"related_work_digest.md").write_text("Lemma with a source")
            pipeline.save_literature_notes(self.out)
            pipeline.save_literature_notes(self.out)
            return {"literature":"Opening digest"}
        for _ in range(2):
            await hybrid_engine.prepare_opening(self.out,self.cfg,survey)
        self.assertEqual(calls,[1])
        for r in db.rows(self.out):
            packet=r["data"]["packet"]
            self.assertNotIn("Old route details",str(packet))
            self.assertEqual(packet["survey"]["literature"],"Opening digest")
            self.assertEqual(len(packet["knowledge_bank"]),1)
            self.assertIn("Lemma with a source",packet["knowledge_bank"][0]["evidence"])
            self.assertEqual(packet["knowledge_bank"][0]["status"],"provisional")
            db.save(self.out,dict(r,state="done",result="A reading"))
        jobs=self.ready()
        self.assertTrue(any(j["data"].get("handoff")=="Old route details" for j in jobs))
        self.assertEqual(cmd.context(self.out,self.cfg,{"role":"researcher"},["handoff"]),"Old route details")
        self.assertTrue(knowledge.search(self.out,"Lemma"))

    async def test_opening_strategists_receive_bank_and_stop_condition(self):
        from hybrid import loop as hybrid_engine
        from shared import knowledge
        from unittest.mock import AsyncMock
        knowledge.record_literature(self.out,"Scoped result",source="Paper")
        net.opening(self.out,self.cfg)
        for i,r in enumerate(self.ready(),1):
            with patch("shared.private_review.ask",new=AsyncMock(return_value={"mechanism":"Idea"})) as ask:
                await hybrid_engine.perform(self.out,self.cfg,None,"",{},dict(r,number=i),None)
                task,packet=ask.await_args.args[-2:]
                self.assertIn("Knowledge Bank",task)
                self.assertIn("Leave the test unexecuted",task)
                self.assertIn("stop_if",task)
                self.assertIn("Scoped result",str(packet["knowledge_bank"]))
                self.assertTrue(packet["independent"])

    def test_previous_bank_informs_panel_without_certifying_local_proof(self):
        from shared import knowledge
        from shared import lemma_bank
        old=Path(self.enterContext(tempfile.TemporaryDirectory()))
        entry=dict(id="L8",statement="Claim under H",status="verified",kind="lemma",note="Earlier review")
        load=lemma_bank.load
        with patch("shared.lemma_bank.load",side_effect=lambda root: [entry] if Path(root)==old else load(root)):
            for _ in range(2):
                knowledge.import_handoff(self.out,old,"Earlier research")
        self.assertEqual(len(knowledge.strategy_reading(self.out,history=True)),1)
        self.assertFalse(lemma_bank.load(self.out))
        self.assertFalse(knowledge.strategy_reading(self.out))
        net.opening(self.out,self.cfg)
        for r in db.rows(self.out):
            prior,=r["data"]["packet"]["knowledge_bank"]
            self.assertEqual(prior["status"],"historical")
            self.assertEqual(prior["source_status"],"verified")
            self.assertIn("Claim under H",prior["statement"])

    async def test_literature_available_in_guided_and_hybrid_mail(self):
        from hybrid import mailbox as qed_mailbox
        from shared import knowledge
        from unittest.mock import AsyncMock
        for guided in (True,False):
            with patch("hybrid.loop.ask",new=AsyncMock(return_value="Source XYZ. Check the hypothesis.")):
                response=await qed_mailbox.check(self.out,self.cfg,dict(number=3,guided=guided),
                    {},"literature",dict(question="Find prior work"))
                self.assertIn("Source XYZ",response)
        self.assertEqual(len(knowledge.strategy_reading(self.out)),1)

    def test_barrier_survives_resume_and_failure(self):
        net.opening(self.out,self.cfg)
        for i in range(3):
            pending=self.ready()
            self.assertEqual({r["kind"] for r in pending},{"reading"})
            r=pending[0]
            db.save(self.out,dict(r,state="failed" if i==1 else "done",result="view"+str(i)))
            if i==0:
                dispatch.initialize(self.out,self.cfg)
                net.opening(self.out,self.cfg)
        with patch("shared.family_chair.human_review",return_value=False):
            jobs=self.ready()
        peers=[r for r in jobs if r["kind"]=="investigation"]
        self.assertEqual(len({r["target"] for r in peers}),2)
        self.assertTrue(all(board.base_handle(r["target"])=="researcher" for r in peers))
        self.assertEqual(peers[0]["data"]["panel"],peers[1]["data"]["panel"])
        self.assertEqual([p["reading"] for p in peers[0]["data"]["panel"]],["view0",None,"view2"])
        self.assertEqual([r["target"] for r in jobs if r["kind"]=="turn"],["strategist"])
        for i,r in enumerate(peers):
            r["number"]=10+i
            dispatch.seat(self.out,r)
            text=cmd.prompt(self.out,self.cfg,r)
            self.assertIn("view2",text)
            self.assertIn("your own",text)
        dispatch.initialize(self.out,self.cfg)
        net.opening(self.out,self.cfg)
        self.ready()
        self.assertEqual(len(db.rows(self.out)),6)

    def test_no_panel_and_approval(self):
        self.cfg["network"]=dict(opening=0,opening_peers=1)
        net.opening(self.out,self.cfg)
        with patch("shared.family_chair.human_review",return_value=True):
            self.assertEqual([r["target"] for r in self.ready()],["strategist"])
        self.assertEqual(db.rows(self.out)[0]["state"],"approval")

    async def test_open_discussion_and_volunteer(self):
        a,b="researcher_j1","detail_prover_j2"
        await self.act(b,"listen opportunity")
        offer=await self.act(a,"thread open discussion\nWhat changes at the boundary?")
        net_events.notify(self.out,board.read_all(self.out))
        dispatch.route(self.out,self.cfg)
        self.assertFalse(db.rows(self.out))
        self.assertEqual(len(db.rows(self.out,"listener")),1)
        job=await self.act(b,"volunteer --thread "+offer+"\nquestion: Why?\nwhy: Test case")
        self.assertEqual(db.job(self.out,job["id"])["target"],b)
        await self.act(a,"thread close "+offer+"\nDone")
        from store import questions as question_queue
        self.assertFalse(question_queue.open_queue(self.out))

    async def test_approval_does_not_transfer(self):
        with patch("shared.family_chair.human_review",return_value=True):
            jid=(await self.act("teacher","summon researcher\nquestion: Original"))["id"]
            db.decisions(self.out,[dict(id=jid,action="approve",revision=1)])
            await self.act("teacher","revise "+jid+"\nquestion: Different")
            j=db.job(self.out,jid)
            self.assertEqual((j["revision"],j["state"]),(2,"approval"))
            self.assertFalse(db.claim(self.out,jid,self.cfg))
            with self.assertRaises(ValueError):
                db.decisions(self.out,[dict(id=jid,action="approve",revision=1)])

    def test_opening_review_compares_peer_initiative_once(self):
        for name,actor,data in [("a","harness",dict(opening_peer=1)),
                                ("b","researcher_j1",dict(question="Try X"))]:
            j=db.enqueue(self.out,name,"investigation",actor,data,target="researcher_j2")
            db.save(self.out,dict(j,state="done",started=1,result="Try X"))
        for _ in range(2):
            method_watch.scan(self.out,self.cfg)
        signal,=db.rows(self.out,"signals")
        self.assertEqual(signal["material"]["preferences"][0]["proposal"],"Try X")
        self.assertEqual(signal["material"]["public_work"][0]["initiator"],"researcher_j1")

    async def test_process_review_is_advisory(self):
        for n in range(4):
            job=db.enqueue(self.out,str(n),"investigation","strategist",dict(question=str(n)),
                           target="researcher_j"+str(n+1))
            db.save(self.out,dict(job,state="done",started=n+1))
        for _ in range(2):
            method_watch.scan(self.out,self.cfg)
            evidence.batch(self.out,flush=True)
        work=[r for r in db.rows(self.out) if r["kind"]=="turn"]
        self.assertEqual(len(work),1)
        r=work[0]
        dispatch.seat(self.out,r)
        self.assertEqual(watcher_effort.reading(r),"deep")
        self.assertIn("replication",cmd.prompt(self.out,self.cfg,r))
        with self.assertRaises(ValueError):
            await actions.execute(self.out,self.cfg,r,*cmd.parse("summon researcher\nquestion: steal"),"test")
        evidence.publish(self.out,r,"PASS")
        self.assertFalse(db.rows(self.out,"wake"))
        for _ in range(2):
            evidence.publish(self.out,r,"UPDATE Try a different source.")
            dispatch.route(self.out,self.cfg)
        self.assertEqual(len(db.rows(self.out,"wake")),1)
        self.assertEqual(len([m for m in board.read_all(self.out) if m["from"]=="methodologist"]),1)
        self.assertFalse(db.rows(self.out,"insights"))
        self.assertEqual(len(db.rows(self.out)),5)

    def investigation(self,n):
        j=db.enqueue(self.out,"example/"+str(n),"investigation","strategist",
                     dict(question="Question "+str(n)),target="researcher_j"+str(n))
        j.update(state="running",number=n)
        db.save(self.out,j)
        return j

    async def test_methodologist_sets_followup_in_final_advice(self):
        from hybrid import loop as hybrid_engine
        a,b=self.investigation(12),self.investigation(17)
        review=db.enqueue(self.out,"review","turn","orchestrator",
                          dict(watch="methodologist",sources=[],evidence=[]),target="methodologist")
        review.update(number=18,watch="methodologist")
        answer="Keep peer initiative.\n```qed\nlisten settled current --wake --unless-peer\nCheck peer initiative.\n```"
        with patch("hybrid.loop.ask",return_value=answer) as ask:
            await hybrid_engine.turn(self.out,self.cfg,None,review)
        self.assertIn("Question 12",ask.call_args.args[5])
        self.assertEqual(review["state"],"done")
        self.assertTrue(any(m["text"]=="Keep peer initiative." for m in board.read_all(self.out)))
        db.save(self.out,review)
        db.save(self.out,dict(a,state="done"))
        db.save(self.out,dict(b,state="parked"))
        self.investigation(19)
        dispatch.initialize(self.out,self.cfg)
        net_events.notify(self.out,board.read_all(self.out))
        self.assertFalse(db.rows(self.out,"listener"))
        db.save(self.out,dict(b,state="failed"))
        for _ in range(2):
            net_events.notify(self.out,board.read_all(self.out))
            dispatch.route(self.out,self.cfg)
        follow,=[r for r in db.rows(self.out) if r["data"].get("watch") and r["id"]!=review["id"]]
        notice=follow["data"]["evidence"][0]["notice"]
        self.assertIn("Check peer initiative.",notice)
        self.assertIn("#17 failed",notice)
        self.assertNotIn("#19",notice)

    async def test_settled_listener_scopes_peer_activity_and_cancels(self):
        a,b=self.investigation(12),self.investigation(17)
        for n in (12,17):
            await self.act("methodologist",f"listen settled {n} --unless-peer --wake\nReassess")
        spare=await self.act("methodologist","listen settled current --wake\nTemporary")
        await self.act("methodologist","unlisten "+spare["revision"])
        db.enqueue(self.out,a["id"]+"/0/1","investigation",a["target"],{},target=b["target"])
        for j in (a,b):
            db.save(self.out,dict(j,state="done"))
        net_events.notify(self.out,board.read_all(self.out))
        msg,=[m for m in board.read_all(self.out) if m["context"].get("listener")]
        self.assertIn("#17",msg["text"])
        self.assertFalse(any(r["active"] for r in net_events.records(self.out) if r["kind"]=="listen"))
        with self.assertRaises(ValueError):
            await self.act("methodologist","listen settled current --wake\nEmpty selection")

    async def test_a_finished_number_does_not_stop_the_rest_from_being_followed(self):
        a,b=self.investigation(12),self.investigation(17)
        db.save(self.out,dict(a,state="done"))
        for text in ("12 17","12 current"):
            r=await self.act("methodologist",f"listen settled {text} --wake\nReview")
            self.assertEqual((r["jobs"],r["skipped"]),([b["id"]],"Not running, so not followed: #12"))
        with self.assertRaisesRegex(ValueError,"Running now: #17"):
            await self.act("methodologist","listen settled 12 --wake\nReview")
        db.save(self.out,dict(b,state="done"))
        with self.assertRaisesRegex(ValueError,"Nothing is running"):
            await self.act("methodologist","listen settled current --wake\nReview")

    async def test_followup_distinguishes_peer_requests_from_central_dispatch(self):
        a,b=self.investigation(14),self.investigation(15)
        for job,to in [(a,b["target"]),(b,"strategist")]:
            await self.act("methodologist",f"listen settled {job['number']} --wake --unless-peer\nReview")
            board.post(self.out,job["target"],"Please check this",to=[to],type="question",
                       context=dict(verb="ask",execution=job["id"],request=True))
            db.save(self.out,dict(job,state="done"))
        net_events.notify(self.out,board.read_all(self.out))
        msg,=[m for m in board.read_all(self.out) if m["context"].get("listener")]
        self.assertIn("#15",msg["text"])
        self.assertNotIn("#14",msg["text"])

    async def test_incident_subscription_is_scoped_and_one_shot(self):
        msg=board.post(self.out,"teacher","Old overlap")
        await self.act("methodologist",f"listen reply M{msg['id']} --wake\nCompare duplicated inputs")
        net_events.notify(self.out,board.read_all(self.out))
        self.assertFalse(db.rows(self.out,"listener"))
        board.post(self.out,"researcher_j1","New overlap reply",reply_to=msg["id"])
        for _ in range(2):
            net_events.notify(self.out,board.read_all(self.out))
            dispatch.route(self.out,self.cfg)
        self.assertEqual([j["data"].get("watch") for j in db.rows(self.out)],["methodologist"])

    async def test_volunteer_precedes_idle_and_old_replies_do_not_wake(self):
        db.write(self.out,"sitting",dict(db.read(self.out,"sitting"),serial=1))
        offer=await self.act("teacher","thread open discussion\nPossible approach")
        await self.act("researcher_j4","reply "+offer+"\nAn early reply")
        await self.act("teacher","listen reply "+offer+" --wake")
        net_events.notify(self.out,board.read_all(self.out))
        self.assertFalse(db.rows(self.out,"listener"))
        await self.act("researcher_j4","volunteer --thread "+offer+"\nquestion: Test?\nwhy: New case")
        self.assertEqual([r["target"] for r in self.ready()],["researcher_j4"])

    def test_surviving_argument_and_cycles(self):
        jobs=[]
        for n in (1,2):
            j=db.enqueue(self.out,"proof"+str(n),"submit","strategist",{})
            db.save(self.out,dict(j,verified=True,state="done"))
            db.write(self.out,"accepted/"+db.key(j["id"]),dict(support={}))
            jobs.append(j["id"])
        db.write(self.out,"closure",dict(state="complete",execution=jobs[0]))
        db.write(self.out,"acceptance-review",dict(execution=jobs[0],reason="withdrawn"))
        self.assertEqual(net.acceptance(self.out),"Accepted")
        rules=[dict(current=True,conclusion=a,premises=[b]) for a,b in [("A","B"),("B","A")]]
        self.assertEqual(set(net.unresolved_cycles(rules,{"A","B"})[0]),{"A","B"})
        self.assertFalse(net.unresolved_cycles(rules,{"A"}))

    def test_periodic_review_and_silent_reset(self):
        self.assertEqual(method_watch.interval(self.cfg),10)
        self.cfg["network"]={"method_review_every":2}
        def finish(n,**extra):
            j=db.enqueue(self.out,str(n),"investigation","harness",{},target="researcher_j1")
            db.save(self.out,dict(j,state="done",finished=n,**extra))
            method_watch.scan(self.out,self.cfg)
            evidence.batch(self.out,flush=True)
        finish(1)
        finish(2,declined=True)
        self.assertFalse(db.rows(self.out,"signals"))
        finish(3)
        finish(4)
        self.assertEqual(len(db.rows(self.out,"signals")),1)
        review=next(j for j in db.rows(self.out) if j["kind"]=="turn")
        db.save(self.out,dict(review,state="done",finished=5,result="PASS"))
        finish(6)
        self.assertEqual(len(db.rows(self.out,"signals")),1)
        finish(7)
        self.assertEqual(len(db.rows(self.out,"signals")),2)

    async def test_anomaly_stop_permissions_and_delivery(self):
        from shared import safe_stop
        with self.assertRaises(ValueError):
            await self.act("researcher","anomaly-stop\nRepeated launch failure","no")
        with self.assertRaises(ValueError):
            await self.act("methodologist","anomaly-stop","missing")
        with patch("shared.model_runner.run_dir",return_value=str(self.out)), patch("shared.model_runner.run_id",return_value="test"):
            for actor in ("methodologist","strategist"):
                result=await self.act(actor,"anomaly-stop\nRepeated launch failure",actor)
                self.assertTrue(result["anomaly_stop"])
            self.assertTrue(safe_stop.requested(self.out,"test"))
            self.assertTrue(safe_stop.stop_state(self.out,"test")["wrap_up"])
            self.assertFalse(safe_stop.requested(self.out,"next"))
            self.assertIn("Repeated launch failure",board.read_all(self.out)[-1]["text"])

    def test_observations_and_seats(self):
        method_observations.record(self.out,"teacher","Duplicate checks")
        self.cfg["network"]=dict(method_watch=False,methodologists=2)
        method_watch.scan(self.out,self.cfg)
        self.assertFalse(db.rows(self.out,"signals"))
        self.cfg["network"]["method_watch"]=True
        method_watch.scan(self.out,self.cfg)
        self.assertEqual(len(db.rows(self.out,"signals")),1)
        for target in ("methodologist_j2","methodologist"):
            j=db.enqueue(self.out,target,"turn","human",{},target=target)
            dispatch.seat(self.out,j)
            self.assertEqual(j["target"],target)
        with self.assertRaises(ValueError):
            actions.targets(self.out,self.cfg,["methodologist_j3"])
