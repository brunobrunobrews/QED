from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import patch

from hybrid import actions, commands, discovery, events, initiative, loop, migrate, wakes
from shared import board, knowledge, lemma_bank as bank
from store import jobs as db, map as graph


class Discovery(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.p = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.p/"problem.tex").write_text("Example")
        self.cfg = {"decomposition":{"research":{"chair_led":True},"parallel":{"max_concurrent_agents":2}}}
        wakes.initialize(self.p,self.cfg)
        self.row = dict(target="researcher_j1",role="researcher",id="sample",kind="investigation",
                        seat="researcher#1",line="sample",data={})
        self.seq = 0

    async def send(self, command, row=None):
        self.seq += 1
        result,_ = await actions.execute(self.p,self.cfg,row or self.row,*commands.parse(command),"test/"+str(self.seq))
        return result

    def post(self,text,to=None):
        return board.post(self.p,"researcher_j2",text,to=to or [],context=dict(research=True))

    def notify(self):
        events.notify(self.p,board.read_all(self.p),self.cfg)
        return [m for m in board.read_all(self.p) if m["context"].get("listener")]

    def packet(self):
        return discovery.packet(self.p,events.records(self.p))

    def offers(self):
        return [q for q in initiative.offer_pool(self.p,self.cfg,board.read_all(self.p),db.rows(self.p))
                if q.get("connection")]

    async def read(self, decision=True, during=None):
        row = db.enqueue(self.p,"synthesis/"+str(len(db.rows(self.p))),"turn","orchestrator",
                         dict(watch="synthesizer",sources=[],evidence=[]),target="synthesizer")
        row.update(number=10,started=row["created"])
        async def answer(*a, **kw):
            if during:
                during()
            if not decision:
                return "PASS"
            pair = row["comparisons"][0]
            self.assertIn(pair["id"], a[5])
            return ("PASS\n```qed\nconnect "+pair["id"]+
                    "\nwhy: The construction applies.\ntest: Can the new method extend?\n```")
        with patch.object(loop,"ask",answer):
            await loop.turn(self.p,self.cfg,None,row)
        db.save(self.p,row)
        return row

    async def test_semantic_notice_and_coverage(self):
        await self.send("listen finding involutions --repeat")
        self.post("Self-inverse permutations")
        self.assertFalse(self.notify())
        task = await self.read(during=lambda:self.post("A later finding"))
        self.assertEqual(task["state"],"done")
        self.assertEqual(len(self.notify()),1)
        self.assertFalse(self.notify()[0]["context"]["request"])
        self.assertEqual(len(self.packet()),1)
        self.assertEqual(self.packet()[0]["finding"],"A later finding")
        await self.read(False)
        self.assertFalse(self.packet())
        self.assertIn("2",db.discussion_links(db.rows(self.p)))
        wakes.initialize(self.p,self.cfg)
        self.assertEqual(len(self.notify()),1)

    async def test_passive_even_for_orchestrator_and_no_directed_leak(self):
        for addr in ("strategist","methodologist","researcher_j4"):
            events.record(self.p,dict(target=addr),*commands.parse("listen finding braids"),"s"+addr)
        self.post("private braids",["researcher_j3"])
        self.assertFalse(self.notify())
        self.assertFalse(self.packet())
        self.post("braids")
        self.assertEqual(len(self.notify()),3)
        wakes.route(self.p,self.cfg)
        self.assertFalse(db.rows(self.p,"wake"))
        self.assertFalse(db.rows(self.p))
        self.assertFalse(self.packet())

    async def test_wake_is_opt_in_and_once(self):
        await self.send("listen finding cubes --wake")
        self.post("Third powers")
        await self.read()
        self.assertTrue(self.notify()[0]["context"]["request"])
        wakes.route(self.p,self.cfg)
        wakes.route(self.p,self.cfg)
        self.assertEqual([j["target"] for j in db.rows(self.p) if j["data"].get("message")],["researcher_j1"])

    async def test_cancellation_closure_and_independent_scope(self):
        self.post("Older work")
        sub = await self.send("listen finding a different expression")
        self.assertFalse(self.packet())
        await self.send("unlisten "+sub["revision"])
        sub = await self.send("listen finding a different expression --history")
        pair, = self.packet()
        forged=dict(self.row,watch="synthesizer",id="w",comparisons=[pair])
        with self.assertRaises(ValueError):
            await self.send("connect bogus\nwhy: evidence\ntest: first test",forged)
        db.write(self.p,"exposure",dict(independent=True))
        self.assertFalse(self.packet())
        db.write(self.p,"exposure",{})
        await self.send("unlisten "+sub["revision"])
        with self.assertRaises(ValueError):
            await self.send("connect "+pair["id"]+"\nwhy: evidence\ntest: check",forged)
        self.assertFalse(self.notify())

    async def test_checkpoint_to_recruitment_and_decline(self):
        await self.send("checkpoint\nestablished: Sufficient symmetry\nobstruction: No pairing\nnext: Check parity\nresume_when: An involution is found")
        self.assertTrue(knowledge.search(self.p,"pairing"))
        self.assertFalse(self.packet())
        self.post("A self-inverse permutation")
        await self.read()
        offer,=self.offers()
        self.assertFalse(self.notify())
        self.assertEqual(offer["question"],"Can the new method extend?")
        self.assertEqual(offer["sources"][-1],"M3")
        job=db.enqueue(self.p,"offer","investigation","harness",dict(sample=[offer]),target="researcher_j3")
        job.update(state="done",declined=True)
        db.save(self.p,job)
        self.assertFalse(self.offers())
        self.assertFalse(self.packet())

    async def test_literal_recruitment_and_correction(self):
        lemma=bank.add(self.p,"referee","A",0,0,0,scope="general")
        bank.set_status(self.p,lemma["id"],"verified")
        await self.send("listen finding twist --literal --recruit\nCan this apply here?")
        self.post("Use L1 to twist")
        self.assertFalse(self.notify())
        offer,=self.offers()
        row=db.enqueue(self.p,"offer","investigation","harness",dict(sample=[offer]),target="researcher_j5")
        self.assertTrue(initiative.revalidate(self.p,row,board.read_all(self.p)))
        bank.set_status(self.p,"L1","refuted")
        self.notify()
        self.assertFalse(self.offers())
        self.assertFalse(initiative.revalidate(self.p,row,board.read_all(self.p)))
        self.assertEqual(db.job(self.p,row["id"])["state"],"withdrawn")

    async def test_legacy_dispatch_and_retrospective_provenance(self):
        self.post("A")
        self.post("B")
        migrate.migrate(self.p,apply=True,retrospective=True)
        wakes.batch(self.p,flush=True)
        row,=db.rows(self.p)
        wakes.seat(self.p,row)
        self.assertEqual(row["target"],"synthesizer")
        text=json.dumps([dict(source=s,claim="census",conditions="even",evidence="a sample")
                         for s in row["data"]["sources"]])
        wakes.publish(self.p,row,text)
        note,=[r for r in knowledge.records(self.p) if "note-extracted" in r["id"]]
        self.assertEqual(set(note["statement"]["sources"]),set(row["data"]["sources"]))
        self.assertEqual(note["status"],"provisional")
        self.assertFalse(bank.load(self.p))
        self.assertFalse(db.read(self.p,"account"))
        report=migrate.migrate(self.p,apply=True,retrospective=True)[self.p.name]
        self.assertEqual(report["queued_revisions"],0)
        self.assertEqual(report["recorded_revisions"],len(row["data"]["sources"]))
        self.assertFalse(db.read(self.p,"migration").get("archived"))
        self.assertFalse(wakes.batch(self.p,flush=True))

    async def test_alias_dedup_and_distinct_requests(self):
        for _ in range(2):
            board.post(self.p,"human","Question",type="question",to=["teacher","extractor","connector","synthesizer"])
        wakes.route(self.p,self.cfg)
        self.assertEqual([j["target"] for j in db.rows(self.p)],["synthesizer","synthesizer"])

    async def test_graph_stale_and_advisory(self):
        for name in ("A","B"):
            bank.add(self.p,"referee",name,0,0,0,scope="general")
        edge=dict(relation="sufficient",why="case",confidence="low",**{"from":"L1","to":"L2"})
        row=dict(watch="synthesizer",target="synthesizer",id="s",data={})
        wakes.publish(self.p,row,json.dumps({"edges":[edge]}))
        self.assertIn("L2",graph.query(self.p,"what-if",["L1"],True)["reachable"])
        self.assertNotIn("L2",graph.query(self.p,"what-if",["L1"])["reachable"])
        bank.set_status(self.p,"L1","verified")
        self.assertFalse(graph.graph(self.p)["links"][0]["current"])
        self.assertNotIn("L2",graph.query(self.p,"what-if",["L1"],True)["reachable"])

    async def test_alternative_exposure(self):
        questions = commands.question_queue
        questions.write_state(self.p,"Prevailing direction")
        row=dict(self.row, data=dict(perspective="alternative",question="Try another approach"))
        self.assertNotIn("Prevailing direction",commands.prompt(self.p,self.cfg,row))
        self.assertIn("Prevailing direction",commands.lookup(self.p,self.cfg,"researcher#1","state_of_proof",[]))
        self.assertIn("Prevailing direction",commands.prompt(self.p,self.cfg,dict(row,conversation=[dict(answer="Idea")])))

    async def test_cancel_before_dispatch_and_deduplicate_public_reports(self):
        sub = await self.send("listen finding twist --repeat --wake")
        cmd = "finding\nclaim: twist bound\nconditions: simple\nevidence: enumeration\nnext: classify"
        await self.send(cmd,dict(self.row,target="researcher_j2"))
        await self.send(cmd,dict(self.row,target="researcher_j3"))
        self.assertEqual(len(self.notify()),1)
        self.assertFalse(self.packet())
        note, = (self.p/"research").glob("note-*.json")
        self.assertEqual(len(json.loads(note.read_text())["reports"]),2)
        await self.send("unlisten "+sub["revision"])
        wakes.route(self.p,self.cfg)
        self.assertFalse(db.rows(self.p))

    async def test_old_checkpoint_is_recovered_once_only_from_public_pages(self):
        d = dict(index=[],established="Lower bound",obstruction="No rotation",next="Test odd",
                 resume_when="New generating set")
        for key, audience in (("before",[]),("secret",["researcher_j8"])):
            actions.page(self.p,self.row,d,key)
            board.post(self.p,self.row["target"],"Original",to=audience,
                       context=dict(research=True,record="checkpoint",chair_dispatch=key))
        evidence = self.post("Generating function")
        for _ in range(2):
            wakes.initialize(self.p,self.cfg)
        checkpoint, = (self.p/"research").glob("checkpoint-*.json")
        self.assertEqual(json.loads(checkpoint.read_text())["source"],"before")
        pair, = self.packet()
        self.assertEqual(pair["source"],"M"+str(evidence["id"]))

    async def test_no_unseen_comparisons_consumed_by_pass(self):
        await self.send("listen finding involutions --repeat")
        for i in range(29):
            self.post("Permutation "+str(i))
        self.assertEqual(len(self.packet()),24)
        await self.read(False)
        self.assertEqual(len(self.packet()),5)
        await self.read(False)
        self.assertFalse(self.packet())

    async def test_adversarial_is_private_and_independent(self):
        verb,_ = commands.parse("adversarial\nFind a counterexample")
        self.assertIn(verb,db.PRIVATE)


    async def test_only_a_chosen_return_links_the_new_research(self):
        await self.send("checkpoint\nestablished: Local case\nobstruction: Gap\nnext: Is there a useful map?\nresume_when: Is a new map available?")
        self.assertFalse(initiative.catalogue(self.p,board.read_all(self.p)))
        self.post("A new function")
        await self.read()
        offer, = self.offers()
        job=db.enqueue(self.p,"return","investigation","harness",dict(sample=[offer]),target="researcher_j3")
        self.assertFalse(db.discussion_links([job]))
        self.assertFalse(self.offers())
        job["choices"]={"other":"take"}
        db.save(self.p,job)
        self.assertTrue(self.offers())
        self.assertFalse(db.discussion_links([job]))
        job["choices"]={offer["key"]:"open"}
        self.assertEqual(set(db.discussion_links([job])),{"2","3"})

    async def test_stranded_import_is_recovered_after_continue(self):
        source = "example/M3@original"
        old = db.enqueue(self.p,"historical","turn","orchestrator",dict(watch="extractor",sources=[source]),target="extractor")
        db.save(self.p,dict(old,state="done"))
        sid = "signals/"+db.key(source,"extractor")
        db.write(self.p,sid,dict(id=sid,source=source,target="extractor",issued=old["id"],
                                  retrospective=True,material="old claim",created=0))
        wakes.initialize(self.p,self.cfg)
        wakes.batch(self.p,flush=True)
        row, = [j for j in db.rows(self.p) if j["state"]=="ready"]
        wakes.seat(self.p,row)
        self.assertIn(source,commands.prompt(self.p,self.cfg,row))
        self.assertEqual(row["watch"],"synthesizer")
        wakes.publish(self.p,row,"[]")
        self.assertEqual(db.read(self.p,"imports/"+db.key(source))["state"],"reviewed")
        wakes.initialize(self.p,self.cfg)
        self.assertFalse(wakes.batch(self.p,flush=True))

    async def test_no_provenance_overtakes_active_curation(self):
        now = dict(id="signals/current",source="current",target="synthesizer",material="current",created=0)
        past = dict(now,id="signals/past",source="past",material="past",retrospective=True)
        for s in (now,past):
            db.write(self.p,s["id"],s)
        wakes.batch(self.p,flush=True)
        wakes.initialize(self.p,self.cfg)
        rows=[j for j in db.rows(self.p) if j["state"]=="ready"]
        self.assertEqual(len(rows),2)
        self.assertEqual({j["data"]["retrospective"]:j["data"]["sources"] for j in rows},
                         {True:["past"],False:["current"]})

    async def test_public_post_and_historical_mailbox_handle(self):
        await self.send("listen finding triple --repeat")
        await self.send("post\nNew triple", dict(self.row,target="researcher_j4"))
        self.assertEqual(len(self.notify()),1)
        self.assertFalse(self.packet())
        self.assertEqual(actions.targets(self.p,self.cfg,["@evidence_extractor","@teacher"]),["synthesizer"])

    async def test_retired_specialty_does_not_allocate_work(self):
        self.post("Can a twist help?")
        db.write(self.p,"network/old",dict(id="old",revision="old",author="researcher_j3",
                 kind="specialize",active=True,text="twist",created=0))
        pool=initiative.offer_pool(self.p,self.cfg,board.read_all(self.p),[])
        question=next(q for q in pool if "twist" in q["question"])
        self.assertEqual(question["interested"],[])
