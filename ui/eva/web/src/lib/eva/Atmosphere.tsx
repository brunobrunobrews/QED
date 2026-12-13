import { useEffect, useRef, useState, useSyncExternalStore } from 'react';
import { magiUnitByIndex } from '../magi';
import './atmosphere.css';

type Motion = 'on' | 'off';
const key = 'qed.eva.cinematic';
function subscribe(refresh: () => void) {
  window.addEventListener(key, refresh);
  window.addEventListener('storage', refresh);
  return () => {
    window.removeEventListener(key, refresh);
    window.removeEventListener('storage', refresh);
  };
}
function useCinema() {
  return useSyncExternalStore(subscribe, () => localStorage.getItem(key) === 'yes');
}

export function MotionPicker({motion, change}:{motion:Motion; change:(value:Motion)=>void}) {
  const cinema = useCinema();
  return <select className="motion-picker" aria-label="Motion preset"
    value={motion==='off' ? 'minimal' : cinema ? 'cinematic' : 'operational'}
    onChange={event=>{
      const preset = event.target.value;
      localStorage.setItem(key, preset==='cinematic' ? 'yes' : 'no');
      window.dispatchEvent(new Event(key));
      change(preset==='minimal' ? 'off' : 'on');
    }}>
    <option value="minimal">Minimal</option>
    <option value="operational">Operational</option>
    <option value="cinematic">Cinematic</option>
  </select>;
}

export function phaseFor(project:any) {
  const status = project?.meta?.status || '';
  if (/^(complete|proof verified|proved)$/i.test(status) || project?.stage_flow?.proved) return 'solved';
  if (/failed|blocked/i.test(status) || project?.controls?.crash) return 'blocked';
  if (!project?.meta?.running || project.telemetry?.quota?.waiting || project.controls?.gate || project.controls?.pause) return 'standby';
  const hb = project.activity?.heartbeat;
  const calls = hb?.state==='quiet' ? [] : (hb?.active || []).filter((c:any)=>!c.waiting_until);
  if (calls.some((c:any)=>/verif|check/i.test(c.call))) return 'verifying';
  return calls.length ? 'executing' : 'thinking';
}

type Scene = {title:string; units:string[]; kind:'startup'|'synthesis'|'solved'; projectId?:string};
export function Atmosphere({project, ready, motion, seal}:{project:any; ready:boolean; motion:Motion; seal:string}) {
  const cinema = useCinema();
  const [scene,setScene] = useState<Scene|null>(null);
  const booted = useRef(false);
  const id = project?.meta?.id;
  const solved = phaseFor(project)==='solved';
  const panel = project?.routes?.panel;
  const round = panel?.rounds?.at(-1);
  const synthesis = round?.ideas_rel || '';
  const previous = useRef({id,solved,synthesis});
  useEffect(()=>{
    const last = previous.current;
    previous.current = {id,solved,synthesis};
    if (!ready) return;
    const startup = !booted.current;
    booted.current = true;
    if (motion==='off' || window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
      setScene(null);
      return;
    }
    if (startup && cinema) {
      setScene({kind:'startup', title:'System initialization', units:['CALIBRATE','MAGI-01','READY']});
    } else if (id && last.id===id) {
      if (solved && !last.solved) {
        setScene({kind:'solved',projectId:id,title:'Quod erat demonstrandum',units:['PROOF VERIFIED']});
      } else if (synthesis && synthesis!==last.synthesis && !solved) {
        const units = (round.panelists || []).map((p:any)=>magiUnitByIndex(Number(p.index)).code);
        setScene({kind:'synthesis',projectId:id,title:round.consensus===true?'Consensus reached':'Synthesis ready',units});
      }
    }
  },[ready,motion,cinema,id,solved,synthesis,round]);
  useEffect(()=>{
    if (!scene) return;
    const timer = window.setTimeout(()=>setScene(null),cinema ? 2600 : 1800);
    return ()=>window.clearTimeout(timer);
  },[scene,cinema]);
  if (!scene || (scene.projectId && scene.projectId!==id)) return null;
  return <div key={scene.kind} role="status" className="eva-scene" data-kind={scene.kind} data-cinema={cinema}>
    {scene.kind!=='synthesis' && <img src={seal} alt="QED"/>}
    <div>{scene.units.map((label,i)=><span key={i} style={{animationDelay: i*175+'ms'}}>{label}</span>)}</div>
    <strong style={{animationDelay:scene.units.length*175+'ms'}}>{scene.title}</strong>
  </div>;
}

export function Gauge({percent,heartbeat,running}:{percent:number;heartbeat:any;running:boolean}) {
  const written = useRef(0);
  const [beat,setBeat] = useState(0);
  useEffect(()=>{
    if (!running || heartbeat?.age==null || heartbeat.state==='quiet') return;
    const stamp = Date.now()-heartbeat.age*1000;
    if (stamp>written.current+1500) {
      written.current=stamp;
      setBeat(b=>b+1);
    }
  },[running,heartbeat]);
  const value = Math.max(0,Math.min(100,Math.round(percent || 0)));
  return <svg className="ops-gauge" viewBox="0 0 70 54" role="img" aria-label={value+'% complete'}>
    <path d="M6 33A29 29 0 0 1 64 33" fill="none" stroke="currentColor" strokeWidth="5" strokeDasharray="2 3"/>
    <path d="M35 33H10" stroke="currentColor" strokeWidth="2" style={{transformOrigin:'35px 33px',transform:'rotate('+value*1.8+'deg)'}}/>
    <text key={value} x="35" y="49" textAnchor="middle" fill="currentColor">{value}%</text>
    {!!beat && running && <path key={'hb'+beat} className="ops-heart" pathLength="1" fill="none" stroke="#85e7bb" strokeWidth="2" d="M0 29H19L23 24L27 35L34 10L41 38L46 29H70"/>}
  </svg>;
}
