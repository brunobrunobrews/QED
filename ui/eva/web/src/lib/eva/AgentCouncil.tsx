import { useRef, useState } from 'react';
import { toast } from 'sonner';
import { api, deliveryNotice } from '../api';
import { chamberRing, magiDisplayText } from '../magi';
import { BoardMessage } from '../../../../../web/src/lib/components/BoardMessage';
import { publicHandle, roleName, handleOf } from '../../../../../web/src/lib/roles';

interface Agent {
  role: string;
  name: string;
  active: unknown[];
  waiting?: boolean;
  disabled?: boolean;
  waiting_until?: string;
  calls: number;
  /** Distinct agents that have held this role, active or not. */
  agents?: number;
  now_text: string;
  mode?: string;
  assignmentLabel?: string;
  now_elapsed: string;
  elapsed_text: string;
  model: string;
}
interface Props {
  channel: string;
  select: (role: string) => void;
  projectId: string;
  agents: Agent[];
  mentions: { name: string }[];
  messages: { id: number; from: string; to: string[]; text: string; type: string; ts?: string }[];
  pendingReplies?: { id: number; role: string; started: number }[];
  onRefresh?: () => void;
}

const addresses: Record<string, string> = { literature: 'literature_survey', summary: 'proof_summary' };
const number = (i: number) => String(i + 1).padStart(2, '0');

export function AgentChannels({ agents, calls, onConnect }: {
  agents: Agent[];
  calls: { role:string; ok:boolean; call:string; seconds:number; assignmentLabel?:string }[];
  onConnect: (role: string) => void;
}) {
  if (!agents.length) return null;
  const liveCount = agents.filter(a => a.active.length && !a.waiting).length;

  return (
    <section className="council card">
      <div className="eva-tab-bar">
        <span className="eva-tab-head">AGENT CHANNELS</span>
        <span className="eva-tab-meta">{liveCount} LIVE / {agents.length} &nbsp; NEWEST AT TOP · BLUE = OK · RED = FAILED</span>
      </div>
      <div className="agent-lines">
        {agents.map((a,i) => {
          const history=calls.filter(c=>c.role===a.role).slice(0,60);
          const live = a.active.length > 0 && !a.waiting;
          return <button key={a.role} className={live ? 'live' : a.calls ? 'used' : ''}
            onClick={() => onConnect(a.role)}
            title={[a.name, a.model, a.now_text, a.now_elapsed, a.elapsed_text].filter(Boolean).join(' / ')}>
            <span>A-{number(i)}</span>
            <svg viewBox="0 0 94 200" preserveAspectRatio="none" aria-hidden>
              <path d="M1 0V188L12 199H82L93 188V0" fill="none" stroke="#9a471d"/>
              {Array.from({length:10},(_,j)=>
                <g className="bank-tick" key={j} transform={`translate(0 ${j*18+5})`}>
                  <path d="M0 0L10 5V14L0 9Z M84 5L94 0V9L84 14Z" fill="currentColor"/>
                </g>)}
              {Array.from({length:60},(_,k)=>{
                const row=Math.floor(k/4), col=k%4;
                const isLiveSlot = live && k === 0;
                const call = live ? history[k - 1] : history[k];
                const fill = isLiveSlot
                  ? '#ffb02e'
                  : call
                    ? (call.ok ? '#44bbff' : '#ff1733')
                    : '#090614';
                const stroke = isLiveSlot
                  ? '#ffe39a'
                  : call
                    ? (call.ok ? '#8ecaff' : '#ff6545')
                    : '#2e3e8a';
                return <path key={k} className="scanner-cell"
                  transform={`translate(${21+col*15+(row%2)*7.5} ${10+row*12.2})`}
                  d="M0 -7L6.5 -3.5V3.5L0 7L-6.5 3.5V-3.5Z"
                  fill={fill}
                  stroke={stroke}>
                  {isLiveSlot ? <title>LIVE: {a.now_text || 'running'}</title> : call && <title>{(call.assignmentLabel || call.call)+' / '+call.seconds+'s / '+(call.ok?'OK':'FAILED')}</title>}
                </path>;
              })}
              <path d="M12 190H82V195H12Z" fill="currentColor"/>
            </svg>
            <b>{magiDisplayText(a.name)}</b>
            <span className="channel-model">{a.model || 'Default'}</span>
            <small>{a.waiting ? 'QUOTA WAIT' : live ? a.assignmentLabel || a.mode || 'LIVE' : a.disabled ? 'OFF' : a.agents ? a.agents + (a.agents === 1 ? ' AGENT' : ' AGENTS') : 'IDLE'}</small>
          </button>
        })}
      </div>
    </section>
  );
}

