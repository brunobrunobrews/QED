import { useState } from 'react';
import { toast } from 'sonner';
import { api } from '../api';
import { useBoard } from '../../Workspace';
import { MathText } from './MathText';
import './subprojects.css';
import { useConfirm } from './ConfirmDialog';

type Steering = {
  quota_only?: boolean;
  routes: { id: string; name: string; status: string; owner?: string }[];
  slots: { branch: string; attempt: number; strategy?: string; pending?: string; reserved: boolean;
    chair?: { id: string; pending: boolean; reason: string; action: string; previous?: string } }[];
};

function StrategyPicker({ project, data, child, refresh }: {
  project: any; data: Steering; child?: Request; refresh: () => void;
}) {
  const [branch, setBranch] = useState('');
  const [choice, setChoice] = useState('');
  const [extra, setExtra] = useState('3');
  const [busy, setBusy] = useState(false);
  const [ask, dialog] = useConfirm();
  const slot = data.slots.find(s => s.branch === branch) ?? data.slots[0];
  if (!slot) return null;
  const liveGrant = child?.status === 'Running';
  const routes = data.routes.filter(r => liveGrant ? r.id === slot.strategy :
    (r.status !== 'active' || (child && r.id === slot.strategy)) && (!r.owner || r.owner === slot.branch));
  const target = liveGrant && !slot.strategy ? { id: '', status: 'selecting' }
    : routes.find(r => r.id === choice) ?? (liveGrant ? routes[0] : undefined);
  const valid = !child || data.quota_only || (Number.isInteger(+extra) && +extra > 0 && +extra <= 50);
  const locked = busy || project.meta.stopping || project.meta.inherited_stop || project.controls.gate;
  const launch = project.meta.running;
  async function submit() {
    if (!target || !valid) return;
    const ok = await ask(child && data.quota_only
      ? { title: 'Retry ' + target.id + ' in ' + child.step + '?', confirm: 'Retry child',
          body: 'This reserves the parent slot and resumes research under Chair reviews and enabled quota brakes.' }
      : child
      ? { title: `Grant ${extra} more plans to ${child.step}?`, confirm: `Grant ${extra} plans`,
          body: `On ${target.id || 'the strategy map'}. ` + (liveGrant ? 'The child can spend additional model quota.' : launch
            ? 'The parent will wait for this child on its strategy slot.' : 'The child will wait for you to continue the parent.') }
      : { title: `Select ${target.id} for ${slot.branch}?`, confirm: `Select ${target.id}`,
          body: (launch ? 'The current stage will finish first. ' : 'The change will apply on Continue. ') +
            (target.status === 'paused' ? 'Its saved checkpoint resumes.' : 'This starts a fresh plan and keeps previous work.') });
    if (!ok) return;
    setBusy(true);
    try {
      await api.steer(project.meta.id, slot.branch, slot.attempt, target.id, child && !data.quota_only ? +extra : 0, child?.id);
      setChoice('');
      toast.success(child && data.quota_only ? 'Child retry requested' : child ? 'Additional plans authorized' : launch ? 'Switch queued for the next checkpoint' : 'Switch queued for Continue');
      refresh();
    } catch (e: any) { toast.error(e.message); }
    finally { setBusy(false); }
  }
  return <details className="strategy-picker">
    <summary>{child && data.quota_only ? 'Retry child strategy' : child ? 'Grant child more plans' : 'Steer strategy'} · {slot.branch} · {slot.strategy || (launch ? 'Selecting strategy' : 'Unassigned')}
      {slot.pending && ' → ' + slot.pending}</summary>
    {dialog}
    <div className="subproject-bar">
      {data.slots.length > 1 && <select aria-label="Strategy branch" value={slot.branch}
        onChange={e => { setBranch(e.currentTarget.value); setChoice(''); }}>
        {data.slots.map(s => <option key={s.branch} value={s.branch}>{s.branch} · {s.strategy || 'Unassigned'}</option>)}
      </select>}
      {slot.reserved ? <span>This slot is waiting for a child. Switch after its return or release.</span>
        : slot.pending ? <span>Switch to {slot.pending} queued</span>
        : <>
          {!liveGrant && <select aria-label="Target strategy" value={target?.id || ''} onChange={e => setChoice(e.currentTarget.value)}>
            <option value="">Choose strategy…</option>
            {routes.map(r => <option key={r.id} value={r.id}>{r.id} · {r.status} · {r.name}</option>)}
          </select>}
          {child && !data.quota_only && <label>Extra plans <input type="number" min={1} max={50} value={extra}
            onChange={e => setExtra(e.currentTarget.value)} /></label>}
          <button className="btn-pill primary" disabled={!!locked || !target || !valid} onClick={submit}>
            {child ? liveGrant ? 'Grant plans' : 'Retry child' : launch ? 'Switch at checkpoint' : 'Queue for Continue'}
          </button>
        </>}
    </div>
    {!child && launch && !project.meta.live_strategy_controls && <p>This older runner will save and reload once to apply the switch.</p>}
  </details>;
}

