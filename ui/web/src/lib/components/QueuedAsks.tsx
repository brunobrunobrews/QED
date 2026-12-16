import { publicHandle } from '../roles';
import { toast } from 'sonner';
import { api } from '../api';

interface Ask { sending?: boolean; key: string; target: string; text: string; to: string[] }

export function QueuedAsks({ projectId, items, channel, refresh }: {
  projectId: string;
  items: Ask[];
  channel: string;
  refresh: () => void;
}) {
  async function cancel(key: string) {
    try {
      await api.cancelAsk(projectId, key);
      toast.success('Queued request cancelled');
    } catch (e: any) {
      toast.error(e.message);
    } finally {
      refresh();
    }
  }
  return <>{items.filter(item => ['all', 'human', item.target].includes(channel) ||
    item.to.includes(channel) || item.to.includes('all')).map(item => (
    <article key={item.key} className="bmsg me">
      <div className="mhead">
        <strong>@{publicHandle(item.target)}</strong>
        <span className="badge accent">{item.sending ? 'Sending before startup' : 'Queued for startup'}</span>
        {!item.sending && <button type="button" className="btn-link" onClick={() => cancel(item.key)}>Cancel request</button>}
      </div>
      <div style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>{item.text}</div>
    </article>
  ))}</>;
}
