import { useState } from 'react';
import { toast } from 'sonner';
import { api } from '../api';

export function RetryQuota({ project, refresh, eva = false }: {
  project: any; refresh: () => void; eva?: boolean;
}) {
  const [pending, setPending] = useState('');
  const { id, run_pid, running, stopping } = project.meta;
  const quota = project.telemetry.quota;
  const calls = project.activity?.heartbeat?.active ?? [];
  const tokens = calls.filter((c: any) => c.waiting_until && c.quota_token).map((c: any) => c.quota_token);
  const key = JSON.stringify([id, run_pid, tokens, quota.at]);
  const busy = pending === key;
  const legacy = running && !tokens.length;
  const retry = async () => {
    setPending(key);
    try {
      await api.retryQuota(id, run_pid, tokens, quota.at);
      toast.success(running ? 'Retry requested for waiting calls' : 'Resuming from saved progress');
      refresh();
    } catch (error: any) {
      setPending('');
      refresh();
      toast.error('Could not retry', { description: error.message });
    }
  };
  return <button type="button" className={eva ? 'eu-btn' : 'btn-pill accent'}
    disabled={busy || stopping || legacy} onClick={retry}
    title={legacy ? 'This older runner needs a resume to support manual retry.'
      : 'Retry waiting calls now. Other calls keep running.'}>
    {busy ? 'Retrying?' : 'Retry now'}
  </button>;
}
