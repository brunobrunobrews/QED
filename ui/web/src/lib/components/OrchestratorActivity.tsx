import { lead } from '../roles';
import { useEffect, useState } from 'react';
import { api, type DecisionGuidance } from '../api';
import { MathText } from './MathText';
import './orchestratorActivity.css';

type Journal = Awaited<ReturnType<typeof api.orchestrator>>;

function Requests({ data }: { data: DecisionGuidance }) {
  return <>
    {!!data.progress.length && <details><summary>Reported focus · {data.progress.length}</summary>
      {data.progress.map((p,i) => <p key={i}>{p.subject}</p>)}</details>}
    {Object.keys(data.tools).length > 0 && <small className="muted">Harness tools · {Object.entries(data.tools)
      .map(([kind, count]) => kind + ' × ' + count).join(' · ')}</small>}
    {data.messages.map(m => <details key={m.id}>
      <summary>#{m.id} {m.kind === 'decision' ? 'Decision request' : m.kind === 'delegate' ? 'Handoff request' : 'Message'}
        {' · '}{m.acknowledged ? 'Acknowledged' : data.open ? 'Posted' : 'Read unconfirmed'}</summary>
      <div className="oa-scroll">{m.text}</div></details>)}
  </>;
}

function Steering({ projectId, data, refresh }: { projectId: string; data: DecisionGuidance; refresh: () => void }) {
  const [kind, setKind] = useState('');
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const actions = [['message', 'Message'], ['decision', 'Request decision'], ['delegate', 'Delegate current work']];
  async function send() {
    if (busy || !data.run) return;
    setBusy(true); setError('');
    try {
      await api.steerDecision(projectId, data.number, data.run, kind, text.trim());
      setKind(''); setText(''); refresh();
    } catch (e) { setError(e instanceof Error ? e.message : 'Could not post request.'); }
    finally { setBusy(false); }
  }
  return <div className="oj-guidance">
    <Requests data={data} />
    <div className="oj-actions">{actions.map(([value,label]) => <button type="button" className="btn-pill"
      aria-pressed={kind === value} key={value} disabled={busy}
      onClick={() => { setKind(kind === value ? '' : value); setError(''); }}>{label}</button>)}</div>
    {kind && <>
      <span>{kind === 'decision' ? 'Ask for a decision and a memo about open questions.' :
        kind === 'delegate' ? 'Ask for a handoff to a specialist or Tight.' : 'Guide this decision.'}</span>
      <textarea aria-label="Guidance for this decision" value={text} rows={3} onChange={e => setText(e.target.value)}
        placeholder={kind === 'message' ? `What should the ${lead()} consider?` : 'Optional context'} />
      <small className="muted">Only for decision #{data.number}. The agent may finish before reading it.</small>
      <button type="button" className="btn-pill primary" disabled={busy || (kind === 'message' && !text.trim())}
        onClick={() => void send()}>{busy ? 'Posting…' : 'Send request'}</button>
    </>}
    {error && <span role="alert">{error}</span>}
  </div>;
}

function ResearchNote({ projectId, path }: { projectId: string; path: string }) {
  const [open, setOpen] = useState(false);
  const [content, setContent] = useState<string>();
  useEffect(() => {
    if (!open) return;
    let live = true;
    api.getFile(projectId, path).then(r => live && setContent(r.content),
      err => live && setContent('Could not read this note. ' + err.message));
    return () => { live = false; };
  }, [projectId, path, open]);
  return <details onToggle={e => setOpen(e.currentTarget.open)}>
    <summary className="mono">{path}</summary>
    {open && <div className="oa-scroll"><MathText block text={content ?? 'Reading note…'} /></div>}
  </details>;
}

function PromoteAssignment({projectId, number, address, question}: {
  projectId: string; number: number; address: string; question: string;
}) {
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  return <details className="fam-portfolio">
    <summary>Promote @{address} to subproject</summary>
    <form onSubmit={async event => {
      event.preventDefault();
      const data = new FormData(event.currentTarget);
      setBusy(true);
      try {
        await api.promoteAssignment(projectId, number, address, String(data.get('question')), String(data.get('mode')));
        setMessage(`Saved in Projects. The ${lead()} can activate it at a checkpoint.`);
      } catch (err: any) { setMessage(err.message); } finally { setBusy(false); }
    }}>
      <label>Independent objective with hypotheses<textarea required name="question" defaultValue={question} /></label>
      <label>Mode<select name="mode"><option value="loose">Loose</option><option value="tight">Tight</option><option value="hybrid">Hybrid</option></select></label>
      <button type="submit" disabled={busy} className="btn-pill">Create parked subproject</button>
      <small>Includes reports through this action and available assignment files. No model call or change to active work.</small>
      <span role="status">{message}</span>
    </form>
  </details>;
}

type Step = NonNullable<Journal['steps']>[number];
type Call = { call: string; seconds: number; ts: string };

