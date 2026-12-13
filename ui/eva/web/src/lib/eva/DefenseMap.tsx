import { useId, useState, type CSSProperties } from 'react';
import './field.css';
import { MathText } from '../components/MathText';

interface Strategy {
  id:string;
  name:string;
  status:string;
  blocker?:string;
  main_obstacle?:string;
  steps:{id:string;status:string}[];
}

function installation(route:Strategy) {
  const open=route.steps.filter(s=>s.status!=='verified');
  const stopped=open.filter(s=>s.status==='failing'||s.status==='blocked');
  const tone=route.status==='succeeded'?'clear':
    stopped.length || ['exhausted','refuted','blocked','failed'].includes(route.status)?'blocked':'pending';
  return {open,stopped,tone};
}

const origin = 415;
// Tilt the aperture in camera space, then project each rim at its own Z.
const bevel = Math.SQRT2-1;
const vertices = [[-bevel,-1],[bevel,-1],[1,-bevel],[1,bevel],[bevel,1],[-bevel,1],[-1,bevel],[-1,-bevel]];
function project(x:number,y:number,z:number) {
  const scale = 1/(z-.26*x);
  return [origin+(48+265*x)*scale, 190+(146*y+17*x)*scale];
}
function rim(z:number, size=1, round=false) {
  const points = vertices.map(([x,y])=>project(x*size,y*size,z));
  if (!round) return 'M'+points.join('L')+'Z';
  const point = (i:number,offset:number) => points[i].map((v,j)=>.67*v+.33*points[(i+offset+8)%8][j]);
  return points.map((p,i)=>(i?'L':'M')+point(i,-1)+'Q'+p+' '+point(i,1)).join('')+'Z';
}
function blinkStyle(index:number) {
  return {'--delay':(index*.16-3.2)+'s'} as CSSProperties;
}

function Trace({route}: {route: Strategy}) {
  const {steps} = route;
  const first = steps.findIndex(s => s.status !== 'verified');
  // Keep the first open step visible even for long plans.
  const start = Math.max(0, Math.min(first < 0 ? steps.length : first - 5, steps.length - 12));
  const visible = steps.slice(start, start + 12);
  const uid = useId().replace(/:/g, '');
  // Project the field obliquely. The near rim opens out to the right.
  const pitch = Math.pow(.105, 1 / Math.max(5, visible.length-1));
  const layers = visible.map((step, i) => {
    const z = pitch ** -i;
    const active = start+i === first;
    const size = 1-(1-pitch)*(active ? .42 : .30);
    const outer = rim(z), edge = rim(z,size,true);
    return {step, active, outer, edge, z,
      band:outer+edge, left:project(-1,0,z)[0]};
  });
  const echoes = Array.from({length:Math.max(0,7-visible.length)},(_,i)=>pitch ** -(visible.length+i));
  const stop = layers.find(l => l.active)?.left ?? 840;
  return <svg className="at-scope" viewBox="0 0 900 380" role="img"
    aria-label={first >= 0 ? 'First unresolved step: '+steps[first].id : steps.length ? 'Plan steps verified' : 'Awaiting plan'}>
    <defs>
      <filter id={uid+'-mist'} x="-10%" y="-10%" width="120%" height="120%" colorInterpolationFilters="sRGB">
        <feTurbulence type="fractalNoise" baseFrequency=".095" numOctaves="3" seed="8" result="grain"/>
        <feDisplacementMap in="SourceGraphic" in2="grain" scale="17" xChannelSelector="R" yChannelSelector="G"/>
        <feGaussianBlur stdDeviation="1.35"/>
      </filter>
      <linearGradient id={uid+'-light'} x1="0" y1="0" x2=".8" y2="1">
        <stop stopColor="#fff7de"/>
        <stop offset=".38" stopColor="currentColor"/>
        <stop offset=".68" stopColor="#fff2cb"/>
        <stop offset="1" stopColor="currentColor"/>
      </linearGradient>
      <radialGradient id={uid+'-halo'}>
        <stop stopColor="white"/>
        <stop offset=".24" stopColor="currentColor" stopOpacity=".82"/>
        <stop offset="1" stopColor="currentColor" stopOpacity="0"/>
      </radialGradient>
    </defs>
    <path d="M20 190H880M415 12V368" stroke="currentColor" opacity=".35" strokeDasharray="3 7"/>
    <path d="M16 46V16H46M854 16H884V46M16 334V364H46M854 364H884V334" stroke="currentColor" fill="none"/>
    {!!steps.length && <g aria-hidden="true" fillRule="evenodd" fill="currentColor">
      {echoes.map((z,i)=><g key={i} style={blinkStyle(i+visible.length)}>
        <path className="at-blink" d={rim(z)+rim(z,.84,true)} opacity=".48"/>
      </g>)}
      <g>
        <circle className="at-core" cx={origin} cy="190" r="35" fill={'url(#'+uid+'-halo)'}/>
        <path d="M385 193L413 186L487 175L417 194Z" fill="#fff8db"/>
      </g>
    </g>}
    {layers.map(({step,band,outer,active,edge,z},i) =>
      <g key={step.id+step.status} style={blinkStyle(i)}>
        <g style={{animationDelay:i*40+'ms'}}
          className={active ? 'at-hot' : step.status==='verified' ? 'at-passed' : ''}
          opacity={active ? 1 : step.status==='verified' ? .34 : .83}>
          <title>{step.id+' / '+step.status}</title>
          <path d={edge} stroke="currentColor" fill="none" strokeWidth={Math.max(2,12/z)}
            filter={i<4 ? 'url(#'+uid+'-mist)' : undefined} opacity=".78"/>
          <g className={step.status==='verified' ? '' : 'at-blink'}>
            <path d={band} fill={'url(#'+uid+'-light)'} fillRule="evenodd"/>
            <path d={outer} fill="none" stroke="#fff7df" strokeWidth={active ? 2.5 : 1}
              strokeDasharray={step.status==='verified' ? '8 4' : undefined}/>
          </g>
          {step.status!=='verified' && <path d={outer} className="at-glint" pathLength="100"
            fill="none" stroke="#fff9da" strokeWidth="3" strokeDasharray="7 43"/>}
        </g>
      </g>)}
    <text x="37" y="50">OBLIQUE VIEW</text>
    <text x="37" y="343">{steps.length ? 'LAYERS '+(start+1)+'-'+(start+visible.length)+' / '+steps.length : 'AWAITING PLAN'}</text>
    {!!steps.length && <>
      <path className="at-ray" d={'M28 190H'+stop} stroke="#fff1cd" strokeWidth="3" pathLength="1"/>
      {layers.map(({step,left}) => step.status==='verified' &&
        <circle key={step.id} cx={left} cy="190" r="5" fill="#10241d" stroke="#85e7bb" strokeWidth="2"/>)}
      <g transform={'translate('+stop+' 190)'} className="at-contact">
        <g className="at-flare"><ellipse rx="56" ry="38" fill={'url(#'+uid+'-halo)'}/>
        <path fill="#fff8de" d="M-89 0L-5 -4L0 -37L4 -4L48 0L4 4L0 34L-4 4Z"/>
        <circle className="at-hot" r="8" fill="#fff4d2"/></g>
        <circle className="at-wave" r="7" fill="none" stroke="currentColor" strokeWidth="2"/>
        <circle className="at-echo" r="7" fill="none" stroke="currentColor"/>
        <path d="M-8 -12L-65 -79H-189" stroke="currentColor" fill="none"/>
        <text x="-70" y="-88" textAnchor="end">{first < 0 ? 'VERIFIED' : 'STEP '+(first+1)}</text>
      </g>
    </>}
  </svg>;
}