/** A running child drawn as the chain it belongs to: the waiting parent route,
 *  the delegated step and the child, with what each outcome does to the parent. */
function ChildLineage({ project, r, locked, open, release, prioritize, refresh }: {
  project: any; r: Request; locked: boolean; open: () => void; release: () => void; prioritize: () => void; refresh: () => void;
}) {
  const [show, setShow] = useState<'' | 'statement' | 'report'>('');
  const [granting, setGranting] = useState(false);
  const [extra, setExtra] = useState('3');
  const [busy, setBusy] = useState(false);
  const [ask, dialog] = useConfirm();
  const slot = r.retry?.slots[0];
  const routes = r.retry?.routes ?? [];
  const openRoutes = routes.filter(x => x.status === 'untried' || x.status === 'active').length;
  const parentState = project.meta.status === 'Waiting' ? 'waiting' : project.meta.running ? 'running' : 'stopped';
  const resume = r.priority_from ? ` attempt ${r.priority_from}` : '';
  const valid = Number.isInteger(+extra) && +extra > 0 && +extra <= 50;
  const toggle = (part: 'statement' | 'report') => setShow(s => (s === part ? '' : part));

  async function grant() {
    if (!slot || !valid) return;
    if (!(await ask({ title: `Grant ${extra} more plans to ${r.step}?`, confirm: `Grant ${extra} plans`,
      body: `The child is working on ${slot.strategy || 'its strategy map'}. More plans let it spend additional model quota.` }))) return;
    setBusy(true);
    try {
      await api.steer(project.meta.id, slot.branch, slot.attempt, slot.strategy || '', +extra, r.id);
      toast.success('Additional plans authorized');
      setGranting(false);
      refresh();
    } catch (e: any) { toast.error(e.message); }
    finally { setBusy(false); }
  }

  return <div className="lin">
    {dialog}
    <div className="lin-chain">
      <div className="lin-node">
        <span className="lin-kicker">Parent · {parentState}</span>
        <strong>{r.strategy} on {r.branch}</strong>
        <span className="lin-sub">{r.attempt ? `attempt ${r.attempt} · ` : ''}paused at {r.step}</span>
      </div>
      <div className="lin-wire" aria-hidden="true">
        <span className="lin-wire-label">slot {r.slot}</span>
        <span className="lin-pulse" />
      </div>
      <div className="lin-node lin-step">
        <span className="lin-kicker">Delegated step</span>
        <strong>{r.step}</strong>
        <span className="lin-sub">{[r.attempt && 'attempt ' + r.attempt, r.revision && 'revision ' + r.revision].filter(Boolean).join(' · ') || r.strategy}</span>
      </div>
      <div className="lin-wire" aria-hidden="true"><span className="lin-pulse late" /></div>
      <button className="lin-node lin-child" onClick={open} title="Open the child project">
        <span className="lin-kicker"><span className="lin-dot" /> Child · {(r.status || 'unavailable').toLowerCase()}</span>
        <strong>{slot?.strategy ? `${slot.strategy} · attempt ${slot.attempt}` : 'Choosing a route'}</strong>
        <span className="lin-sub">{routes.length ? `${openRoutes} of ${routes.length} routes open` : 'Mapping routes'}</span>
        <span className="lin-open">Open ↗</span>
      </button>
    </div>

    <ul className="lin-forks">
      <li><span className="lin-fork ok" />A verified proof returns: {r.branch} retries {r.strategy} with it first{resume ? `, ahead of${resume}` : ''}.</li>
      <li><span className="lin-fork" />The child runs out of routes: {r.branch} resumes{resume} with {r.step} unproved.</li>
      <li><span className="lin-fork warn" />Stopping just the child frees {r.slot}. Safe Stop the whole tree to resume together.</li>
    </ul>
    {parentState === 'stopped' && <p className="lin-note">Continue the parent first. This child can run only while its parent slot is reserved.</p>}
    {parentState === 'running' && <p className="lin-note">{r.slot} waits for {r.step}. Other available slots can continue.</p>}

    <div className="lin-actions">
      {slot && !r.retry?.quota_only && r.status === 'Running' && (granting
        ? <div className="lin-grant">
            <label>Extra plans <input type="number" min={1} max={50} value={extra} onChange={e => setExtra(e.currentTarget.value)} /></label>
            <button className="btn-pill primary" disabled={locked || busy || !valid} onClick={grant}>Grant {valid ? extra : ''}</button>
            <button className="btn-pill" onClick={() => setGranting(false)}>Cancel</button>
          </div>
        : <button className="btn-pill" onClick={() => setGranting(true)}>Grant more plans</button>)}
      {r.can_prioritize && !r.priority_from && <button className="btn-pill" disabled={locked}
        title="Start the parent and wait on this slot. A verified proof takes priority over the current checkpoint."
        onClick={prioritize}>Wait &amp; prioritize {r.strategy}</button>}
      <button className="btn-pill" aria-expanded={show === 'statement'} onClick={() => toggle('statement')}>Statement and handoff</button>
      {r.budget_evidence && <button className="btn-pill" aria-expanded={show === 'report'} onClick={() => toggle('report')}>Progress report</button>}
      {r.can_release && <button className="btn-pill lin-release" disabled={locked}
        title="Free the parent slot and archive this child without using its result."
        onClick={release}>Release child</button>}
    </div>
    {r.retry && r.status !== 'Running' && <StrategyPicker project={project} data={r.retry} child={r} refresh={refresh} />}
    <div className="lin-collapse" data-open={show === 'statement' || undefined}><div><Handoff r={r} /></div></div>
    <div className="lin-collapse" data-open={show === 'report' || undefined}><div>
      {r.budget_evidence && <MathText text={r.budget_evidence} block />}
    </div></div>
  </div>;
}

