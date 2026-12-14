import { useState } from 'react';
import { toast } from 'sonner';
import { api } from '../api';

export function DeleteProject({ meta, onRemoved }: { meta: any; onRemoved: () => void }) {
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const blocked = meta.running || meta.inherited_stop || meta.stop_children > 0;
  const action = meta.external ? 'Remove from Harness' : 'Delete project';

  async function remove() {
    setBusy(true);
    try {
      await api.deleteProject(meta);
      toast.success(meta.external ? 'Removed from Harness' : 'Project moved to trash');
      onRemoved();
    } catch (e: any) {
      toast.error('Could not remove project', { description: e.message });
      setBusy(false);
    }
  }

  return <div style={{ marginTop: '1rem' }}>
    {blocked ? <p className="set-muted">Stop this project and its active subprojects before removing it.</p> : confirm && (
      <p role="alert" style={{ overflowWrap: 'anywhere' }}>
        <strong>{meta.name}</strong> — {meta.external
          ? 'Remove this project from the list? Files stay in their original folder.'
          : 'Move this project, its runs, brief and attachments to proof_runs/.trash?'}
      </p>
    )}
    <div className="act-row">
      {confirm && !blocked && <button className="btn-pill" type="button" disabled={busy}
        onClick={() => setConfirm(false)}>Cancel</button>}
      <button className="btn-pill danger" type="button" disabled={busy || blocked}
        onClick={() => confirm ? remove() : setConfirm(true)}>
        {confirm && !blocked ? (meta.external ? 'Confirm removal' : 'Move to trash') : action + '…'}
      </button>
    </div>
  </div>;
}
