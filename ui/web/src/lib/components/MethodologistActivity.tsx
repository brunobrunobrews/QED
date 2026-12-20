import { useEffect, useState } from 'react';
import { api } from '../api';
import { MathText } from './MathText';
import './orchestratorActivity.css';

type Info = {
  status: string; version: string; id?: string; model: string;
  watch?: string; automatic: boolean; busy: boolean; trigger?: string; started?: number;
};

export function MethodologistActivity({ projectId, info, task, posts }: {
  projectId: string; info: Info; task?: string; posts: {id:number; text:string}[];
}) {
  const [selected, select] = useState('');
  const [data, setData] = useState<Awaited<ReturnType<typeof api.methodology>>>();
  const [error, setError] = useState('');
  const [refresh, reload] = useState(0);
  const [starting, setStarting] = useState(false);
  const [full, setFull] = useState(false);
  const running = info.status === 'running';

  useEffect(() => {
    let live = true;
    const load = () => api.methodology(projectId, selected).then(value => {
      if (live) { setData(value); setError(''); }
    }, e => { if (live) setError(e.message); });
    void load();
    const timer = running ? window.setInterval(load, 5000) : undefined;
    return () => { live = false; window.clearInterval(timer); };
  }, [projectId, info.status, info.id, info.version, selected, refresh, running]);

  async function start() {
    setStarting(true);
    setError('');
    try {
      await api.startMethodologist(projectId);
      select('');
      reload(n => n + 1);
    } catch (e: any) {
      setError(e.message);
    } finally { setStarting(false); }
  }

  const review = data?.review;
  const report = review?.report;
  const usage = review?.usage ?? [];
  const count = data?.observations.length ?? 0;
  const when = review?.started ? new Date(review.started * 1000).toLocaleString([], {
    month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }) : '';
  return <section className="card oa oa-rail" aria-label="Methodologist">
    <div className="oa-line">
      <strong>Methodologist</strong>
      <span className={'badge'+(task||running?' accent':'')}>{task?'Active':running?'Reviewing':'Idle'}</span>
    </div>
    <div className="sub-cap">Research efficiency</div>
    {info.watch && <span className="muted">Live reviews · {info.watch}</span>}
    <span>What work can we safely stop doing, and what would we risk losing?</span>
    <span className="muted">Live reviews respond to reported friction, repeated work, shared blockers or concentrated decisions. The team decides whether to act. Retrospectives are separate.</span>
    {task && <div><b>Now</b> · {task}</div>}
    {posts.length>0 && <details>
      <summary>Board contributions · {posts.length}</summary>
      <div className="oa-scroll">{posts.map(m=><div key={m.id}><strong>M{m.id}</strong><MathText block text={m.text} /></div>)}</div>
    </details>}
    {count>0 && <details>
      <summary>Agent observations · {count}</summary>
      <div className="oa-scroll">{data?.observations.slice().reverse().map(n =>
        <p key={n.id} className="selectable"><b>{n.author}</b> <span className="mono muted">{n.call}</span><br />{n.text}</p>)}</div>
    </details>}
    <div className="oa-code">
      <div className="oa-line"><strong>Retrospective</strong><span className="muted">{info.automatic?'Automatic':'Manual'} · {info.model}</span></div>
      {error && <span role="alert">{error}</span>}
      {review?.error && <div role="alert">{review.error}</div>}
      {!!data?.reports.length && <select aria-label="Methodologist report" value={selected} onChange={e=>{select(e.target.value);setFull(true);}}>
        <option value="">Latest review</option>
        {data.reports.map(r=><option key={r.id} value={r.id}>{new Date(r.started * 1000).toLocaleString()} · {r.trigger}</option>)}
      </select>}
      {review?.started && <span className="muted">{[when,review.trigger,review.status,review.model].filter(Boolean).join(' · ')}</span>}
      {report && !full && <p className="oj-clamp oj-clamp-4">{report.recommendation}</p>}
      {report && full && <div className="oa-body">
        <div className="sub-cap">Where effort went</div>
        <MathText block text={report.diagnosis} />
        <div className="sub-cap">What to simplify</div>
        <MathText block text={report.recommendation} />
        <div className="sub-cap">What we could lose</div>
        <MathText block text={report.tradeoffs} />
        <div className="sub-cap">How to check</div>
        <MathText block text={report.validation} />
        <details>
          <summary>Supporting records</summary>
          {Object.entries(report.evidence??{}).map(([key,value])=>
            <div key={key}><strong className="mono">{key}</strong><pre className="oa-scroll selectable">{value}</pre></div>)}
        </details>
        {!!usage.length && <span className="mono muted">{usage.reduce((a,r)=>a+r.input,0).toLocaleString()} in · {usage.reduce((a,r)=>a+r.output,0).toLocaleString()} out</span>}
      </div>}
      <div className="oa-line">
        {report && <button className="btn-pill" type="button" aria-expanded={full}
          onClick={()=>setFull(!full)}>{full?'Show less':'Read review'}</button>}
        {!info.busy && <button className="btn-pill" type="button" disabled={starting||running}
          onClick={()=>void start()}>{running?'Reviewing…':starting?'Starting…':'Review efficiency'}</button>}
      </div>
      <small className="muted">{info.busy?'Available when the project family is idle. ':''}Each retrospective uses one model call.</small>
    </div>
  </section>;
}