/** The same chain seen from the child: the parent is the node to open, and
 *  this project is the end that is running. */
function ParentLineage({ project, o, open }: { project: any; o: Origin; open: () => void }) {
  const slot = project.controls.steering?.slots?.[0];
  const routes = project.controls.steering?.routes;
  const resume = o.priority_from ? ` attempt ${o.priority_from}` : '';
  const state = project.meta.running ? 'running' : (project.meta.status || 'stopped').toLowerCase();
  return <div className="lin">
    <div className="lin-chain">
      <button className="lin-node" onClick={open} title={'Open the parent project: ' + o.parent_name}>
        <span className="lin-kicker">Parent · {o.parent_status.toLowerCase()}</span>
        <strong>{o.strategy} on {o.branch}</strong>
        <span className="lin-sub">{o.attempt ? `attempt ${o.attempt} · ` : ''}{o.state === 'started' ? 'waiting for' : o.state} {o.step}</span>
        <span className="lin-open">Open ↗</span>
      </button>
      <div className="lin-wire" aria-hidden="true">
        <span className="lin-wire-label">slot {o.slot}</span>
        {project.meta.running && <span className="lin-pulse" />}
      </div>
      <div className="lin-node lin-step">
        <span className="lin-kicker">Delegated step</span>
        <strong>{o.step}</strong>
        <span className="lin-sub">{[o.attempt && 'attempt ' + o.attempt, o.revision && 'revision ' + o.revision].filter(Boolean).join(' · ') || o.strategy}</span>
      </div>
      <div className="lin-wire" aria-hidden="true">{project.meta.running && <span className="lin-pulse late" />}</div>
      <div className="lin-node lin-child lin-here" data-idle={!project.meta.running || undefined}>
        <span className="lin-kicker"><span className="lin-dot" /> This project · {state}</span>
        <strong>{slot?.strategy ? `${slot.strategy} · attempt ${slot.attempt}` : 'Choosing a route'}</strong>
        <span className="lin-sub">{routes?.length ? `${routes.filter((x: any) => x.status === 'untried' || x.status === 'active').length} of ${routes.length} routes open` : `Proving ${o.step} for the parent`}</span>
      </div>
    </div>
    {o.state === 'started' && <ul className="lin-forks">
      <li><span className="lin-fork ok" />A verified proof here returns to the parent: {o.branch} retries {o.strategy} with it first{resume ? `, ahead of${resume}` : ''}.</li>
      <li><span className="lin-fork" />This project runs out of routes: {o.branch} resumes{resume} with {o.step} unproved.</li>
      <li><span className="lin-fork warn" />Stopping this child alone lets {o.slot} move on. This project needs a live parent slot to run.</li>
    </ul>}
  </div>;
}

