import { Package, tracePath } from './CircuitGeometry';
import { memo, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { MathText } from '../components/MathText';

export const HexProgress = memo(function HexProgress({percent}: {percent:number}) {
  const svg = useRef<SVGSVGElement>(null);
  const [size,setSize] = useState([0,0]);
  useLayoutEffect(() => {
    const observer = new ResizeObserver(([entry]) => {
      setSize([entry.contentRect.width,entry.contentRect.height]);
    });
    observer.observe(svg.current!);
    return () => observer.disconnect();
  },[]);
  const cells = useMemo(() => {
    const grid: [number,number][] = [];
    for (let x=0; x<size[0]+9; x+=15) {
      for (let y=x%30 ? 8.66 : 0; y<size[1]+7.8; y+=17.32) grid.push([x,y]);
    }
    return grid;
  },[size]);
  const target = Math.round(cells.length*Math.max(0,Math.min(100,percent))/100);
  // Keep already completed stages visible when opening a saved run.
  // For live changes each frame switches exactly one complete cell.
  const progress = useRef({ count:0, total:0 });
  useLayoutEffect(() => {
    if (!cells.length) return;
    const tiles = svg.current!.children;
    const state = progress.current;
    let frame = 0;
    if (state.total !== cells.length) {
      state.count = state.total ? Math.round(state.count*cells.length/state.total) : Math.max(0,target-60);
      state.total = cells.length;
      for (let i=0;i<tiles.length;i++) tiles[i].classList.toggle('lit',i<state.count);
    }
    const motion = matchMedia('(prefers-reduced-motion: reduce)');
    const tick = () => {
      const instant = motion.matches || document.documentElement.dataset.motion === 'off';
      do {
        if (state.count<target) tiles[state.count++].classList.add('lit');
        else if (state.count>target) tiles[--state.count].classList.remove('lit');
      } while (instant && state.count!==target);
      if (state.count!==target) frame=requestAnimationFrame(tick);
    };
    tick();
    return () => cancelAnimationFrame(frame);
  },[cells,target]);
  return <svg ref={svg} className="stage-hex" width="100%" height="100%" aria-hidden>
    {cells.map(([x,y],i)=><path key={i} transform={`translate(${x} ${y})`} d="M-9 0l4.5 -7.8h9L9 0 4.5 7.8h-9Z"/>)}
  </svg>;
});

interface NodeData { id:string; kind:string; status:string; label:string; cluster:string; text?:string }
interface Graph { nodes:NodeData[]; links:[string,string][]; clusters?:{id:string;label:string}[] }

export function matchesNode(graph:Graph,node:NodeData,query:string) {
  const route=graph.clusters?.find(c=>c.id===node.cluster);
  return [node.id,node.label,node.cluster,node.status,node.text,route?.label]
    .join(' ').toLowerCase().includes(query.trim().toLowerCase());
}

export function ProofCircuit({graph,query,selected,pick,zoom,changeZoom}:{
  graph:Graph; zoom:number; changeZoom:(value:number)=>void; query:string; selected:string|null; pick:(id:string)=>void;
}) {
  // Rank each node by the longest path from an input. Keep malformed cycles visible.
  const {points,edges,width,height} = useMemo(()=>{
    const points = new Map(graph.nodes.map(n=>[n.id,{n,rank:0,degree:0,angle:0,out:[] as string[],x:0,y:0}]));
    const edges = graph.links.flatMap(([a,b])=>{
      const src=points.get(a), dst=points.get(b);
      if (!src || !dst) return [];
      src.out.push(b);
      dst.degree++;
      return [{src,dst}];
    });
    const queue = [...points.values()].filter(p=>!p.degree);
    for (const p of queue) for (const id of p.out) {
      const dest=points.get(id)!;
      dest.rank=Math.max(dest.rank,p.rank+1);
      if (--dest.degree===0) queue.push(dest);
    }
    // An untried strategy has no prerequisites. Keep it with its peers so
    // its output cannot run through the middle of another route's plan.
    const strategyRank=Math.max(0,...[...points.values()].filter(p=>p.n.kind==='strategy').map(p=>p.rank));
    for (const point of points.values()) {
      if (point.n.kind==='strategy') point.rank=strategyRank;
    }
    const cols = new Map<number,typeof queue>();
    for (const p of points.values()) {
      if (!cols.has(p.rank)) cols.set(p.rank,[]);
      cols.get(p.rank)!.push(p);
    }
    // Stagger the incoming bank along a diagonal. Each tilted package's
    // outgoing terminal continues at 45 degrees before joining the bus.
    const depth=Math.max(1,...cols.keys());
    const skew=Math.min(220,Math.max(0,(cols.get(0)?.length ?? 1)-1)*38);
    const height=Math.max(310,...[...cols.values()].map(col=>col.length*78+100));
    const width=Math.max(600,depth*246+200+skew);
    for (const [rank,col] of cols) col.forEach((p,i)=>{
      const input=rank===0 && p.n.kind!=='theorem';
      p.angle=input ? 45 : 0;
      p.x=input ? 90+skew*(1-i/Math.max(1,col.length-1)) : 90+skew+rank*(width-180-skew)/depth;
      p.y=50+(i+.5)*(height-100)/col.length;
    });
    return {points:[...points.values()],edges,width,height};
  },[graph]);
  const [hover,setHover]=useState('');
  const focus=hover || selected;
  const pane=useRef<HTMLDivElement>(null);
  const drag=useRef<{x:number;y:number}|null>(null);
  useLayoutEffect(()=>{
    pane.current?.querySelector('[aria-pressed="true"]')?.scrollIntoView({block:'nearest',inline:'center'});
  },[selected]);
  return <div className="circuit-scroll" ref={pane}
    onPointerDown={e=>{
      if (e.pointerType!=='mouse'||e.button!==0||(e.target as Element).closest('.circuit-chip')) return;
      e.currentTarget.setPointerCapture(e.pointerId);
      drag.current={x:e.clientX+e.currentTarget.scrollLeft,y:e.clientY+e.currentTarget.scrollTop};
    }}
    onPointerMove={e=>{
      if (drag.current) e.currentTarget.scrollTo(drag.current.x-e.clientX,drag.current.y-e.clientY);
    }}
    onLostPointerCapture={()=>{drag.current=null}}
    onWheel={e=>{
      if (e.altKey) changeZoom(Math.max(.25,Math.min(3,(zoom||1)-Math.sign(e.deltaY)*.25)));
    }}>
    <svg viewBox={`0 0 ${width} ${height}`} style={{minWidth:width*zoom,minHeight:height*zoom,
      width:zoom>1?zoom*100+'%':'100%',height:zoom>1?zoom*100+'%':'100%'}} aria-label="Proof dependencies">
    {points.filter(p=>p.angle).map(p=>
      <path key={p.n.id} d={`M0 ${p.y-73} H${p.x-73} l23 23`}/>)}
    {edges.map(({src:a,dst:b},i)=>{
      const x=a.x+(a.angle?62:71), y=a.y+(a.angle?62:0);
      return <g key={i} className={focus===a.n.id || focus===b.n.id?'charged':''}>
        {a.angle!==0 && <path d={`M${a.x+50} ${a.y+50} L${x} ${y}`}/>}
        <path d={tracePath(x,y,b.x-71,b.y)}/>
        <rect x={x-3} y={y-3} width="6" height="6"/>
      </g>;
    })}
    {points.map(({n,x,y,angle})=>{
      const open=n.kind==='strategy' ? n.status!=='succeeded' :
        n.kind==='step' ? n.status!=='verified' : ['pending','blocked','failing','untried'].includes(n.status);
      const match=!query || matchesNode(graph,n,query);
      const label=n.kind==='theorem'?'THEOREM':n.id;
      return <g key={n.id} transform={`translate(${x} ${y}) rotate(${angle})`} role="button" tabIndex={0}
        className="circuit-chip" aria-label={n.label} aria-pressed={selected===n.id}
        opacity={match?1:.28} onPointerEnter={()=>setHover(n.id)} onPointerLeave={()=>setHover('')}
        onClick={()=>pick(n.id)} onKeyDown={e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();pick(n.id)}}}>
        <title>{n.label} / {n.status}</title>
        <Package open={open}/>
        {open ? <>
          <text x="-46" y="4" textLength={Math.min(43,label.length*7)} lengthAdjust="spacingAndGlyphs">{label.slice(0,12)}</text>
          <text x="44" y="4" className="chip-state" textLength={Math.min(45,(n.status||'open').length*6)} lengthAdjust="spacingAndGlyphs">{n.status||'open'}</text>
        </> : <>
          <text y="-1">{label.length>16?label.slice(0,15)+'...':label}</text>
          <text y="13" className="chip-state">{n.kind} / {n.status || n.cluster || 'target'}</text>
        </>}
      </g>;
    })}
  </svg></div>;
}

