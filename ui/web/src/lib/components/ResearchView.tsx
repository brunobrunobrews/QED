import { useEffect, useState } from 'react';
import { useBoard } from '../../Workspace';
import { publicHandle, roleName, lead } from '../roles';
import { KnowledgeBank } from '../views/RoutesView';
import { MathText } from './MathText';
import { ResearchListSkeleton } from './Skeleton';
import { Discuss } from './Discuss';
import { ResearchInbox } from './Institution';

type Work = {
  id:string; state:string; kind:string; actor:string; target:string; number?:number; sitting?:number;
  created:number; finished?:number; question:string; priority:number; parent?:number;
  why?:string; success?:string; stop?:string; direction?:string; thread?:number; child?:string;
  childState?:string; mode?:string; voluntary:boolean; watch?:string; sources:string[];
  waits:{message:number;to:string[]}[]; pending:string[]; interventions:{action:string;reason:string}[];
};
type Seat = {seat:string;address:string;question:string};
type Member = {id:string;label:string;current:boolean;root:boolean;live:boolean;mode:string;calls:number};
type Snapshot = {
  work:Work[];history:Work[];family:{limit:number;queued:number;calls:number;communication?:{messenger:number;reply:number};communicationQueued?:number;projects:Member[]};
  pages:{id:string;seat:string;created:number}[];
  account?:{statement:string;stale:boolean;sources:string[];created:number};report?:string;
  deliveries:{message:number;target:string;state:string}[];
};
type Contact = (address:string, message?:number)=>void;
const labels:Record<string,string> = {
  running:'Running',ready:'Ready',approval:'Needs approval',waiting:'Waiting',parked:'Parked',
  pipeline_wait:'Tight checkpoint',human_wait:'Waiting for you',child:'With subproject',
  done:'Completed',failed:'Failed',rejected:'Rejected',cancelled:'Cancelled',withdrawn:'Withdrawn',
  verify:'Independent check',adversarial:'Adversarial review',investigation:'Investigation',
  tight:'Tight pipeline',loose:'Lead prover',seminar:'Seminar',turn:'Research turn',pipeline:'Tight pipeline',submit:'Proof submission',
  prove:'Tight subproject',project:'Subproject',decompose:'Decomposition',strategize:'Strategy consultation',
  literature:'Literature survey',report:'Child report',
};
const waiting = ['waiting','child','human_wait','pipeline_wait','approval'];
const time = (t:number) => new Date(t*1000).toLocaleString(undefined,{month:'short',day:'numeric',hour:'2-digit',minute:'2-digit'});
const name = (id:string) => roleName(id).replace(' · Orchestrator action ', ' · #');
const kind = (w:Work) => w.watch ? 'Evidence review' : w.kind === 'turn' && w.target === 'strategist' ? 'Sitting' :
  w.kind === 'turn' && w.thread ? 'Board reply' : labels[w.kind] || w.kind;
export function pendingCount(s:any) {
  return (s?.approvals.length || 0)+(s?.decisions?.length || 0)+(s?.human.joined ? s.invitations?.length || 0 : 0);
}

export function ResearchStrip({state,running,overview,open}:{state:any;running:boolean;overview:boolean;open:()=>void}) {
  const count=pendingCount(state);
  if (!count && !overview) return null;
  const active=state.work.filter((w:Work)=>w.state==='running').length;
  const held=state.work.filter((w:Work)=>waiting.includes(w.state)).length;
  return <button type="button" onClick={open} className={'rs-strip'+(count?' attention':'')}>
    <strong>{state.mode==='loose'?'Loose':state.mode==='tight'?'Tight':'Hybrid'} research</strong>
    <span>{state.closure==='complete' ? 'Final report available' : running ?
      active+' running · '+held+' waiting' : state.work.length ? state.work.length+' saved items' : 'Research workspace'}</span>
    <b>{count ? count+' in your inbox' : 'Open research'} →</b>
  </button>;
}

function useResearch<T>(id:string,key='',version=0) {
  const [data,set]=useState<T>();
  const [error,fail]=useState(false);
  useEffect(()=>{
    const controller=new AbortController();
    let timer=0;
    async function load(){
      if(!document.hidden || key) try {
        const res=await fetch('/api/project/research?id='+encodeURIComponent(id)+key,{signal:controller.signal});
        if(!res.ok) throw new Error();
        const snap=await res.json();
        if(!controller.signal.aborted){set(snap);fail(false);}
      } catch {if(!controller.signal.aborted) fail(true);}
      if(!controller.signal.aborted && !key.startsWith('&page=')) timer=window.setTimeout(load,5000);
    }
    load();
    return ()=>{controller.abort();window.clearTimeout(timer);};
  },[id,key,version]);
  return {data,error};
}