export function DefenseMap({routes,selected,pick}:{
  routes:Strategy[]; selected?:Strategy; pick:(id:string)=>void;
}) {
  const [replay, setReplay] = useState(0);
  if (!selected || !routes.length) return <p>No routes match this filter.</p>;
  const {open, stopped, tone} = installation(selected);
  const count = selected.steps.length;
  const obstacle = selected.blocker || selected.main_obstacle;
  const traceKey = JSON.stringify([selected.id, open[0]?.id, count, tone, replay]);
  return <section className="at-panel" data-tone={tone} aria-label="Theorem defense system">
    <nav aria-label="Proof routes">
      {routes.map(route => {
        const state = installation(route);
        const done = route.steps.length - state.open.length;
        return <button key={route.id} type="button" data-tone={state.tone}
          aria-pressed={selected.id===route.id} onClick={()=>pick(route.id)}>
          <span>{route.id} / {route.status}</span>
          <strong><MathText text={route.name}/></strong>
          <span>{route.steps.length ? done+' / '+route.steps.length+' verified' : 'No plan'}</span>
          <i><i style={{width:(100*done/Math.max(1,route.steps.length))+'%'}}/></i>
        </button>;
      })}
    </nav>
    <div className="at-display">
      <div className="at-head"><b>A.T. FIELD</b><span>{selected.id} // {selected.status}</span></div>
      <Trace key={traceKey} route={selected}/>
    </div>
    <div className="at-report">
      <div aria-live="polite">
        <strong>{count-open.length} / {count} verified · {open.length} open · {stopped.length} blocked or failing</strong>
        <div>{open.length ? 'First unresolved step · '+open[0].id+' / '+open[0].status :
          tone==='clear' ? 'Route succeeded' : count ? 'All plan steps verified' : 'Awaiting plan'}</div>
        {tone!=='clear' && obstacle && <MathText text={obstacle}/>}
      </div>
      <button type="button" disabled={!count} onClick={()=>setReplay(n=>n+1)}>↻ Replay trace</button>
    </div>
    {!!open.length && <details><summary>Open steps ({open.length})</summary>
      <div className="barrier-steps">{open.map(s=>
        <span key={s.id} data-state={s.status}>{s.id} / {s.status}</span>)}</div>
    </details>}
  </section>;
}