interface Origin {
  id: string; state: string; strategy: string; branch: string; step: string; slot: string;
  attempt?: number; revision?: number; priority_from?: number; parent_status: string; parent_name: string;
}

function Handoff({ r }: { r: Request }) {
  return <div className="lin-handoff">
    {r.justification && <>
      <strong>Why this theorem matters</strong>
      <MathText text={r.justification.reduction} block />
      <strong>What would remain</strong>
      <MathText text={r.justification.remaining_work} block />
      <strong>Cheaper alternatives tried</strong>
      <MathText text={r.justification.alternatives} block />
    </>}
    <MathText text={r.theorem} block />
    <MathText text={r.context} block />
  </div>;
}

interface Request {
  retry?: Steering;
  id: string;
  actor: string;
  branch: string;
  slot: string;
  waiting_slot?: boolean;
  review_status?: string;
  budget_evidence?: string;
  refutation?: { reason: string };
  resume?: number;
  can_revisit?: boolean;
  can_restore?: boolean;
  can_release?: boolean;
  resume_child?: boolean;
  can_prioritize?: boolean;
  priority_from?: number;
  strategy: string;
  step: string;
  attempt: number | null;
  revision: number | null;
  state: string;
  status?: string;
  child?: string;
  theorem: string;
  context: string;
  justification?: { reduction: string; remaining_work: string; alternatives: string };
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
    !items.some(r => (['deferred', 'pending', 'queued', 'launching', 'started'].includes(r.state)
      || r.can_revisit || (r.resume && ['returned', 'stopped'].includes(r.state)))
      && t === r.strategy + ' ' + r.step)) : [];
  const steer: Steering | undefined = project.controls.steering;
  if (!data.parent && !items.length && !targets.length && !steer) return null;
  const locked = busy || project.meta.inherited_stop || project.meta.stopping;
  const pending = items.filter(r => r.state === 'pending');

  async function review(slot: Steering['slots'][number], approve: boolean) {
    if (!slot.chair) return;
    setBusy(true);
    try {
      await api.chairDecision(project.meta.id, slot.branch, slot.chair.id, approve);
      toast.success(approve ? 'Approved for the next checkpoint' : 'Strategy change declined');
      refresh();
    } catch (e: any) { toast.error(e.message); }
    finally { setBusy(false); }
  }

  function prepare(target: string) {
    if (draft.trim()) {
      toast('Send or clear the existing Board draft first.');
      board();
      return;
    }
    setChannel('strategist');
    setTarget('strategist');
    setReplyTo(null);
    setDraft('/subproject ' + target + '\nOnly delegate if this theorem would nearly finish the strategy and cheaper repairs are exhausted. Otherwise move on and record when to revisit it. Preserve unrelated branches.');
    board();
    toast(project.activity.can_ask_now ? 'Draft ready. Sending in Auto can start a separate run using model quota.'
      : 'Draft ready. Choose Ask on Continue to queue it for the Chair.');
  }

  async function decide(r: Request, action: 'approve' | 'decline' | 'reopen' | 'release' | 'restore' | 'prioritize') {
    setBusy(true);
    try {
      if (action === 'prioritize') await api.start(project.meta.id, r.id);
      else await api.subproject(project.meta.id, r.id, action);
      refresh();
      if (action === 'restore') toast.success(project.meta.running ? 'Child resume requested' : 'Child queued for parent Continue');
      if (action === 'reopen') toast.success(r.strategy + ' prioritized for the next free assignment');
    } catch (e: any) {
      toast.error(e.message);
    } finally {
      setBusy(false);
    }
  }

  return <section className={'banner subprojects' + (pending.length ? ' warn' : '')}>
    {steer?.slots.map(slot => slot.chair?.pending && <div className="chair-review" key={slot.chair.id}>
      <strong>Chair requests approval on {slot.branch}</strong>
      <p>{slot.chair.action === 'abandon' ? 'Abandon' : 'Pause'} {slot.chair.previous || 'normal selection'} and
        {slot.pending === 'normal selection' ? ' let the scheduler choose the next route.' : ' switch to ' + slot.pending + '.'}</p>
      <MathText text={slot.chair.reason} block />
      <div className="subproject-bar">
        <button className="btn-pill primary" disabled={locked} onClick={() => review(slot, true)}>
          {slot.chair.action === 'abandon' ? 'Approve abandonment' : 'Approve switch'}
        </button>
        <button className="btn-pill" disabled={locked} onClick={() => review(slot, false)}>Decline change</button>
      </div>
    </div>)}
    {!!project.meta.resume_children && <p role="status">Continue will also resume {project.meta.resume_children} attached
      {project.meta.resume_children === 1 ? ' subproject' : ' subprojects'} from the same Safe Stop.</p>}
    {project.meta.inherited_stop && <p role="status">An ancestor is stopping this project tree. Wait for the stop to finish before continuing.</p>}
    {project.meta.launch_blocked && <p role="status">{project.meta.launch_blocked}
      {data.parent && <> <button className="btn-pill" onClick={() => open(data.parent)}>Open parent</button></>}
    </p>}
    {data.origin && <div className="subproject-item"><ParentLineage project={project} o={data.origin} open={() => open(data.parent)} /></div>}
    <div className="subproject-bar">
      {data.parent && !data.origin && <button className="btn-pill" onClick={() => open(data.parent)}>Open parent project</button>}
      {steer && <StrategyPicker key={project.meta.id} project={project} data={steer} refresh={refresh} />}
      {!!(items.length || targets.length || (data.parent && !data.origin)) && <strong>{items.length || targets.length ? 'Subprojects' : 'Delegated theorem'}{pending.length ? ' · ' + pending.length + ' awaiting approval' : ''}</strong>}
      {targets.map(t => <button key={t} className="btn-pill" onClick={() => prepare(t)}
        title="Prepare a Board message to the Chair without sending it">
        Draft {t} for Chair
      </button>)}
    </div>
    {items.map(r => r.state === 'started' && r.child && !r.waiting_slot ? <div className="subproject-item" key={r.id}>
      <ChildLineage project={project} r={r} locked={!!locked} open={() => open(r.child!)}
        release={() => decide(r, 'release')} prioritize={() => decide(r, 'prioritize')} refresh={refresh} />
      {r.review_status && <p role="status">{r.review_status}</p>}
      {r.error && <p role="alert">{r.error}</p>}
    </div> : <div className="subproject-item" key={r.id}>
      <div className="subproject-bar">
        <span><b>{r.strategy} {r.step}</b> @{r.actor} {r.attempt && ' · attempt ' + r.attempt}
          {' · '}{r.state === 'started' ? r.status || 'Child unavailable' : r.state === 'deferred' ? 'Queued for Continue' : r.state}</span>
        {(r.state === 'deferred' || r.waiting_slot) && <button className="btn-pill" disabled={locked}
          onClick={() => decide(r, 'decline')}>Cancel queued request</button>}
        {r.child && <button className="btn-pill" onClick={() => open(r.child!)}>Open child</button>}
        {r.waiting_slot ? <b>Waiting for {r.slot} to finish its current work</b>
          : ['started', 'launching'].includes(r.state) ? <b>Using parent slot {r.slot}</b>
          : ['pending', 'queued'].includes(r.state) && <b>{r.resume ? r.branch + ' paused' : r.strategy + ' on hold'}</b>}
        {r.can_prioritize && !r.priority_from && <button className="btn-pill" disabled={locked}
          title="Start the parent and wait on this slot. A verified proof takes priority over the current checkpoint."
          onClick={() => decide(r, 'prioritize')}>Wait &amp; prioritize {r.strategy}</button>}
        {r.can_release && (r.state === 'started' || (r.state === 'unproved' && r.child)) && <button className="btn-pill" disabled={locked}
          title="Free the parent slot and archive this child without using its result."
          onClick={() => decide(r, 'release')}>Release child</button>}
        {['returned', 'stopped'].includes(r.state) && r.resume && <b>Ready for {r.branch} to resume</b>}
        {r.can_restore && <button className="btn-pill primary" disabled={locked}
          title={`Resume the saved child on ${r.slot}. The parent waits for its result. No other attempt is rewound.`}
          onClick={() => decide(r, 'restore')}>{project.meta.running ? 'Resume' : 'Queue'} {r.step} {project.meta.running ? 'on' : 'for Continue on'} {r.slot}</button>}
        {r.can_revisit && <button className="btn-pill" disabled={locked}
          onClick={() => decide(r, 'reopen')}>Revisit {r.strategy}</button>}
      </div>
      {r.retry && <StrategyPicker project={project} data={r.retry} child={r} refresh={refresh} />}
      <details open={r.state === 'pending'}>
        <summary>Statement and handoff</summary>
        <Handoff r={r} />
      </details>
      {r.resume_child && <p>Continue the parent to resume this saved child. Slot {r.slot} waits for its result.</p>}
      {r.state === 'deferred' && !r.resume_child && <p>When you continue this project, QED will recheck the handoff and current approval settings before starting a separate run.</p>}
      {r.state === 'started' && <p>
        {project.meta.status === 'Waiting'
          ? `Waiting for ${r.step}. The parent resumes automatically when the slot is released.`
          : project.meta.running
            ? `${r.slot} waits for ${r.step}. Other available slots can continue.`
            : 'Continue the parent first. This child can run only while its parent slot is reserved.'}
        {r.priority_from && ` A verified proof takes priority for ${r.strategy}. Otherwise the branch resumes attempt ${r.priority_from}.`}
      </p>}
      {r.review_status && <p role="status">{r.review_status}</p>}
      {r.budget_evidence && <details>
        <summary>{r.state === 'unproved' ? 'Child exhaustion report' : 'Child progress report'}</summary>
        <MathText text={r.budget_evidence} block />
      </details>}
      {r.state === 'refuted' && r.refutation && <details open>
        <summary>Child Chair refuted {r.strategy} at {r.step}</summary>
        <MathText text={r.refutation.reason} block />
      </details>}
      {r.error && <p role="alert">{r.error}</p>}
      {r.state === 'pending' && <>
        <p>{r.reason} The child uses your model quota and occupies parent slot {r.slot}.</p>
        <div className="subproject-bar">
          <button className="btn-pill primary" disabled={locked} onClick={() => decide(r, 'approve')}>
            {project.meta.running ? 'Approve & start' : 'Approve for Continue'}
          </button>
          <button className="btn-pill" disabled={locked} onClick={() => decide(r, 'decline')}>Decline</button>
        </div>
      </>}
    </div>)}
  </section>;
}
