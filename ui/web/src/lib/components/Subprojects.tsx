import { useEffect, useState, type ReactNode } from 'react';
import { createPortal } from 'react-dom';
import { toast } from 'sonner';
import { api } from '../api';
import { MathText } from './MathText';
import './subprojects.css';
import { useConfirm } from './ConfirmDialog';

/* A project's family: the parent that delegated to it and the children it
 * delegated. Live delegations show as one row above every view; a closed
 * child is a record on its route in Routes. Each row opens a side sheet with
 * the chain, the reasoning, the reports and the few actions left to you. The
 * Orchestrator and the Family Orchestrator handle budgets and retries. */

type Steering = {
  routes: { id: string; name: string; status: string; owner?: string }[];
  slots: { branch: string; attempt: number; strategy?: string; pending?: string; reserved: boolean;
    chair?: { id: string; pending: boolean; reason: string; action: string; previous?: string } }[];
};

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
  funding_ended?: boolean;
  can_revisit?: boolean;
  can_restore?: boolean;
  can_release?: boolean;
  resume_child?: boolean;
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

interface Origin {
  id: string; state: string; strategy: string; branch: string; step: string; slot: string;
  attempt?: number; revision?: number; priority_from?: number; parent_status: string; parent_name: string;
}

const LIVE = ['pending', 'deferred', 'queued', 'launching', 'started'];
/** A delegation still holding (or about to hold) a parent slot. Anything else is closed. */
export const isLive = (r: { state: string }) => LIVE.includes(r.state);

function openRoutes(r: Request) {
  const routes = r.retry?.routes ?? [];
  return routes.length ? `${routes.filter(x => x.status === 'untried' || x.status === 'active').length} of ${routes.length} routes open` : '';
}

function childLine(r: Request) {
  const slot = r.retry?.slots[0];
  switch (r.state) {
    case 'pending': return 'Waiting for your approval';
    case 'deferred': return 'Queued for Continue';
    case 'queued': return r.waiting_slot ? `Waiting for ${r.slot} to finish its current work` : 'Queued';
    case 'launching': return 'Starting the child';
    case 'started':
      if (r.status !== 'Running') return `Child ${(r.status || 'unavailable').toLowerCase()}`;
      return slot?.strategy ? `Child on ${slot.strategy}, attempt ${slot.attempt}` : 'Child choosing a route';
    case 'unproved': return r.funding_ended ? 'Family Orchestrator ended the child without a proof' : 'Child ran out of routes without a proof';
    case 'refuted': return `Child Orchestrator refuted ${r.strategy} at ${r.step}`;
    case 'returned': return 'Child returned a verified proof';
    case 'stopped': return 'Child stopped';
    case 'released': return 'Released without using the theorem';
    case 'reopened': return `${r.strategy} reopened for the next free assignment`;
    case 'declined': return 'Declined';
    default: return `Child ${r.state}`;
  }
}

function ringOf(r: Request): 'live' | 'warn' | 'end' | 'ok' | undefined {
  if (r.state === 'pending') return 'warn';
  if (r.state === 'started' && r.status === 'Running') return 'live';
  if (r.state === 'returned') return 'ok';
  if (['unproved', 'refuted', 'stopped'].includes(r.state)) return 'end';
  return undefined;
}

