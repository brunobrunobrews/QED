import { useEffect, useState } from 'react';
import { institutionalAction } from './Institution';
import './researchMap.css';

const lenses = ['Proof','Exploration','People','Attention','Methods','Gaps'];
type Item = {id:string; title:string; info:string; links:string[]; status:string; weight?:string};
export function ResearchMap({project}:{project:any}) {
  const id = project.meta.id;
  const [open, expand] = useState(false);
  const [lens, select] = useState('Proof');
  const [map, update] = useState<any>();
  const [focus, pin] = useState('');
  const [filter, search] = useState('');
  const [query, edit] = useState('gaps');
  const [result, show] = useState<any>();
  const [preview, previewMigration] = useState<any>();
  const [error, warn] = useState('');
  const [busy, setBusy] = useState(false);
  const [history, scrub] = useState(0);
  const [reason, setReason] = useState('');
  async function withdraw(){
    try{
      await institutionalAction(id,'withdraw-acceptance',{reason});
      update(await institutionalAction(id,'network',{}));
    }catch(e:any){warn(e.message);}
  }
  useEffect(()=>{
    if(!open) return;
    let alive=true;
    const load=async()=>{
      try {
        const data=await institutionalAction(id,'network',{});
        if(alive) {update(data);warn('');}
      } catch(e:any){if(alive) warn(e.message);}
    };
    void load();
    const timer=project.meta.running ? window.setInterval(load,12000):undefined;
    return ()=>{alive=false; window.clearInterval(timer);};
  },[open,id,project.meta.running]);
  async function run(migrate=false,apply=false) {
    setBusy(true); warn('');
    try {
      const data=await institutionalAction(id,migrate?'migrate-network':'network',migrate?{apply}:{query});
      if(migrate) previewMigration(data);
      else show(data);
    } catch(e:any){warn(e.message);} finally {setBusy(false);}
  }
  const items:Item[]=[];
  const people=(map?.roster??[]).map((r:any)=>r.address);
  const claims:any[]=Object.values(map?.claims??{});
  const args=map?.arguments??[];
  const records=map?.records??[];
  const work=map?.work??[];
  if(lens==='Proof'||lens==='Gaps'){
    for(const c of claims) if(lens==='Proof'||c.status!=='verified') items.push({
      id:c.id,title:c.id,info:c.text,links:[...c.depends],status:c.status});
    for(const r of args) if(lens==='Proof'||!r.current||!r.checked) items.push({
      id:r.id,title:r.id.slice(0,7),info:[r.statement,r.proof,r.review?.reason].join('\n'),
      links:r.premises,status:!r.current?'stale':r.checked?'checked':'proposed',weight:r.confidence});
    for(const r of args) items.find(x=>x.id===r.conclusion)?.links.push(r.id);
  }
  if(lens==='People'||lens==='Exploration'||lens==='Attention'||lens==='Methods') {
    for(const r of map?.roster??[]) items.push({id:r.address,title:r.address,info:r.question||r.seat,links:[],status:r.specialty||r.role});
    if(lens==='Exploration'||lens==='People') for(const w of work) items.push({
      id:w.id,title:w.question||w.id,info:w.question,links:[w.target],status:w.state});
    for(const r of records) if(lens==='Attention'?r.kind==='listen':lens==='Methods'?r.kind==='practice':
       ['community','specialize'].includes(r.kind)) items.push({id:r.id,title:r.text||r.target||r.kind,
       info:[r.text,r.trigger,r.target,r.revision].filter(Boolean).join('\n'),links:[r.author,...r.refs.split(',')],
       status:r.active===false?'inactive':r.kind});
  }
  const selected=items.find(x=>x.id===focus);
  const visible=items.filter(x=>(x.title+' '+x.info+' '+x.status).toLowerCase().includes(filter.toLowerCase()));
  const neighbors=selected?visible.filter(x=>x.id!==focus&&(x.links.includes(focus)||selected.links.includes(x.id))):visible;
  const plotted=(selected?[selected,...neighbors]:neighbors).slice(0,15);
  function pos(i:number){
    if(!i) return [300,180];
    const t=(i-1)*Math.PI*2/Math.max(1,plotted.length-1);
    return [300+213*Math.cos(t),180+144*Math.sin(t)];
  }
  const versions=map?.history??[];
  return <section className="rn card">
    <button className="rn-title" aria-expanded={open} onClick={()=>expand(!open)}>
      <strong>Research Map</strong><span>{open?'Collapse −':'Explore evidence, people and open questions  +'}</span>
    </button>
    {open&&<>
      <div className="rn-bar">{lenses.map(x=><button key={x} aria-pressed={lens===x} onClick={()=>{select(x);search('');}}>{x}</button>)}
        <input aria-label="Filter the map" placeholder="Find a claim or colleague" value={filter} onChange={e=>search(e.target.value)}/></div>
      {error&&<p role="alert">{error}</p>}
      {map&&<>
        <small>{claims.length} claims · {people.length} researchers · {visible.length} matches · {map.acceptance||'Research'} · {map.revision.slice(0,8)}</small>
        {map.acceptance==='Acceptance under review'&&<div className="rn-bar">
          <input value={reason} onChange={e=>setReason(e.target.value)} placeholder="Reason for withdrawing acceptance"/>
          <button disabled={project.meta.running||!reason.trim()} onClick={()=>void withdraw()}>Withdraw acceptance</button></div>}
        <div className="rn-grid">
          <div className="rn-list" aria-label="Map outline">{visible.map(x=><button key={x.id} aria-pressed={focus===x.id}
            onClick={()=>pin(focus===x.id?'':x.id)}>{x.title}<small>{x.status}</small></button>)}
            {!visible.length&&<p>No matching records yet.</p>}</div>
          <div>
          {plotted.length>0&&<svg viewBox="0 0 600 360" role="img" aria-label="Local connections, up to 15 nodes. Full results in the outline.">
            <defs><marker id="rn-end" markerWidth="6" markerHeight="6" refX="5" refY="3" orient="auto"><path d="M0 0 L6 3 L0 6Z" fill="currentColor"/></marker></defs>
            {plotted.map((x,i)=>x.links.map((key:string)=>{
              const j=plotted.findIndex(p=>p.id===key);
              if(j<0||j===i)return null;
              const [a,b]=pos(j),[c,d]=pos(i),dist=Math.hypot(c-a,d-b);
              return <line key={key} x1={a} y1={b} x2={c-(c-a)*16/dist} y2={d-(d-b)*16/dist} stroke="currentColor"
                strokeWidth={x.weight==='high'?3:x.weight==='medium'?2:1} strokeDasharray={['verified','checked'].includes(x.status)?'':'4 5'} markerEnd="url(#rn-end)"/>;
            }))}
            {plotted.map((x,i)=><g key={x.id} transform={'translate('+pos(i).join(',')+')'} onClick={()=>pin(focus===x.id?'':x.id)}>
              <title>{x.title}</title><circle r={i===0?13:8}/><text y={24} textAnchor="middle">{x.title.length>19?x.title.slice(0,18)+'…':x.title}</text>
            </g>)}
          </svg>}
          {selected?<><button onClick={()=>pin('')}>Clear focus</button><p>{selected.title} · {selected.status}</p><pre>{selected.info}</pre></>:
            <small>Select a node to isolate its neighbours. Dashed links are provisional or organizational.</small>}
          </div>
        </div>
        {map.links?.length>0&&<details><summary>Cartographer · {map.links.length} advisory relationships</summary>
          {map.links.map((e:any,i:number)=><p key={i}>{e.from} → {e.to} · {e.relation} · {e.confidence}<br/>{e.why}</p>)}</details>}
        {lens==='People'&&<details><summary>Family directory</summary>
          {(map.family??[]).map((r:any)=><p key={r.project+r.identity}>{r.project} · @{r.address}<br/><code>invite family/{r.identity}</code></p>)}</details>}
        {versions.length>0&&<details><summary>Evidence history · {versions.length} revisions</summary>
          <input type="range" aria-label="Evidence revision" min={0} max={versions.length-1} value={history} onChange={e=>scrub(+e.target.value)}/>
          <pre>{JSON.stringify(versions[history],null,2)}</pre></details>}
      </>}
      <form className="rn-bar" onSubmit={e=>{e.preventDefault();void run();}}>
        <input aria-label="Research Map query" value={query} onChange={e=>edit(e.target.value)} placeholder="what-if L1 --exploratory"/>
        <button disabled={busy}>Run query</button><button type="button" onClick={()=>{edit('gaps');show(null);}}>Clear</button></form>
      <small>Try requires L1, affects L1, without L1 or what-if --all-active-succeed. Scenarios never change the proof.</small>
      {result&&<pre>{JSON.stringify(result,null,2)}</pre>}
      <details><summary>Upgrade an existing project family</summary>
        <p>Preview identities and source counts. Applying preserves historical evidence and queues no model calls.</p>
        <button disabled={busy||project.meta.running} onClick={()=>void run(true)}>Preview migration</button>
        {preview&&<><pre>{JSON.stringify(preview,null,2)}</pre><button disabled={busy||project.meta.running} onClick={()=>void run(true,true)}>Apply migration</button></>}
      </details>
    </>}
  </section>
}
