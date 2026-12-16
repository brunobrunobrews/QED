import { useEffect, useState } from 'react';
import { api } from '../api';
import { CopyPill } from './CopyPill';
import { MathText } from './MathText';
import './orchestratorActivity.css';

type Info = {
  status: string; version: string; id?: string; model: string; edits: boolean;
  automatic: boolean; busy: boolean; trigger?: string; started?: number;
};

export function MethodologistActivity({ projectId, info }: { projectId: string; info: Info }) {
  const [selected, select] = useState('');
  const [data, setData] = useState<Awaited<ReturnType<typeof api.methodology>>>();
  const [branch, setBranch] = useState<Awaited<ReturnType<typeof api.chairBranch>>>();
  const [error, setError] = useState('');
  const [gitError, setGitError] = useState('');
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

  useEffect(() => {
    let live = true;
    api.chairBranch(projectId).then(value => {
      if (live) { setBranch(value); setGitError(''); }
    }, e => { if (live) setGitError(e.message); });
    return () => { live = false; };
  }, [projectId, info.id, info.status, refresh]);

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
  const ready = !gitError && !!branch?.diff;
  const when = review?.started ? new Date(review.started * 1000).toLocaleString([], {
    month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }) : '';
  return <section className="card oa oa-rail" aria-label="Methodologist">
    <div className="oa-line">
      <strong>Methodologist</strong>
      <span className={'badge' + (running ? ' accent' : '')}>{running ? 'Reviewing · ' + info.trigger : info.status}</span>
      {ready && !full && <span className="badge accent">Harness changes ready</span>}
    </div>
    <span className="muted">{[info.model, review?.trigger ?? (info.automatic ? 'Automatic reviews' : 'Manual reviews'), when]
      .filter(Boolean).join(' · ')}</span>
    {error && <span role="alert">{error}</span>}
    {review?.error && <div role="alert">{review.error}</div>}
    {!full ? <>
      {report ? <p className="oj-clamp oj-clamp-4">{report.recommendation}</p> :
        <span className="muted">{data ? 'No review yet.' : 'Reading reviews…'}</span>}
    </> : <>
    <div className="muted">
      {info.busy && 'Available when the project family is idle. '}
      {info.edits ? 'Up to three model calls to review research and propose local changes.' :
        'One model call to review research. Architecture proposals are off.'}
    </div>
    {count > 0 && <details>
      <summary>{count} agent observation{count === 1 ? '' : 's'}</summary>
      <div className="oa-scroll">{data?.observations.slice().reverse().map(n =>
        <p key={n.id} className="selectable"><b>{n.author}</b> <span className="mono muted">{n.call}</span><br />{n.text}</p>)}</div>
    </details>}
    {!!data?.reports.length && <div className="oa-line">
      <select aria-label="Methodologist report" value={selected} onChange={e => select(e.target.value)}>
        <option value="">Latest review</option>
        {data.reports.map(r => <option key={r.id} value={r.id}>{new Date(r.started * 1000).toLocaleString()} · {r.trigger}</option>)}
      </select>
      <span className="muted">{review?.model} · {review?.trigger} · {review?.status}</span>
      {!!usage.length && <span className="mono muted">{usage.reduce((a, r) => a + r.input, 0).toLocaleString()} in · {usage.reduce((a, r) => a + r.output, 0).toLocaleString()} out</span>}
    </div>}
    {report && <div className="oa-body">
      <div className="sub-cap">Recommendation</div>
      <MathText block text={report.recommendation} />
      <details>
        <summary>Diagnosis and evidence</summary>
        <MathText block text={report.diagnosis} />
        {Object.entries(report.evidence).map(([key, value]) =>
          <div key={key}><strong className="mono">{key}</strong><pre className="oa-scroll selectable">{value}</pre></div>)}
      </details>
      <details>
        <summary>Trade-offs and tests</summary>
        <MathText block text={report.tradeoffs} />
        <MathText block text={report.validation} />
        {report.commit && <p>Source checks passed for {report.commit.slice(0, 10)}. Python files were syntax checked.
          Proposed code has not been run.</p>}
        {report.checks?.map((check, i) => <pre key={i} className="oa-scroll selectable">{check.path} · {check.kind} · {check.value}</pre>)}
      </details>
      {report.proposal_error && <p role="alert">Proposal skipped. {report.proposal_error}</p>}
    </div>}
    <div className="oa-code">
      <div className="oa-line">
        <strong>Harness changes</strong>
        {gitError ? <span role="alert">{gitError}</span> : !branch ?
          <span className="muted">Checking local branch…</span> : <>
            <span className="mono selectable">{branch.branch}</span>
            {branch.diff ? <span className="badge accent">Ready for review</span> :
              <span className="muted">{branch.commit ? 'No outstanding changes' : 'No proposals yet'}</span>}
          </>}
      </div>
      {!gitError && branch?.diff && <details key={branch.commit}>
        <summary>Review proposed changes</summary>
        {branch.proposals?.map(p => <p key={p} className="selectable">{p}</p>)}
        <pre className="oa-scroll selectable">{branch.diff}</pre>
        {branch.command && <CopyPill label="Optional merge command for the reviewed commit" value={branch.command} />}
      </details>}
    </div>
    </>}
    <div className="oa-line">
      {(report || full) && <button className="btn-pill" type="button" aria-expanded={full}
        onClick={() => setFull(!full)}>{full ? 'Show less' : 'Read review'}</button>}
      <button className="btn-pill primary" type="button" disabled={starting || running || info.busy}
        title={info.busy ? 'Available when the project family is idle' : undefined}
        onClick={() => void start()}>{starting ? 'Starting…' : 'Run review'}</button>
    </div>
  </section>;
}
