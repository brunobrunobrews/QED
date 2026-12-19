import { useId } from 'react';
import { useBoard } from '../../Workspace';
import './boardActions.css';

interface Props {
  live: boolean;
  askLabel: string;
  send: (mode: 'ask' | 'queue') => void;
  eva?: boolean;
  thread?: boolean;
}

export function BoardActions({ live, askLabel, send, eva, thread }: Props) {
  const { draft, sending } = useBoard();
  const id = useId();
  const disabled = !draft.trim() || sending !== 'none';
  if (thread) return <div className="board-actions">
    <div>
      <button type="button" className="btn-pill primary" disabled={disabled} onClick={()=>send('ask')}>
        {sending==='ask'?'Opening…':'Open thread'}
      </button>
      <small>Invite the selected recipient and any @mentions. {live?'Replies appear here.':'Replies start on Continue.'}</small>
    </div>
  </div>;
  const command = /^\/(interview|pollinate|seminar|conference)\b/i.test(draft);
  return (
    <div className="board-actions">
      <div>
        <button type="button" className="btn-pill primary" disabled={disabled}
          aria-describedby={id + '-send'} onClick={() => send('ask')}
          title={live ? 'Message active agents or prompt an idle recipient' : 'Queued until Start or Continue. No quota used now.'}>
          {sending === 'ask' ? (eva ? 'TRANSMITTING…' : 'Asking…') : askLabel}
        </button>
        <small id={id + '-send'}>{live ? 'Requests a reply now.' : 'Requests a reply on start or resume.'}</small>
      </div>
      <div>
        <button type="button" className="btn-pill" disabled={disabled || command}
          aria-describedby={id + '-brief'} onClick={() => send('queue')}
          title="Save guidance without waking an agent or using quota now.">
          {sending === 'queue' ? (eva ? 'QUEUING…' : 'Posting…') : 'Brief for Run'}
        </button>
        <small id={id + '-brief'}>Guides the next turn. No reply requested.</small>
      </div>
    </div>
  );
}
