import { lead } from '../roles';
import { useEffect, useRef, useState } from 'react';
import { toast } from 'sonner';
import { api } from '../api';

export type StopTarget = {
  id: string;
  name: string;
  running: boolean;
  loose_checkpoint?: boolean;
  run_pid: number | null;
  stop_run: string | null;
  stopping: boolean;
  pending_stop?: string | null;
  stop_children?: number;
  inherited_stop?: boolean;
  stop_tree?: { id: string; name: string; pid: number; run: string };
  stop_parent?: { name: string; strategy: string; step: string; branch?: string; running: boolean };
};

export function AbortSafeStop({ target, refresh, close }: {
  target: StopTarget;
  refresh: () => void;
  close?: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const token = target.pending_stop;
  if (!token) return null;

  async function abort() {
    if (!token || busy) return;
    setBusy(true);
    try {
      await api.abortSafeStop(target.id, target.run_pid, target.stop_run, token);
      toast.success('Safe Stop aborted', { description: 'The affected runs will continue.' });
    } catch (error) {
      toast.error('Could not abort Safe Stop', {
        description: error instanceof Error ? error.message : 'Check run status.',
      });
    } finally {
      setBusy(false);
      refresh();
      close?.();
    }
  }

  return (
    <button type="button" className={close ? undefined : 'btn-pill primary'} disabled={busy} onClick={abort}>
      {close ? <><strong>Abort Safe Stop</strong><span>Keep this run going and retain saved progress.</span></>
        : 'Abort Safe Stop'}
    </button>
  );
}

export function StopDialog({ target, close, refresh, onImmediate }: {
  target: StopTarget;
  close: () => void;
  refresh: () => void;
  onImmediate?: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const cancel = useRef<HTMLButtonElement>(null);
  const [busy, setBusy] = useState(false);
  const waiting = !target.running;
  const parent = target.stop_parent;
  const children = target.stop_children ?? 0;
  const supported = !!target.stop_run || (waiting && target.run_pid === null);
  useEffect(() => {
    dialog.current?.showModal();
    cancel.current?.focus();
  }, []);

  async function stop(mode: 'safe' | 'safe_now' | 'immediate', tree = false) {
    if (busy) return;
    setBusy(true);
    try {
      const root = tree && target.stop_tree;
      const result = root ? await api.stop(root.id, mode, root.pid, root.run)
        : await api.stop(target.id, mode, target.run_pid, target.stop_run);
      if (result.pending) {
        toast(mode === 'safe_now' ? 'Safe Stop Now requested' : 'Safe Stop requested', { description: mode === 'safe_now'
          ? 'Wrap-up sent to active agents. Calls that cannot read it will finish normally.'
          : target.loose_checkpoint
          ? 'Asking active provers to save progress and stop.'
          : 'Active calls can finish. No new calls will start.' });
      } else {
        if (mode === 'immediate' && !waiting) onImmediate?.();
        toast('Run stopped', { description: parent ? 'The parent slot has been released.' : 'Continue resumes from saved work.' });
      }
    } catch (error) {
      toast.error('Could not stop', { description: error instanceof Error ? error.message : 'Check run status.' });
    } finally {
      refresh();
      close();
    }
  }

  return (
    <dialog ref={dialog} className="model-confirm stop-dialog" aria-labelledby="stop-title"
      onCancel={event => { event.preventDefault(); if (!busy) close(); }}>
      <h2 id="stop-title">{target.stopping ? 'Safe Stop in progress' : parent ? 'Stop the family or end this delegation?' : 'Stop this run?'}</h2>
      <p>{target.name}</p>
      {target.inherited_stop && <p role="alert">
        An ancestor requested Safe Stop for this project tree. The waiting branch will stay paused.
        Only the project that requested the stop can abort it, until the first run commits.
      </p>}
      {target.stop_tree && !target.stopping && !target.inherited_stop &&
        <button type="button" disabled={busy} onClick={() => stop('safe', true)}>
          <strong>Safe Stop entire project tree</strong>
          <span>Pause {target.stop_tree.name} and all attached projects. Continue from the top parent to resume together.</span>
        </button>}
      {target.stop_tree && !target.stopping && !target.inherited_stop &&
        <button type="button" disabled={busy} onClick={() => stop('safe_now', true)}>
          <strong>Safe Stop Now · entire project tree</strong>
          <span>Ask active agents in {target.stop_tree.name} and its descendants to wrap up and save.</span>
        </button>}
      {!target.inherited_stop && parent && <p role="alert">
        <strong>{parent.name} &middot; {parent.strategy} {parent.step}</strong><br />
        {parent.branch
          ? (parent.running
            ? `Stopping only this child resumes branch ${parent.branch} on the same strategy without a proof.`
            : `Branch ${parent.branch} will resume without a proof when you continue the parent.`)
          : 'Stopping only this child frees the parent slot. The parent can move on without a proof.'}
        {' '}The parent {lead()} will be notified when this stop takes effect.
      </p>}
      {!target.inherited_stop && children > 0 && <p role="alert">
        <strong>{children} active {children === 1 ? 'subproject' : 'subprojects'}</strong> will also stop,
        including nested runs. Waiting branches stay paused. After Safe Stop, Continue resumes the attached runs that stopped together.
        {target.pending_stop && ' Abort applies to the group until the first run commits.'}
      </p>}
      {!target.inherited_stop && <>
      {target.pending_stop ? <AbortSafeStop target={target} refresh={refresh} close={close} /> :
      <button type="button" disabled={busy || !supported || target.stopping} onClick={() => stop('safe')}>
        <strong>{parent ? 'Safe Stop child only' : 'Safe Stop'}</strong>
        <span>{target.stopping ? (target.loose_checkpoint ? 'Saving branch progress...' : 'Waiting for active calls to finish.')
          : !supported ? 'Unavailable on this runner. Available after starting with the updated Harness.'
          : waiting && children ? 'Finish active calls in the subprojects, then stop.'
          : waiting && parent ? 'End this delegation and keep saved work.'
          : waiting ? 'Cancel automatic resume. No calls are active.'
          : target.loose_checkpoint ? 'Ask each active prover to save progress and stop. This can take one extra request per prover. Continue picks up from the saved work.'
          : 'Let active calls finish and save their results. Skip new calls and quota waits.'}</span>
      </button>}
      {(!waiting || children > 0) && !target.stopping &&
        <button type="button" disabled={busy || !supported} onClick={() => stop('safe_now')}>
          <strong>{parent ? 'Safe Stop Now · child only' : 'Safe Stop Now'}</strong>
          <span>Ask all active agents to wrap up and save now. Calls that cannot receive a message mid-turn finish normally.</span>
        </button>}
      <button className="immediate-stop" type="button" disabled={busy} onClick={() => stop('immediate')}>
        <strong>{parent ? 'Immediate Stop child only' : 'Immediate Stop'}</strong>
        <span>{waiting && !children ? (parent ? 'End this delegation now.' : 'Clear the quota wait now. Saved work stays available.')
          : 'Interrupt all branches now. Unsaved progress will be lost.'}</span>
      </button>
      </>}
      <div><button ref={cancel} type="button" disabled={busy} onClick={close}>{target.stopping ? 'Close' : 'Cancel'}</button></div>
    </dialog>
  );
}