interface Route {
  id:string; name:string; status:string; attempts:unknown[]; progress_pct:number;
  steps:{status:string}[];
}
export function RouteRails({cards,pick,emptyTitle,emptySub,emptyTone='standby'}:{
  cards:Route[];
  pick:(id:string)=>void;
  emptyTitle?:string;
  emptySub?:string;
  emptyTone?:'standby'|'active'|'warn'|'bad';
}) {
  if (cards.length===0) {
    return <div className="route-rails is-empty">
      <div className="route-rails-empty" data-tone={emptyTone}>
        <div className="rre-kicker">ROUTE COMPARISON // 経路比較</div>
        <div className="rre-title">{emptyTitle || 'AWAITING STRATEGY MAP // 戦略待機'}</div>
        <p className="rre-sub">{emptySub || 'Candidate proof routes will line up side-by-side here as soon as the strategist panel finishes mapping.'}</p>
      </div>
    </div>;
  }
  return <div className="route-rails">
    {cards.map(c=>{
      const total=c.steps.length;
      const passed=c.steps.filter(step=>step.status==='verified').length;
      const phases:[string,boolean][]=[
        ['MAPPED',true],['ATTEMPTED',!!c.attempts.length],['PLAN STEPS',total>0],
        [`VERIFIED ${passed}/${total}`,total>0 && passed===total],['SUCCEEDED',c.status==='succeeded']
      ];
      return <button key={c.id} onClick={()=>pick(c.id)}>
        <strong>{c.id} // {c.status.toUpperCase()}</strong>
        <div><MathText text={c.name}/></div>
        {phases.map(([name,done],i)=><span key={i} data-done={done} style={{animationDelay:i*45+'ms'}}>{done?'✓ ':'· '}{name}</span>)}
        <b>BEST SCORE {c.progress_pct}%</b>
      </button>;
    })}
  </div>;
}

export function CallScope({calls}:{calls:{seconds:number;call:string;ok:boolean}[]}) {
  const recent=calls.slice(0,64).reverse();
  const peak=Math.max(0,...recent.map(c=>c.seconds));
  return <section className="call-scope">
    <header>CALL DURATION // {recent.length} RECORDS <span>PEAK {peak.toFixed(1)} s</span></header>
    <div>{recent.map((c,i)=><i key={i} title={c.call+' / '+c.seconds+'s'} data-ok={c.ok}
      style={{height:Math.max(3,100*c.seconds/(peak||1))+'%',animationDelay:i*6+'ms'}}/>)}</div>
  </section>;
}
