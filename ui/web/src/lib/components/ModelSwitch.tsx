import { useEffect, useRef, useState } from 'react';
import { toast } from 'sonner';
import { api } from '../api';
import type { RoleEntry } from './ModelWheel';

type Change = {
  canSchedule: boolean; choosing: boolean; deferred: boolean; id: string; pid: number | null; role: string; label: string;
  fromModel: string; target: string; skip: boolean;
};

export function useModelSwitch(refresh: () => void) {
  const modal = useRef<HTMLDialogElement>(null);
  const [change, setChange] = useState<Change | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (change) modal.current?.showModal();
  }, [change]);

  function request(meta: { id: string; run_pid: number | null; running: boolean; live_models?: boolean; live_agents?: boolean; live_timing?: boolean }, role: RoleEntry, target: string) {
    const deferred = meta.running && (!meta.live_models || ((role.agent || role.id === "librarian") && !meta.live_agents));
    setChange({ canSchedule: !!meta.live_timing && !deferred, choosing: !!meta.live_timing && meta.running && !deferred, deferred, id: meta.id, pid: meta.run_pid, role: role.id, label: role.label,
      fromModel: role.model_id, target, skip: false });
  }

  async function confirm(timing: 'next' | 'immediate') {
    if (!change || busy) return;
    setBusy(true);
    try {
      if (change.deferred) {
        await api.updateConfig(change.id, { quick: { [change.role]: change.target }, deferModel: true });
        toast.success('Model saved for the next run');
        setChange(null);
        return;
      }
      const result = await api.switchModel({ ...change, timing });
      if (timing === 'next') {
        toast.success('Model scheduled', { description: 'Current calls will finish. The next call for this role will use the new model.' });
        setChange(null);
        return;
      }
      if (result.needsConfirmation) {
        setChange({ ...change, skip: true });
        return;
      }
      toast.success(change.pid ? 'Model switched' : 'Run resumed', { description: result.saved
        ? 'Handoff saved for the next matching model call.'
        : 'Resuming from saved files without a model handoff.' });
      setChange(null);
    } catch (error) {
      toast.error('Could not complete model switch', {
        description: error instanceof Error ? error.message : 'Check the run status.',
      });
      setChange(null);
    } finally {
      setBusy(false);
      refresh();
    }
  }

  return [request, change && (
    <dialog ref={modal} className="model-confirm" aria-labelledby="model-title"
      onCancel={event => { event.preventDefault(); if (!busy) setChange(null); }}>
      <h2 id="model-title">{change.deferred ? 'Save model for next run?' : change.choosing ? 'When should the model change?' : 'Switch immediately?'}</h2>
      <p>{change.label} &middot; {change.fromModel} &rarr; <strong>{change.target}</strong></p>
      {change.choosing ? <p>Next step lets current calls finish. The new model will take over on the next call for this role.</p>
        : change.deferred ? <p>This runner does not support live switching yet. The current run will keep its model. The new selection takes effect on the next start or resume.</p> : <>
      {change.deferred ? <p>This runner does not support live switching yet. The current run will keep its model. The new selection takes effect on the next start or resume.</p> : <>
      <p><strong>Unsaved progress in interrupted calls will be lost.</strong> {change.pid
        ? 'Only active calls using this role will restart. Other branches keep running.'
        : 'The paused run will resume from saved files.'}</p>
      <p aria-live="polite">{busy ? (change.skip ? 'Switching model...' : 'Preparing handoff...')
        : change.skip ? 'The outgoing model could not save a handoff. The run has not been interrupted. Continue without a handoff?'
        : 'If quota remains, the outgoing model will summarize the saved workspace in one extra request. This may cost tokens and take about a minute. With exhausted quota, only saved files carry over.'}</p></>}</>}
      <div>
        <button type="button" disabled={busy} onClick={() => setChange(null)}>Cancel</button>
        {change.choosing ? <>
          <button type="button" disabled={busy} onClick={() => setChange({ ...change, choosing: false })}>Immediately</button>
          <button type="button" disabled={busy} onClick={() => confirm('next')}>{busy ? 'Saving...' : 'Next step'}</button>
        </> : <>
          {change.canSchedule && !change.skip && <button type="button" disabled={busy}
            onClick={() => confirm('next')}>Next step instead</button>}
          <button type="button" disabled={busy} onClick={() => confirm('immediate')}>
            {change.deferred ? 'Save for next run' : change.skip ? 'Switch without handoff' : 'Switch now'}
          </button>
        </>}
      </div>
    </dialog>
  )] as const;
}
