import { useState } from 'react';
import { toast } from 'sonner';
import { api } from '../api';
import { useConfirm } from './ConfirmDialog';

type Slot = { branch: string; attempt: number; strategy?: string; pending?: string; reserved: boolean };
type Steering = { routes: { id: string; status: string; owner?: string }[]; slots: Slot[] };

/** "Select route": make the route shown in Routes the current route of a
 *  branch. Uses the same manual switch as the Steer strategy control: the
 *  running branch parks its work at the next checkpoint (or on Continue) and
 *  starts, or resumes, this route. */
export function SelectRoute({ project, routeId, refresh }: { project: any; routeId: string; refresh?: () => void }) {
  const [branch, setBranch] = useState('');
  const [busy, setBusy] = useState(false);
  const [ask, dialog] = useConfirm();
  const steering: Steering | null | undefined = project?.controls?.steering;
  if (!steering?.slots?.length) return null;
  const slots = steering.slots;
  const route = steering.routes.find((r) => r.id === routeId);
  const slot = slots.find((s) => s.branch === (route?.owner || branch))
    ?? slots.find((s) => s.strategy === routeId) ?? slots[0];
  const running = !!project.meta?.running;
  const locked = busy || project.meta?.stopping || project.meta?.inherited_stop || project.controls?.gate;

  let note = '';
  if (slot.strategy === routeId) note = `Current route of ${slot.branch}`;
  else if (slot.pending === routeId) note = `Switch queued for ${slot.branch}`;
  else if (slot.reserved) note = `${slot.branch} is waiting for a child project`;
  else if (slot.pending) note = `${slot.branch} already has a switch to ${slot.pending} queued`;
  else if (!route) note = 'Not available to select';
  else if (route.owner && route.owner !== slot.branch) note = `Reserved by ${route.owner}`;
  else if (route.status === 'active') note = 'Another branch is on this route';

  async function select() {
    const ok = await ask({ title: `Select ${routeId} for ${slot.branch}?`, confirm: `Select ${routeId}`,
      body: (running ? 'The current stage finishes first. ' : 'The change applies on Continue. ') +
        (route?.status === 'paused' ? 'Its saved checkpoint resumes.' : 'It starts a fresh plan; earlier work is kept.') });
    if (!ok) return;
    setBusy(true);
    try {
      await api.steer(project.meta.id, slot.branch, slot.attempt, routeId, 0);
      toast.success(running ? `${routeId} selected for the next checkpoint` : `${routeId} queued for Continue`);
      refresh?.();
    } catch (e: any) {
      toast.error(e.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="select-route">
      {dialog}
      {slots.length > 1 ? (
        <select aria-label="Branch" disabled={!!route?.owner} value={slot.branch} onChange={(e) => setBranch(e.currentTarget.value)}>
          {slots.map((s) => (
            <option key={s.branch} value={s.branch}>
              {s.branch} · {s.strategy || 'unassigned'}
            </option>
          ))}
        </select>
      ) : null}
      {note ? (
        <span className="select-route-note">{note}</span>
      ) : (
        <button
          type="button"
          className="btn-pill"
          disabled={!!locked}
          onClick={select}
          title={running ? 'Switch this branch to the route at its next checkpoint' : 'Switch this branch to the route on Continue'}
        >
          Select route
        </button>
      )}
    </div>
  );
}