function Handoff({ r }: { r: Request }) {
  return <div className="fam-handoff">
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

/** The side sheet. Rendered into <body> so it sits above the workspace. */
function Sheet({ open, close, label, kicker, title, children, foot }: {
  open: boolean; close: () => void; label: string; kicker: string; title: string; children: ReactNode; foot: ReactNode;
}) {
  useEffect(() => {
    if (!open) return;
    const key = (e: KeyboardEvent) => { if (e.key === 'Escape' && !document.querySelector('dialog[open]')) close(); };
    document.addEventListener('keydown', key);
    return () => document.removeEventListener('keydown', key);
  }, [open, close]);
  return createPortal(<div className="fam-layer" data-open={open || undefined}>
    <div className="fam-scrim" onClick={close} />
    <aside className="fam-sheet" role="dialog" aria-modal="true" aria-label={label} inert={!open || undefined}>
      <header className="fam-top">
        <div>
          <div className="fam-k">{kicker}</div>
          <h3>{title}</h3>
        </div>
        <button className="fam-x" aria-label="Close" onClick={close}>✕</button>
      </header>
      {children}
      <footer className="fam-foot">{foot}</footer>
    </aside>
  </div>, document.body);
}

function Row({ ring, children, sheet }: { ring?: string; children: ReactNode; sheet: (close: () => void, open: boolean) => ReactNode }) {
  const [open, setOpen] = useState(false);
  return <>
    <button className="fam-row" onClick={() => setOpen(true)} aria-haspopup="dialog">
      <span className="fam-ring" data-ring={ring} />
      {children}
      <span className="fam-go">Details →</span>
    </button>
    {sheet(() => setOpen(false), open)}
  </>;
}

type Act = 'approve' | 'decline' | 'release' | 'restore' | 'reopen';

/** One delegation, as a row that opens its sheet. */
function Delegation({ project, r, locked, open, decide }: {
  project: any; r: Request; locked: boolean; open: (id: string) => void; decide: (r: Request, a: Act) => void;
}) {
  const [ask, dialog] = useConfirm();
  const running = !!project.meta.running;
  const live = isLive(r);
  const resume = r.resume ?? r.priority_from;
  async function release() {
    if (await ask({ title: `Release ${r.slot} from ${r.step}?`, confirm: 'Release child', danger: true,
      body: `The child is archived without its result and ${r.branch} goes on with ${r.step} unproved.` })) decide(r, 'release');
  }
  const meta = live && r.state === 'started' ? openRoutes(r) : '';
  return <>
    {dialog}
    <Row ring={ringOf(r)} sheet={(close, isOpen) => <Sheet open={isOpen} close={close}
      label={`Subproject ${r.strategy} ${r.step}`} kicker={`${r.strategy} · ${r.branch} · subproject`} title={r.step}
      foot={<>
        {r.child && <button className="btn-pill" onClick={() => { close(); open(r.child!); }}>Open child ↗</button>}
        <span className="fam-grow" />
        {(r.state === 'deferred' || r.waiting_slot) && <button className="btn-pill" disabled={locked}
          onClick={() => decide(r, 'decline')}>Cancel request</button>}
        {r.can_revisit && <button className="btn-pill" disabled={locked}
          onClick={() => decide(r, 'reopen')}>Revisit {r.strategy}</button>}
        {r.can_restore && <button className="btn-pill primary" disabled={locked}
          title={`Resume the saved child on ${r.slot}. The parent waits for its result.`}
          onClick={() => decide(r, 'restore')}>{running ? 'Resume' : 'Queue'} {r.step} {running ? 'on' : 'for Continue on'} {r.slot}</button>}
        {r.can_release && r.state === 'started' && <button className="btn-pill danger" disabled={locked} onClick={release}>Release child</button>}
        {r.state === 'pending' && <>
          <button className="btn-pill" disabled={locked} onClick={() => decide(r, 'decline')}>Decline</button>
          <button className="btn-pill primary" disabled={locked} onClick={() => decide(r, 'approve')}>
            {running ? 'Approve & start' : 'Approve for Continue'}</button>
        </>}
      </>}>
      <ol className="fam-track">
        <li data-done><b>Parent {r.strategy}</b><span>{[r.attempt && 'attempt ' + r.attempt, r.revision && 'revision ' + r.revision, r.branch].filter(Boolean).join(', ')}</span></li>
        <li data-done={r.state !== 'pending' || undefined}><b>Delegated {r.step}</b>
          <span>{r.state === 'pending' ? `would use ${r.slot}` : live ? `${r.slot} is lent to the child` : `requested by @${r.actor === 'strategist' ? 'orchestrator' : r.actor}`}</span></li>
        <li data-ring={ringOf(r)}><b>{childLine(r)}</b>{meta && <span>{meta}</span>}</li>
        {live
          ? <li><b>If a proof returns</b><span>{r.branch} retries {r.strategy} with it first{r.priority_from ? `, ahead of attempt ${r.priority_from}` : ''}</span></li>
          : resume ? <li><b>{r.branch} resumed attempt {resume}</b><span>{r.state === 'returned' ? `with ${r.step} proved` : `${r.step} stays open`}</span></li> : null}
      </ol>
      {r.state === 'pending' && <section className="fam-sec">
        <div className="sub-cap">The request</div>
        <p className="fam-text">{r.reason} The child uses your model quota and occupies parent slot {r.slot}.</p>
      </section>}
      {r.state === 'deferred' && !r.resume_child && <p className="fam-text">When you continue this project, QED rechecks the handoff and approval settings before starting a separate run.</p>}
      {r.resume_child && <p className="fam-text">Continue the parent to resume this saved child. Slot {r.slot} waits for its result.</p>}
      {r.state === 'started' && !running && <p className="fam-text">Continue the parent first. This child runs only while its parent slot is reserved.</p>}
      {r.state === 'started' && <p className="fam-text">Stopping only the child frees {r.slot}. Safe Stop the whole tree to resume together.</p>}
      {r.review_status && <p className="fam-text" role="status">{r.review_status}</p>}
      {r.error && <section className="fam-sec">
        <div className="sub-cap">{r.funding_ended ? "The Family Orchestrator's call" : 'What happened'}</div>
        <p className="fam-text">{r.error}</p>
      </section>}
      {r.state === 'refuted' && r.refutation && <section className="fam-sec">
        <div className="sub-cap">The refutation</div>
        <MathText text={r.refutation.reason} block />
      </section>}
      {r.budget_evidence && <details className="fam-more"><summary>{r.state === 'unproved' ? 'Child exhaustion report' : 'Child progress report'}</summary>
        <MathText text={r.budget_evidence} block /></details>}
      <details className="fam-more" open={r.state === 'pending'}><summary>Statement and handoff</summary><Handoff r={r} /></details>
    </Sheet>}>
      <span className="fam-label">Subproject</span>
      <span className="fam-main"><b>{r.step}</b> for {r.strategy} · {childLine(r)}</span>
      {meta && <span className="fam-meta">{meta}</span>}
    </Row>
  </>;
}

/** This project seen from its parent's side. */
function ParentRow({ project, o, open }: { project: any; o: Origin; open: () => void }) {
  const slot = project.controls.steering?.slots?.[0];
  const routes = project.controls.steering?.routes;
  const resume = o.priority_from ? ` attempt ${o.priority_from}` : '';
  const here = project.meta.running ? 'running' : (project.meta.status || 'stopped').toLowerCase();
  return <Row ring={project.meta.running ? 'live' : undefined} sheet={(close, isOpen) => <Sheet open={isOpen} close={close}
    label={`Parent of this project`} kicker={`${o.parent_name}`} title={`${o.step} for ${o.strategy}`}
    foot={<><span className="fam-grow" /><button className="btn-pill" onClick={() => { close(); open(); }}>Open parent ↗</button></>}>
    <ol className="fam-track">
      <li data-done><b>Parent {o.strategy}</b><span>{[o.attempt && 'attempt ' + o.attempt, o.branch, o.parent_status.toLowerCase()].filter(Boolean).join(', ')}</span></li>
      <li data-done><b>Delegated {o.step}</b><span>{o.state === 'started' ? `${o.slot} is lent to this project` : o.state}</span></li>
      <li data-ring={project.meta.running ? 'live' : undefined}><b>This project · {here}</b>
        <span>{slot?.strategy ? `${slot.strategy}, attempt ${slot.attempt}` : 'choosing a route'}{routes?.length ? ` · ${routes.filter((x: any) => x.status === 'untried' || x.status === 'active').length} of ${routes.length} routes open` : ''}</span></li>
      {o.state === 'started' && <li><b>If a proof is found here</b><span>{o.branch} retries {o.strategy} with it first{resume ? `, ahead of${resume}` : ''}</span></li>}
    </ol>
    {o.state === 'started' && <p className="fam-text">If this project runs out of routes, {o.branch} resumes{resume} with {o.step} unproved. Stopping this project alone lets {o.slot} move on.</p>}
  </Sheet>}>
    <span className="fam-label">Parent</span>
    <span className="fam-main">{o.state === 'started' ? 'Proving' : 'Delegated'} <b>{o.step}</b> for {o.strategy} on {o.branch}
      {' · '}{o.state === 'started' ? 'parent ' + o.parent_status.toLowerCase() : o.state}</span>
  </Row>;
}

function useDecide(project: any, refresh: () => void) {
  const [busy, setBusy] = useState(false);
  async function decide(r: Request, action: Act) {
    setBusy(true);
    try {
      await api.subproject(project.meta.id, r.id, action);
      refresh();
      if (action === 'restore') toast.success(project.meta.running ? 'Child resume requested' : 'Child queued for parent Continue');
      if (action === 'reopen') toast.success(r.strategy + ' prioritized for the next free assignment');
      if (action === 'release') toast.success(`${r.slot} released`);
    } catch (e: any) {
      toast.error(e.message);
    } finally {
      setBusy(false);
    }
  }
  return { busy, decide };
}

/** Live family business, shown above every view. */
export function Subprojects({ project, open, refresh }: {
  project: any;
  open: (id: string) => void;
  refresh: () => void;
}) {
  const { busy, decide } = useDecide(project, refresh);
  const [reviewing, setReviewing] = useState(false);
  const data = project.controls.subprojects;
  const steer: Steering | undefined = project.controls.steering;
  const chair = steer?.slots.filter(s => s.chair?.pending) ?? [];
  const items: Request[] = (data?.items ?? []).filter(isLive);
  const notes = !!project.meta.resume_children || project.meta.inherited_stop || project.meta.launch_blocked;
  if (!data?.origin && !items.length && !chair.length && !notes) return null;
  const locked = busy || reviewing || project.meta.inherited_stop || project.meta.stopping;

  async function review(slot: Steering['slots'][number], approve: boolean) {
    if (!slot.chair) return;
    setReviewing(true);
    try {
      await api.chairDecision(project.meta.id, slot.branch, slot.chair.id, approve);
      toast.success(approve ? 'Approved for the next checkpoint' : 'Strategy change declined');
      refresh();
    } catch (e: any) { toast.error(e.message); }
    finally { setReviewing(false); }
  }

  return <section className="fam" aria-label="Project family">
    {chair.map(slot => <div className="banner accent fam-chair" key={slot.chair!.id}>
      <strong>Orchestrator requests approval on {slot.branch}</strong>
      <p>{slot.chair!.action === 'abandon' ? 'Abandon' : 'Pause'} {slot.chair!.previous || 'normal selection'} and
        {slot.pending === 'normal selection' ? ' let the scheduler choose the next route.' : ' switch to ' + slot.pending + '.'}</p>
      <MathText text={slot.chair!.reason} block />
      <div className="fam-actions">
        <button className="btn-pill primary" disabled={locked} onClick={() => review(slot, true)}>
          {slot.chair!.action === 'abandon' ? 'Approve abandonment' : 'Approve switch'}
        </button>
        <button className="btn-pill" disabled={locked} onClick={() => review(slot, false)}>Decline change</button>
      </div>
    </div>)}
    {!!project.meta.resume_children && <p className="fam-note" role="status">Continue will also resume {project.meta.resume_children} attached
      {project.meta.resume_children === 1 ? ' subproject' : ' subprojects'} from the same Safe Stop.</p>}
    {project.meta.inherited_stop && <p className="fam-note" role="status">An ancestor is stopping this project tree. Wait for the stop to finish before continuing.</p>}
    {project.meta.launch_blocked && <p className="fam-note" role="status">{project.meta.launch_blocked}
      {data?.parent && <> <button className="btn-pill" onClick={() => open(data.parent)}>Open parent</button></>}
    </p>}
    {data?.origin && <ParentRow project={project} o={data.origin} open={() => open(data.parent)} />}
    {items.map(r => <Delegation key={r.id} project={project} r={r} locked={!!locked} open={open} decide={decide} />)}
  </section>;
}

/** The strategies with a delegation, for the route cards: 'live' while it holds a slot. */
export function routeChildren(project: any): Record<string, 'live' | 'closed'> {
  const out: Record<string, 'live' | 'closed'> = {};
  for (const r of project?.controls?.subprojects?.items ?? []) {
    if (!r.strategy || r.state === 'declined') continue;
    out[r.strategy] = isLive(r) || out[r.strategy] === 'live' ? 'live' : 'closed';
  }
  return out;
}

/** A route's family in Routes: its closed children, and a blocked step the Orchestrator could delegate. */
export function RouteFamily({ project, routeId, open, refresh }: {
  project: any; routeId: string; open: (id: string) => void; refresh: () => void;
}) {
  const { busy, decide } = useDecide(project, refresh);
  const [ask, dialog] = useConfirm();
  const [asking, setAsking] = useState(false);
  const data = project?.controls?.subprojects;
  if (!data) return null;
  const all: Request[] = data.items.filter((r: Request) => r.strategy === routeId);
  const closed = all.filter(r => !isLive(r) && r.state !== 'declined');
  const target: string | undefined = (data.targets as string[]).find(t => t.startsWith(routeId + ' ')
    && !all.some(r => (isLive(r) || r.can_revisit || (r.resume && ['returned', 'stopped'].includes(r.state)))
      && t === r.strategy + ' ' + r.step));
  if (!closed.length && !target) return null;
  const locked = busy || asking || project.meta.inherited_stop || project.meta.stopping;

  async function delegate(t: string) {
    const ok = await ask({ title: `Ask the Orchestrator about delegating ${t}?`, confirm: 'Ask the Orchestrator',
      body: 'The Orchestrator delegates only if this step would nearly finish the route and cheaper repairs are exhausted. '
        + 'If it agrees, a child project starts and uses model quota.' });
    if (!ok) return;
    setAsking(true);
    try {
      const res = await api.postBoard(project.meta.id, '/subproject ' + t + '\nOnly delegate if this theorem would nearly finish '
        + 'the strategy and cheaper repairs are exhausted. Otherwise move on and record when to revisit it. Preserve unrelated branches.',
        { to: ['strategist'] });
      toast.success(res.mode === 'queued' ? 'Queued for the Orchestrator on Continue' : 'Sent to the Orchestrator');
      refresh();
    } catch (e: any) { toast.error(e.message); }
    finally { setAsking(false); }
  }

  return <div className="fam-route">
    {dialog}
    <div className="sub-cap">Subprojects</div>
    {closed.map(r => <Delegation key={r.id} project={project} r={r} locked={!!locked} open={open} decide={decide} />)}
    {target && <div className="fam-row static">
      <span className="fam-ring" />
      <span className="fam-main"><b>{target.split(' ')[1]}</b> is blocked and could become its own project</span>
      <button className="btn-pill" disabled={!!locked} onClick={() => delegate(target)}>Ask the Orchestrator</button>
    </div>}
  </div>;
}