export function AgentCouncil({ projectId, agents, mentions, messages, channel, select, pendingReplies = [], onRefresh }: Props) {
  const [paused, setPaused] = useState(false);
  const input = useRef<HTMLTextAreaElement>(null);
  const role = agents.find(a => a.role === channel)?.role ?? agents[0]?.role ?? '';
  const [drafts, setDrafts] = useState<Record<string,string>>({});
  const [pending, setPending] = useState('');
  const [error, setError] = useState('');
  const agent = agents.find(a => a.role === role);
  const handle = addresses[role] ?? role;
  const available = mentions?.some(m => handleOf(m.name) === handle);
  const draft = drafts[role] ?? '';
  const thread = [...messages]
    .reverse()
    .filter(m => m.type !== 'event' && (m.from === handle || m.to?.includes(handle) || m.to?.includes('all')));
  const isReplying = pendingReplies.some(p => p.role === handle);

  function connect(a: Agent) {
    select(a.role);
    setError('');
    requestAnimationFrame(() => input.current?.focus());
  }

  async function send(mode: 'ask' | 'queue' = 'ask') {
    if (!available || !draft.trim() || pending) return;
    setPending(`${role}:${mode}`);
    setError('');
    try {
      if (mode === 'ask') {
        const res = await api.askBoard(projectId, draft.trim(), { to: [handle] });
        setDrafts(prev => ({ ...prev, [role]: '' }));
        toast.success(deliveryNotice(res));
      } else {
        await api.postBoard(projectId, draft.trim(), { to: [handle], type: 'info', force_board: true });
        setDrafts(prev => ({ ...prev, [role]: '' }));
        toast.success('Queued for @' + magiDisplayText(publicHandle(handle)));
      }
      onRefresh?.();
    } catch (e) {
      const msg = 'Could not transmit to @' + publicHandle(handle) + '. ' + (e instanceof Error ? e.message : '');
      setError(msg);
      toast.error(msg);
    } finally {
      setPending('');
    }
  }

  if (!agents.length) return <p>No agent channels available for this run.</p>;
  return (
    <section className="committee" aria-label="Agent communications">
      <header><strong>TEXT ONLY</strong><span>PROOF COMMITTEE // {agents.length} CHANNELS</span>
        <button aria-pressed={paused} onClick={() => setPaused(!paused)}>
          {paused ? 'RESUME ORBIT' : 'PAUSE ORBIT'}
        </button>
      </header>
      <div className="committee-body">
        <div className="chamber">
          <div className="camera" style={chamberRing(agents.length)}>
            <div className="table-plane" aria-hidden />
            <div className="orbit" data-paused={paused}>
              {agents.map((a,i) => (
                <button className="monolith" key={a.role} aria-pressed={a.role === role}
                  aria-label={magiDisplayText(a.name)} title={magiDisplayText(a.name)} onClick={() => connect(a)}
                  style={{transform: `rotateY(${360*i/agents.length}deg) translateZ(calc(-1 * var(--radius)))`}}>
                  <span className="slab-front">
                    <strong>{number(i)}</strong><b>{magiDisplayText(a.name)}</b>
                    <span className="channel-model">{a.model || 'Default'}</span>
                    <small>{a.waiting ? 'QUOTA WAIT' : a.active.length ? a.assignmentLabel || a.mode || 'LIVE' : 'STANDBY'}</small>
                  </span>
                  <span className="slab-back"><strong>{number(i)}</strong><small>Q.E.D.</small></span>
                  <i className="edge-left" /><i className="edge-right" /><i className="edge-top" /><i className="edge-bottom" />
                </button>
              ))}
            </div>
          </div>
        </div>
          {agent && <div className="transmission">
            <select aria-label="Message recipient" value={role} onChange={e => select(e.target.value)}>
              {agents.map((a,i) => <option key={a.role} value={a.role}>{number(i)} / {magiDisplayText(a.name)}</option>)}
            </select>
            <small>{agent.model || 'DEFAULT'} / {agent.agents ?? 0} AGENTS · {agent.calls} CALLS / {agent.elapsed_text}</small>
            <p>{agent.now_text || 'Standby'} {agent.now_elapsed}</p>
            <div className="channel-log selectable" key={role}>
              {!thread.length && !isReplying && <small>No board messages for this channel.</small>}
              {thread.map(m => <article key={m.id}>
                <b>#{m.id} / {magiDisplayText(roleName(m.from))} → {m.to?.length ? m.to.map(x => magiDisplayText(roleName(x))).join(', ') : 'board'}</b>
                <BoardMessage key={m.ts} projectId={projectId} message={m} />
              </article>)}
              {isReplying && <article>
                <b>@{magiDisplayText(publicHandle(handle))}</b>
                <small>Composing live reply…</small>
              </article>}
            </div>
            {available ? <>
              <label htmlFor="agent-draft">TO @{magiDisplayText(publicHandle(handle))}</label>
              <textarea id="agent-draft" ref={input} rows={4} value={draft} disabled={!!pending}
                placeholder="Write a message for the agent..."
                onChange={e => setDrafts({...drafts,[role]:e.target.value})}
                onKeyDown={e => {
                  if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); void send('ask'); }
                }} />
              <div style={{ display: 'flex', gap: '0.4rem' }}>
                <button style={{ flex: 1 }} disabled={!!pending || !draft.trim()} onClick={() => void send('ask')}>
                  {pending === `${role}:ask` ? 'ASKING...' : 'ASK / CTRL + ENTER'}
                </button>
                <button disabled={!!pending || !draft.trim()} onClick={() => void send('queue')}>
                  {pending === `${role}:queue` ? 'QUEUING...' : 'QUEUE'}
                </button>
              </div>
            </> : <p>Monitor only. This role has no direct board address.</p>}
            {error && <p role="alert">{error}</p>}
          </div>}
        </div>

    </section>
  );
}

