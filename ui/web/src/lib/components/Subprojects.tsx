import { useState } from 'react';
import { toast } from 'sonner';
import { api } from '../api';
import { useBoard } from '../../Workspace';
import { MathText } from './MathText';
import './subprojects.css';

interface Request {
  id: string;
  actor: string;
  branch: string;
  resume?: number;
  can_revisit?: boolean;
  strategy: string;
  step: string;
  attempt: number | null;
  revision: number | null;
  state: string;
  status?: string;
  child?: string;
  theorem: string;
  context: string;
  reason?: string;
  error?: string;
}

export function Subprojects({ project, open, refresh, board, showDrafts }: {
  project: any;
  open: (id: string) => void;
  refresh: () => void;
  board: () => void;
  showDrafts: boolean;
}) {
  const { draft, setDraft, setChannel, setTarget, setReplyTo } = useBoard();
  const [busy, setBusy] = useState(false);
  const data = project.controls.subprojects;
  if (!data) return null;
  const items: Request[] = data.items;
  const targets: string[] = showDrafts ? data.targets.filter((t: string) =>
    !items.some(r => (['pending', 'queued', 'launching', 'started'].includes(r.state)
      || r.can_revisit || (r.resume && ['returned', 'stopped'].includes(r.state)))
      && t === r.strategy + ' ' + r.step)) : [];
  if (!data.parent && !items.length && !targets.length) return null;
  const locked = busy || project.meta.inherited_stop || project.meta.stopping;
  const pending = items.filter(r => r.state === 'pending');

  function prepare(target: string) {
    if (draft.trim()) {
      toast('Send or clear the existing Board draft first.');
      board();
      return;
    }
    setChannel('strategist');
    setTarget('strategist');
    setReplyTo(null);
    setDraft('/subproject ' + target + '\nRevisit this blocked strategy. If ordinary proof attempts are exhausted, isolate the missing lemma in a tight-mode subproject. Include the definitions, attempted proofs, failed shortcuts and counterexamples. Preserve unrelated branches.');
    board();
    toast('Draft ready. Sending in Auto can start a separate run using model quota.');
  }

  async function decide(r: Request, action: 'approve' | 'decline' | 'reopen' | 'release') {
    setBusy(true);
    try {
      await api.subproject(project.meta.id, r.id, action);
      refresh();
      if (action === 'reopen') toast.success(r.strategy + ' prioritized for the next free assignment');
    } catch (e: any) {
      toast.error(e.message);
    } finally {
      setBusy(false);
    }
  }

  return <section className={'banner subprojects' + (pending.length ? ' warn' : '')}>
    {project.meta.inherited_stop && <p role="status">An ancestor is stopping this project tree. Wait for the stop to finish before continuing.</p>}
    <div className="subproject-bar">
      {data.parent && <button className="btn-pill" onClick={() => open(data.parent)}>Open parent project</button>}
      <strong>{items.length || targets.length ? 'Subprojects' : 'Delegated theorem'}{pending.length ? ' · ' + pending.length + ' awaiting approval' : ''}</strong>
      {targets.map(t => <button key={t} className="btn-pill" onClick={() => prepare(t)}
        title="Prepare a Board message to the Top Strategist without sending it">
        Draft {t} for Chair
      </button>)}
    </div>
    {items.map(r => <div className="subproject-item" key={r.id}>
      <div className="subproject-bar">
        <span><b>{r.strategy} {r.step}</b> @{r.actor} {r.attempt && ' · attempt ' + r.attempt}
          {' · '}{r.state === 'started' ? r.status || 'Child unavailable' : r.state}</span>
        {r.child && <button className="btn-pill" onClick={() => open(r.child!)}>Open child</button>}
        {['queued', 'pending', 'started', 'launching'].includes(r.state) &&
          <b>{r.resume ? r.branch + ' paused' : r.strategy + ' on hold'}</b>}
        {r.state === 'started' && <button className="btn-pill" disabled={locked}
          title="Release the strategy without importing a proof. The child remains independent."
          onClick={() => decide(r, 'release')}>Continue without result</button>}
        {['returned', 'stopped'].includes(r.state) && r.resume && <b>Ready for {r.branch} to resume</b>}
        {r.can_revisit && <button className="btn-pill" disabled={locked}
          onClick={() => decide(r, 'reopen')}>Revisit {r.strategy}</button>}
      </div>
      <details open={r.state === 'pending'}>
        <summary>Statement and handoff</summary>
        <MathText text={r.theorem} block />
        <MathText text={r.context} block />
      </details>
      {r.error && <p role="alert">{r.error}</p>}
      {r.state === 'pending' && <>
        <p>{r.reason} This starts a separate run using your model quota. Only the affected strategy waits.</p>
        <div className="subproject-bar">
          <button className="btn-pill primary" disabled={locked} onClick={() => decide(r, 'approve')}>Approve &amp; start</button>
          <button className="btn-pill" disabled={locked} onClick={() => decide(r, 'decline')}>Decline</button>
        </div>
      </>}
    </div>)}
  </section>;
}