export function BoardThread({id,message,links=[]}:{id:string;message:number;links?:{kind:string;state:string}[]}) {
  const [open,show]=useState(false);
  const {setTarget,setReplyTo}=useBoard();
  return <details className="research-thread" onToggle={e=>show(e.currentTarget.open)}>
    <summary>Discussion · M{message}
      {links.some(l=>l.kind==='investigation') && <> · Investigations {links.filter(l=>l.kind==='investigation').length}</>}
      {links.some(l=>l.state==='running') && <> · {links.filter(l=>l.state==='running').length} running</>}
      {links.some(l=>l.kind==='connector') && <> · Linked findings {links.filter(l=>l.kind==='connector').length}</>}
    </summary>
    {open && <Reading id={id} thread={message} contact={(from,n)=>{
      setTarget(from);
      if(n) setReplyTo({id:n,from});
      document.querySelector<HTMLTextAreaElement>('.board-compose-row textarea')?.focus();
    }}/>}
  </details>;
}

function Reading({id,page,thread,contact}:{id:string;page?:string;thread?:number;contact?:Contact}) {
  const {data,error}=useResearch<any>(id,page?'&page='+encodeURIComponent(page):'&thread='+thread);
  if (!data) return <p role="status">{error?'This record is unavailable.':'Reading…'}</p>;
  if (page) return <MathText block text={data.body||data.report||Object.values(data).join('\n\n')} />;
  return <div className="rs-discussion">{data.map((m:any)=><div key={m.id}>
    <small>M{m.id} · {name(m.from)} {m.context?.progress && '· Progress'}</small>
    <MathText text={m.text} block />
    {m.linkedWork?.map((w:any)=><details key={w.id} className="research-thread">
      <summary>{w.number ? '#'+w.number+' · ' : ''}{w.kind==='connector'?name('connector')+' · Advisory':w.seat+' · '+(labels[w.state]||w.state)}{w.report?' · Report M'+w.report:''}</summary>
      {w.text && <MathText text={w.text} block />}
      {w.answer && <MathText text={w.answer} block />}
    </details>)}
    {contact && !['human','orchestrator'].includes(m.from) &&
      <button type="button" onClick={()=>contact(m.from,m.id)}>Reply on Board ↗</button>}
  </div>)}</div>;
}

function WorkRow({item:w,id,running,contact,deliveries}:{item:Work;id:string;running:boolean;contact:Contact;deliveries:Snapshot['deliveries']}) {
  const [thread,select]=useState<number>();
  const [open,toggle]=useState(false);
  const who=w.target || (w.kind==='tight'?'strategist':w.actor);
  const state=!running && w.state==='running'?'Interrupted':labels[w.state]||w.state;
  const threads=Array.from(new Set([...(w.thread?[w.thread]:[]),...w.waits.map(r=>r.message)]));
  const status=w.pending.map(p=>labels[p]||p).concat(w.waits.map(r=>r.to.map(t=>name(t)).join(', ')));
  return <article className="rs-item" data-state={running || w.state!=='running'?w.state:'saved'}>
    <button type="button" className="rs-line" aria-expanded={open} onClick={()=>toggle(!open)}>
      <i/><span className="rs-itemtext">
        <span className="rs-by"><b>{name(who)}</b> · {kind(w)} {w.number && '#'+w.number}
          {w.voluntary?' · Volunteer':w.priority===2 && w.kind!=='turn'?' · Prioritized':''}</span>
        <strong>{w.question||w.child||w.why||kind(w)}</strong>
        {status.length>0 && <span className="rs-wait">Awaiting {status.join(' · ')}</span>}
        {w.child && <span>{w.child} · {w.mode} · {w.childState}</span>}
      </span>
      <span className="rs-status">{state}</span><span className="rs-caret">{open?'−':'+'}</span>
    </button>
    {open && <div className="rs-more">
      <small>{w.sitting ? 'Sitting '+w.sitting+' · ' : ''}{w.parent?'From #'+w.parent+' · ':''}
        Requested by {name(w.actor)} · {time(w.created)} {w.finished&&' → '+time(w.finished)}</small>
      {([['Question',w.question],['Reason',w.why],['Success condition',w.success],['Stop if',w.stop],
         ['Direction',w.direction],['Sources',w.sources.join(', ')]] as const).map(([k,v])=>v?
         <div key={k}><div className="rs-kicker">{k}</div><MathText block text={v}/></div>:null)}
      {w.interventions.map((m,i)=><p key={i}>{m.action} · {m.reason}</p>)}
      <div className="institution-row">
        {who && !['orchestrator','human','seminar'].includes(who) &&
          <button type="button" onClick={()=>contact(who)}>Message @{publicHandle(who)} ↗</button>}
        {threads.map(t=><button key={t} type="button" aria-pressed={thread===t}
          onClick={()=>select(thread===t?undefined:t)}>Discussion M{t}</button>)}
      </div>
      {thread && <><small>{deliveries.filter(d=>d.message===thread).map(d=>name(d.target)+' · '+d.state).join(' / ')}</small>
        <Reading key={thread} id={id} thread={thread} contact={contact}/></>}
      <small className="rs-id">{w.id}</small>
    </div>}
  </article>;
}

