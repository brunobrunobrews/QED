"""Local, single-turn Hybrid mailbox. The dispatcher binds the sender to the active turn."""
from pathlib import Path
import json
import os
import sys
import time
import uuid


def main():
    if len(sys.argv)<3:
        raise SystemExit("Usage: hybrid_tool.py mailbox verb [arguments] < body")
    folder=Path(sys.argv[1])
    if not (folder/"open").is_file():
        raise SystemExit("This turn has ended.")
    name=uuid.uuid4().hex
    path=folder/(name+".tmp")
    import shlex
    body="" if sys.argv[2] in ("help","status","who","knowledge","history","projects","board","graph","ack") or sys.stdin.isatty() else sys.stdin.read()
    path.write_text(shlex.join(sys.argv[2:])+"\n"+body,"utf8")
    os.replace(path,folder/(name+".request"))
    answer=folder/(name+".result")
    start=time.monotonic()
    while not answer.is_file():
        if not (folder/"open").exists() or time.monotonic()-start>60:
            raise SystemExit("Receipt unresolved. Check Board history before retrying.")
        time.sleep(.1)
    print(answer.read_text("utf8"))


if __name__=="__main__":
    main()


async def call(out,cfg,row,params,runner):
    import asyncio
    import decision_inbox
    import hybrid_store as db
    import hybrid_actions as actions
    import hybrid_commands as cmd
    import model_runner
    import prompt_text
    import subprojects as sp
    import family_chair
    import safe_stop
    import tempfile

    chair=row["role"]=="strategist" and not row.get("guided")
    n=row["number"]
    run=model_runner.run_id(out)
    if chair and run:
        decision_inbox.start(out,n,run)
    with tempfile.TemporaryDirectory(prefix="qed-turn-",dir=out,ignore_cleanup_errors=True) as scratch:
        path=Path(scratch)
        (path/"open").touch()
        guided=row.get("guided")
        params["prompt"]+="\n"+prompt_text.load("hybrid/help#guided" if guided else "hybrid/help#live",
                                    python=sys.executable, tool=str(Path(__file__).resolve()),
                                    mailbox=str(path.resolve()) if guided else path.name)
        task=asyncio.create_task(runner(**params))
        try:
            previous=None
            while not task.done():
                for request in path.glob("*.request"):
                    if request.is_symlink() or len(request.stem)!=32:
                        continue
                    try:
                        verb,data=cmd.parse(request.read_text("utf8"))
                        if (verb not in cmd.READS | {"ask","invite","post","reply","ack","note","finding","observe"}
                                or data.get("wait")):
                            raise ValueError("Use a fenced command at the end of this turn.")
                        result,_=await actions.execute(out,cfg,row,verb,data,row["id"]+"/"+request.stem)
                    except (ValueError,OSError) as exc:
                        result=dict(error=str(exc))
                    sp.write(request.with_suffix(".result"),dict(result=family_chair.without_meters(
                        json.dumps(result,ensure_ascii=False,default=str))))
                    request.rename(request.with_suffix(".sent"))
                messages=cmd.mail(out,row)
                if chair and run:
                    messages+=decision_inbox.view(out,n).get("messages",[])
                state=db.job(out,row["id"])
                notice=state.get("yield")
                if db.read(out,"closure"):
                    notice="Save progress and finish. The theorem was accepted."
                context=dict(mail=messages,checkpoint=notice,interventions=state.get("interventions",[]))
                if context!=previous:
                    sp.write(path/"inbox.json",json.loads(family_chair.without_meters(
                        json.dumps(context,ensure_ascii=False))))
                    previous=context
                await asyncio.wait([task],timeout=.65)
            return task.result()
        finally:
            if chair and run:
                decision_inbox.finish(out,n)
            (path/"open").unlink(missing_ok=True)
            if not task.done():
                await asyncio.gather(task,return_exceptions=True)


def guided(out,cfg,leader,runner):
    """Attach the shared nonblocking mailbox without changing a stage's answer format."""
    import agent_runner
    import board
    import hybrid_store as db
    import model_runner

    async def equipped(*args,**kwargs):
        params=agent_runner.arguments(args,kwargs)
        name=params.get("call_name") or ""
        role=model_runner._board_handle_for_call(name)
        if (not name.startswith(("loose_prover_", "key_prover", "detail_prover", "single_prover",
                                  "decomposer", "strategist", "literature_survey"))
                or not role or name.endswith("_subagent") or len(args)>4):
            return await runner(*args,**kwargs)
        target=board.address(name) or role
        seat="pipeline/"+target
        db.write(out,"roster/"+db.key(seat),dict(seat=seat,address=target,role=role,
                 question=leader["data"]["question"],last=leader["id"],created=leader["created"]))
        row=dict(leader,role=role,target=target,seat=seat,guided=True)
        return await call(out,cfg,row,params,runner)
    return equipped
