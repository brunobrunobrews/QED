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

function MainBarrier({route}:{route:Strategy}) {
  const steps=route.steps;
  const first=steps.findIndex(s=>s.status!=='verified');
  const cleared=steps.filter(s=>s.status==='verified').length;
  const pitch=285/Math.max(1,steps.length);
  const gateX=(i:number)=>422+(i+.5)*pitch;
  const stop=first>=0 ? gateX(first) : steps.length ? 744 : 402;
  return <div className="defense-hub">
    <svg viewBox="0 0 780 176" role="img" aria-label={`Theorem main barrier, ${route.id}, ${cleared} of ${steps.length} plan steps verified`}>
      <defs>
        <linearGradient id="beam-core" x1="0" x2="0" y1="0" y2="1">
          <stop stopColor="#5c0509"/><stop offset=".46" stopColor="#ff3023"/>
          <stop offset=".5" stopColor="#ffd6a8"/><stop offset=".57" stopColor="#ff392f"/><stop offset="1" stopColor="#600807"/>
        </linearGradient>
        <linearGradient id="beam-wing">
          <stop stopColor="#cc181b"/><stop offset="1" stopColor="#450408"/>
        </linearGradient>
        <pattern id="barrier-scale" width="12" height="8" patternUnits="userSpaceOnUse">
          <path d="M0 0v6" stroke="#d55337" strokeWidth="2"/>
        </pattern>
      </defs>
      <path d="M2 12L12 2H778V164L768 174H2Z" fill="#100506" stroke="#c43322"/>
      <path d="M15 16H192 M15 154H192" stroke="#9a261a"/>
      <text x="19" y="40" className="barrier-caption">THEOREM</text>
      <text x="19" y="65" className="barrier-caption">MAIN BARRIER</text>
      <text x="20" y="92">{route.id.slice(0,15)} / VERIFIED</text>
      <text x="19" y="119" className="barrier-count">{String(cleared).padStart(2,'0')} / {String(steps.length).padStart(2,'0')}</text>
      <text x="20" y="143">{first>=0?'HALT '+steps[first].id.slice(0,15):steps.length?'LINE CLEAR':'AWAITING PLAN'}</text>
      <g transform="translate(0 88) skewX(16)">
        <rect x="228" y="-84" width="512" height="8" fill="url(#barrier-scale)"/>
        <rect x="228" y="76" width="512" height="8" fill="url(#barrier-scale)"/>
        {[-52,-26,0,26,52].map(y=><path key={y} d={`M218 ${y}H747`} stroke="#4a1210"/>)}
        <path d="M216 -68h22v20h49v15h47v14h53v38h-53v14h-47v15h-49v20h-22Z" fill="url(#beam-wing)"/>
        <path d="M216 -68V68 M245 -42V42" stroke="#ff422c" strokeWidth="3"/>
        {steps.map((step,i)=>{
          const color=step.status==='verified'?'#79ffbd':step.status==='blocked'||step.status==='failing'?'#ff3321':'#ff902e';
          const w=Math.min(18,pitch*.66);
          return <g key={step.id} transform={`translate(${gateX(i)} 0)`}>
            <title>{step.id} / {step.status}</title>
            <rect x={-w/2} y="-71" width={w} height="142" fill="#311111" stroke={color} strokeWidth=".8"/>
            <path d="M0 -67V-12M0 12V67" stroke={color} strokeWidth={w*.65} strokeDasharray="11 3 3 4"/>
            <path d="M0 -48v11M0 37v11" stroke="#fff3d1" strokeWidth={w*.38}/>
            {step.status!=='verified' && <rect x={-w/2} y="-10" width={w} height="20" fill={color}/>}
          </g>;
        })}
        <g key={route.id+'-'+stop} className="barrier-ray">
          <rect x="224" y="-9" width={stop-224} height="18" fill="url(#beam-core)"/>
          <path d={`M224 0H${stop}`} stroke="#ffebce" strokeWidth="2"/>
          <circle cx={stop} r="4" fill="#ffedca"/>
        </g>
      </g>
    </svg>
  </div>;
}

export function DefenseMap({routes,selected,pick}:{
  routes:Strategy[]; selected?:Strategy; pick:(id:string)=>void;
}) {
  if (!selected || !routes.length) return <p>No routes match this filter.</p>;
  const {open,stopped,tone}=installation(selected);
  return <section className="defense-map">
    <div className="defense-grid">
      <div className="defense-field">
        <MainBarrier route={selected}/>
        {routes.map((route,i)=>{
          const state=installation(route);
          const done=route.steps.length-state.open.length;
          return <button key={route.id} className="station" data-tone={state.tone}
            aria-pressed={selected.id===route.id} onClick={()=>pick(route.id)}
            title={route.name+' / '+route.status}>
            <svg viewBox="0 0 360 140" preserveAspectRatio="none" aria-hidden>
              <path d="M360 70H258L218 110H104L64 70H0" />
              <path d="M360 70H298L242 14H128L104 38" />
            </svg>
            <span className="fort">
              <b>{done}</b><b>{state.open.length}</b><b>{state.stopped.length}</b>
            </span>
            <span className="station-label"><strong>{route.id}</strong>
              <small>{route.status}</small>
              <span>{route.steps.length ? 'LINE '+String(i+1).padStart(2,'0') : 'NO PLAN'}</span>
            </span>
          </button>;
        })}
      </div>
    </div>
    <div className="defense-readout" data-tone={tone}>
      <header>{selected.id} // {selected.status}</header>
      <MathText text={selected.name}/>
      <div className="barrier-totals">
        <span>VERIFIED <b>{selected.steps.length-open.length}</b></span>
        <span>OPEN <b>{open.length}</b></span>
        <span>OF WHICH BLOCKED / FAILING <b>{stopped.length}</b></span>
      </div>
      <strong className="obstacle-title">{tone==='clear'?'BARRIER CLEARED':'OBSTACLE REPORT'}</strong>
      {tone!=='clear' && <MathText text={selected.blocker || selected.main_obstacle || 'No obstacle recorded.'}/>}
      {open.length>0 && <div className="barrier-steps">{open.map(s=>
        <span key={s.id} data-state={s.status}>{s.id} / {s.status}</span>)}</div>}
    </div>
  </section>;
}