function People({seats,data,id,contact}:{seats:Seat[];data:Snapshot;id:string;contact:Contact}) {
  const [page,read]=useState('');
  return <section className="rs-people">
    {seats.length===0 && <p className="rs-empty">Colleagues appear here when they take their first turn.</p>}
    {seats.map(s=>{
      const active=data.work.filter(w=>w.target===s.address);
      const pages=data.pages.filter(p=>p.seat===s.seat).reverse();
      return <article key={s.seat}>
        <div className="institution-row"><strong>{name(s.address)}</strong>
          <small>{active.length ? active.map(w=>labels[w.state]||w.state).join(' · ') : 'Idle'}</small>
          <button type="button" onClick={()=>contact(s.address)}>@{publicHandle(s.address)} ↗</button></div>
        {s.question && <p>{s.question}</p>}
        {!!pages.length && <details><summary>Shared notebook · {pages.length}</summary>
          {pages.map((p,i)=><div key={p.id}>
            <button type="button" aria-expanded={page===p.id} onClick={()=>read(page===p.id?'':p.id)}>
              Page {pages.length-i} · {time(p.created)}</button>
            {page===p.id && <Reading id={id} page={p.id}/>}
          </div>)}</details>}
      </article>;
    })}
  </section>;
}

export function Institution({project,refresh,openProject,onBoard}:{
  project:any;refresh:()=>void;openProject:(id:string)=>void;onBoard:()=>void;
}) {
  const state=project.controls.institution;
  const id=project.meta.id;
  const count=pendingCount(state);
  const [section,choose]=useState(count?'Inbox':state.closure==='complete'?'Memory':'Work');
  const [filter,setFilter]=useState('All');
  const [search,query]=useState('');
  const [limit,more]=useState(30);
  const [revision,bump]=useState(0);
  const {data,error}=useResearch<Snapshot>(id,'',revision);
  const board=useBoard();
  const contact:Contact=(address,message)=>{
    board.setChannel(address); board.setTarget(address);
    board.setReplyTo(message?{id:message,from:address}:null);
    onBoard();
  };
  const family=data?.family;
  const seats:Seat[]=state.colleagues;
  const running=!!project.meta.running;
  const rows=(section==='History'?data?.history:data?.work)||[];
  const filtered=rows.filter(w=> (section==='History'||filter==='All'||(filter==='Waiting'?waiting.includes(w.state):w.state===filter.toLowerCase()))
    && [w.id,w.number,w.question,w.kind,w.target,w.actor,w.child,w.why,name(w.target),name(w.actor)].join(' ').toLowerCase().includes(search.toLowerCase().trim()));
  const tabs=[['Work',data?.work.length??state.work.length],['Inbox',count],['People',seats.length],['Memory',0],['History',0]] as const;
  const sitting=state.sitting || {};
  const loose=state.mode==='loose';
  const tight=state.mode==='tight';
  const leadership=loose?'Loose · Key Prover':tight?'Tight · Pipeline':
      'Hybrid · '+(family?.projects.find(p=>p.current)?.root===false?'Local':'Family')+' '+lead();
  const title=state.closure==='complete'?'Proof accepted':!running?project.meta.status:
      state.closure==='closing'?'Final report':loose?'Prover session':tight?'Pipeline running':
      sitting.waiting?'Awaiting '+(sitting.waiting.startsWith('I')?'an investigation':sitting.waiting):
      sitting.serial?'Sitting '+sitting.serial:'Opening sitting';
  return <div className="institution">
    <header className="rs-top">
      <div><div className="rs-kicker">{leadership}</div>
        <h2>Research</h2><span className="rs-sub">{title}{state.hitl?' · '+(state.human.joined?(state.human.available?'Contributor':'Away'):'Director'):' · Auto'}</span>
      </div>
      {family && <div className="rs-capacity" title="Concurrent model calls across the parent and linked subprojects, from the latest activity reports. Waiting conversations release their slot.">
        <div><b>{family.calls} / {family.limit}</b> research calls across family <span>{family.queued} queued</span></div>
        {family.communication&&<div>Messenger {family.communication.messenger} / 1 · Direct replies {family.communication.reply} / 1 <span>{family.communicationQueued} queued</span></div>}
        <div className="rs-meter">{Array.from({length:family.limit},(_,i)=><i className={i<family.calls?'used':''} key={i}/>)}</div>
      </div>}
    </header>
    {error && <p role="alert">Research data unavailable. {data?'Showing the previous snapshot. ':''}
      <button onClick={()=>bump(n=>n+1)}>Retry</button></p>}
    {section==='Work' && !state.closure && <Discuss project={project}/>}
    <div className="rs-columns">
      <main className="rs-panel">
        <nav aria-label="Research views">{tabs.map(([t,n])=>
          <button type="button" key={t} aria-pressed={section===t}
            onClick={()=>{choose(t);query('');more(30);setFilter('All');}}>
            {t}{n>0 && <span className={t==='Inbox'?'rs-count':''}>{n}</span>}</button>)}</nav>
        <ResearchInbox project={project} section={section} refresh={()=>{refresh();bump(n=>n+1);}}/>
        {(section==='Work'||section==='History') && <>
          <div className="rs-tools"><input type="search" aria-label="Find research" placeholder="Find a question or colleague" value={search}
            onChange={e=>{query(e.target.value);more(30);}}/>
            {section==='Work' && <select aria-label="Work state" value={filter} onChange={e=>{setFilter(e.target.value);more(30);}}>
              {['All','Running','Waiting','Ready','Parked'].map(f=><option key={f}>{f}</option>)}</select>}</div>
          {data && !filtered.length && <div className="rs-empty"><strong>{rows.length?'No matches':section==='History'?'No completed work yet':'No open work'}</strong>
            <p>{rows.length?'Try a different question or state.':section==='History'?'Finished investigations and decisions will appear here.':
              state.closure?'The final account is in Memory.':loose?'The Key Prover leads one session and can consult colleagues.':tight?'The pipeline leads the proof search. Follow each stage on Overview.':'The '+lead()+' begins with the theorem and Brief. Research appears here as colleagues join.'}</p></div>}
          {filtered.slice(0,limit).map(w=><WorkRow key={w.id} item={w} id={id} running={running} contact={contact} deliveries={data!.deliveries}/>)}
          {filtered.length>limit && <button className="rs-morebtn" onClick={()=>more(limit+30)}>Show more · {filtered.length-limit} remaining</button>}
        </>}
        {!data && !error && <ResearchListSkeleton />}
        {section==='People' && data && <People id={id} seats={seats} contact={contact} data={data}/>}
        {section==='Memory' && <div className="rs-memory">
          {data?.report && <details open><summary>Final research report</summary><MathText block text={data.report}/></details>}
          {data?.account && <details open><summary>Field Synthesizer’s family account {data.account.stale?'· Needs review':''}</summary>
            <MathText block text={data.account.statement}/><small>{data.account.sources?.join(' · ')}</small></details>}
          <KnowledgeBank projectId={id} expanded/>
        </div>}
      </main>
      <aside>
        <section className="rs-panel">
          <div className="rs-kicker">Project family</div>
          {family?.projects.map(p=><button className="rs-member" type="button" key={p.id} disabled={p.current}
            onClick={()=>openProject(p.id)}><b>{p.root?'':'↳ '}{p.label}</b>
            <small>{p.mode} · {p.live?p.calls+' active':'Offline'} {p.current?'· Here':'↗'}</small></button>)}
        </section>
        <section className="rs-panel">
          <div className="rs-kicker">Field Synthesizer’s account</div>
          {data?.account ? <><small>{data.account.stale?'Review pending · ':''}{time(data.account.created)}</small>
            <p>{data.account.statement}</p><button onClick={()=>choose('Memory')}>Read full account →</button></> :
            <p>Family findings and unresolved questions appear here after the Field Synthesizer’s first review.</p>}
        </section>
        <section className="rs-panel">
          <div className="rs-kicker">Participation</div>
          <p>{state.hitl ? state.human.joined ? state.human.topic||'You can contribute and still make director decisions.' :
            'Join as a contributor to receive invitations and share what you’re working on.' :
            'Colleagues can start investigations, Seminars and subprojects. Switch to HITL to review new work or join the team.'}</p>
          {state.hitl && <button onClick={()=>choose('People')}>{state.human.joined?'Manage availability':'Participation options'} →</button>}
          <button onClick={()=>contact(loose?'key_prover':'strategist')}>Message {loose?'Key Prover':lead()} ↗</button>
        </section>
      </aside>
    </div>
  </div>;
}