export function AgentTree({
  agents,
  onConnect,
}: {
  agents: Agent[];
  calls?: { role: string; ok: boolean }[];
  onConnect: (role: string) => void;
}) {
  if (!agents.length) return null;
  const liveCount = agents.filter((a) => a.active.length > 0 && !a.waiting).length;

  return (
    <section className="nerve-spine card" aria-label="Agent nerve spine">
      <div className="eva-tab-bar">
        <span className="eva-tab-head">
          NERVE SPINE <span className="jp">神経軸</span>
        </span>
        <span className="eva-tab-meta">{liveCount}/{agents.length} BLUE</span>
      </div>
      <div className="nerve-spine-body">
        <div className="nerve-spine-bus" aria-hidden />
        <div className="nerve-spine-list">
          {agents.map((a, i) => {
            const active = a.active.length > 0 && !a.waiting;
            const name = magiDisplayText(a.name);
            return (
              <button
                key={a.role}
                type="button"
                className="nerve-row"
                data-active={active ? 'true' : 'false'}
                onClick={() => onConnect(a.role)}
                title={`${name} / ${a.model || "Default"} · ${active ? 'ACTIVE' : a.waiting ? 'QUOTA WAIT (INACTIVE)' : a.disabled ? 'OFF IN SETTINGS' : 'INACTIVE'} · ${a.agents ?? 0} agents · ${a.calls} calls`}
              >
                <span className="nerve-code">A-{number(i)}</span>
                <span className="nerve-trace" aria-hidden>
                  <i className="nerve-node" />
                </span>
                <span className="nerve-slab">
                  <i className="nerve-tab" aria-hidden />
                  <span className="nerve-lbl">{name}{a.disabled && " (off)"}</span>
                  <span className="nerve-model">{a.model || 'Default'}</span>
                </span>
              </button>
            );
          })}
        </div>
      </div>
      <div className="nerve-spine-foot">
        <span className="ns-key"><i className="ns-dot blue" /> ACTIVE</span>
        <span className="ns-key"><i className="ns-dot red" /> INACTIVE</span>
      </div>
    </section>
  );
}