/** One saved decision: the reason in brief, the full record when opened. */
function Decision({ projectId, version, step, call, running, open, toggle, formatDuration }: {
  projectId: string; version: string; step: Step; call?: Call; running: boolean; open: boolean; toggle: () => void;
  formatDuration: (seconds: number) => string;
}) {
  const [detail, setDetail] = useState<Journal>();
  const [error, setError] = useState('');
  useEffect(() => {
    if (!open) return;
    let live = true;
    api.orchestrator(projectId, step.number).then(data => { if (live) { setDetail(data); setError(''); } },
      err => { if (live) setError(err.message); });
    return () => { live = false; };
  }, [projectId, step.number, version, open]);
  const row = detail?.action;
  return <li className="oj-step">
    <button type="button" className="oj-head" aria-expanded={open} onClick={toggle}>
      <span className="oa-line">
        <span className="badge accent">#{step.number} · {step.agent || step.action}</span>
        {step.sitting && <span className="muted">Sitting {step.sitting}</span>}
        <span className="muted">{step.state && step.state !== 'done' ? (step.state === 'running' ? running ? 'In progress' : 'Interrupted' : step.state === 'ready' ? 'Queued' : step.state) : step.done ? 'Completed' : running ? 'In progress' : 'Pending'}
          {step.expected != null && ` · ${step.received}/${step.expected} branch reports`}</span>
        {call && <span className="muted mono" title="Decision call duration and finish time">{formatDuration(call.seconds)} · {call.ts}</span>}
      </span>
      {step.caption && <strong className="oj-title">{step.caption}</strong>}
      {!open && step.reason && <span className="oj-clamp">{step.reason.replace(/\*\*/g,'')}</span>}
    </button>
    <div className="oj-reveal" data-open={open || undefined}>
      <div>{open && <div className="oa-body oj-body">
        {error ? <div role="alert">{error}</div> : !row ? <span className="muted">Reading decision…</span> : <>
          {detail?.guidance?.number && <Requests data={detail.guidance} />}
          {typeof row.assignment === 'object' && <details><summary>Assignments and reports</summary>
            <pre className="oa-scroll">{JSON.stringify({ assignments: row.assignment, reports: row.reports }, null, 2)}</pre></details>}
          {row.assignments?.map(a => <PromoteAssignment key={a.address} projectId={projectId} number={row.number} {...a} />)}
          {row.choices?.map((choice,i)=><div className="oj-choice" key={i}>
            <strong>{choice.label}</strong>{choice.target && <span> · @{choice.target}</span>}
            {choice.state && <span className="muted"> · {choice.state}</span>}
            {choice.question && <MathText block text={choice.question} />}
          </div>)}
          {row.reason && <MathText block text={row.reason} />}
          {row.memo && <><div className="sub-cap">Research handoff</div><MathText block text={row.memo} /></>}
          {detail?.files?.map(path => <ResearchNote key={path} path={path} projectId={projectId} />)}
          {(row.question || row.result) && <details>
            <summary>{row.result ? row.question ? 'Question and result' : 'Result' : 'Question'}</summary>
            <div className="oa-scroll"><MathText block text={[row.question, row.result].filter(Boolean).join('\n\n')} /></div>
          </details>}
        </>}
      </div>}</div>
    </div>
  </li>;
}

/** The Orchestrator's decisions as a journal, newest first, with the call in progress on top. */
export function OrchestratorActivity({ projectId, version, calls, now, running, formatDuration }: {
  projectId: string; version: string; calls: Call[];
  running: boolean;
  now?: { task: string; elapsed: string; waiting?: boolean } | null;
  formatDuration: (seconds: number) => string;
}) {
  const [journal, setJournal] = useState<Journal>();
  const [current, setCurrent] = useState<DecisionGuidance>();
  const [reload, setReload] = useState(0);
  const [journalError, setJournalError] = useState('');
  const [open, setOpen] = useState<number | null>(null);

  useEffect(() => {
    let live = true;
    api.orchestrator(projectId, 0).then(data => {
      if (live) { setJournal(data); setJournalError(''); }
    }, err => { if (live) setJournalError(err.message); });
    return () => { live = false; };
  }, [projectId, version, running, now?.task]);

  useEffect(() => {
    if (!now) { setCurrent(undefined); return; }
    let live = true;
    let timer: ReturnType<typeof setTimeout>;
    async function update() {
      try {
        const data = await api.orchestrator(projectId, -1);
        if (live) setCurrent(data.current);
      } catch { if (live) setCurrent(undefined); }
      finally { if (live) timer = setTimeout(update, 4000); }
    }
    void update();
    return () => { live = false; clearTimeout(timer); };
  }, [projectId, now?.task, reload]);
  const steps = journal?.steps ?? [];
  return <section className="card oa oa-rail" aria-label={lead() + " activity"}>
    <div className="oa-line">
      <strong>Research journal</strong>
      {steps.length > 0 && <span className="muted">{steps.length} {steps.length === 1 ? 'action' : 'actions'}</span>}
    </div>
    {journalError ? <div role="alert">{journalError}</div> : !journal ?
      <span className="muted">Reading decisions…</span> :
      <ol className="oj-steps">
        {now && <li className="oj-step live">
          <div className="oj-head">
            <span className="oa-line">
              <span className={'badge' + (now.waiting ? '' : ' ok')}>{now.waiting ? 'Waiting for quota' : lead() + ' deciding'}</span>
              <span className="muted mono">{now.elapsed}</span>
            </span>
            <span>{current?.progress.at(-1)?.subject || now.task}</span>
            {current && <Steering key={current.run + '/' + current.number} projectId={projectId} data={current}
              refresh={() => setReload(n => n + 1)} />}
          </div>
        </li>}
        {steps.map(step => <Decision key={step.number} projectId={projectId} version={version} step={step} running={running}
          call={calls.find(c => c.call === 'turn_strategist_' + step.number || c.call === 'hybrid_strategist_' + step.number)} formatDuration={formatDuration}
          open={open === step.number} toggle={() => setOpen(open === step.number ? null : step.number)} />)}
        {!now && !steps.length && <li className="muted">No saved decisions yet.</li>}
      </ol>}
  </section>;
}
