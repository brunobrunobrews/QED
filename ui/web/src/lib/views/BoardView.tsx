import { BoardThread } from '../components/ResearchView';
import { institutionalAction } from '../components/Institution';
import { useBoard } from '../../Workspace';
import { useEffect, useMemo, useRef, useState } from 'react';
import { toast } from 'sonner';
import { api, deliveryNotice } from '../api';
import { BoardActions } from '../components/BoardActions';
import { BoardMessage } from '../components/BoardMessage';
import { QueuedAsks } from '../components/QueuedAsks';
import { Switch } from '../components/Switch';
import { roleName, publicHandle } from '../roles';
import { RecipientPicker, recipientOptions, type Mention } from '../components/RecipientPicker';
import { useAgentMap } from '../components/AgentPicker';

interface BoardViewProps {
  projectId: string;
  activity: any;
  mentions: (Mention & { strategy?: string })[];
  onRefresh: () => void;
  /** Routes and agents for the strategy-map selector. */
  project?: any;
}

const QUICK_TARGETS = ([
  ['strategist', 'Leads the strategist panel, maps routes and steers the run'],
  ['strategist_1', 'Panel seat 1'],
  ['strategist_2', 'Panel seat 2'],
  ['strategist_3', 'Panel seat 3'],
  ['strategy_judge', 'Rules on a strategy after each attempt'],
  ['decomposer', 'Writes the step plan'],
  ['key_prover', 'Proves the key steps'],
  ['detail_prover', 'Proves the routine steps'],
  ['regulator', 'Decides what to do after a failed verification'],
  ['structural_verifier', 'Checks the proof\'s structure'],
  ['detailed_verifier', 'Checks every step'],
  ['all', 'Every agent'],
] as const).map(([handle, desc]) => ({ handle, label: roleName(handle), desc }));

export function BoardView({ projectId, activity, mentions, onRefresh, project }: BoardViewProps) {
  const { channel, setChannel, target, setTarget, showEvents, setShowEvents,
    draft, setDraft, replyTo, setReplyTo, sending, setSending } = useBoard();
  const feedEndRef = useRef<HTMLDivElement | null>(null);
  const inputRef = useRef<HTMLTextAreaElement | null>(null);

  const queued = activity?.queued_asks ?? [];
  const live = Boolean(activity?.can_ask_now);
  const askLabel = project?.controls?.institution?.human?.joined ? 'Post on Board' : live ? 'Send message' : 'Send on Continue';
  const rawMessages: any[] = activity?.messages ?? [];
  const pendingReplies: { id: number; role: string; started: number }[] = activity?.pending_replies ?? [];
  const agents: any[] = activity?.agents ?? [];

  // Messages arrive newest-first from server; show chronologically (oldest -> newest) for natural dialogue.
  const chronological = useMemo(() => [...rawMessages].reverse(), [rawMessages]);

  const roleCounts = useMemo(() => {
    const counts: Record<string, number> = { all: 0 };
    for (const m of chronological) {
      if (!showEvents && m.type === 'event') continue;
      counts.all += 1;
      const participants = new Set<string>([m.from, ...(m.to || [])]);
      for (const p of participants) {
        counts[p] = (counts[p] || 0) + 1;
      }
    }
    return counts;
  }, [chronological, showEvents]);

  const visibleMessages = useMemo(() => {
    return chronological.filter((m) => {
      if (!showEvents && m.type === 'event') return false;
      if (channel === 'all') return true;
      return m.from === channel || (m.to || []).includes(channel) || (m.to || []).includes('all');
    });
  }, [chronological, showEvents, channel]);

  // Open on the newest message: jump (no animation) when the Board opens or the
  // channel changes, and hold the bottom while math and fonts finish laying out,
  // unless the reader scrolls up. Later arrivals still glide into view.
  const jumpRef = useRef(true);
  const pinnedRef = useRef(true);
  useEffect(() => {
    jumpRef.current = true;
    pinnedRef.current = true;
  }, [channel, showEvents]);

  useEffect(() => {
    const stream = feedEndRef.current?.parentElement;
    if (!stream) return;
    if (jumpRef.current) {
      if (visibleMessages.length) jumpRef.current = false;
      const toEnd = () => { if (pinnedRef.current) stream.scrollTop = stream.scrollHeight; };
      toEnd();
      const frame = requestAnimationFrame(toEnd);
      const timers = [150, 400, 1000, 2000].map((ms) => setTimeout(toEnd, ms));
      return () => {
        cancelAnimationFrame(frame);
        timers.forEach(clearTimeout);
      };
    }
    // Leave the reader in place when a new update arrives during expansion.
    if (stream.querySelector('.board-expand[aria-expanded="true"]')) return;
    feedEndRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' });
  }, [visibleMessages.length, pendingReplies.length, queued.length, channel, showEvents]);

  const targetOptions = useMemo(() => recipientOptions([...QUICK_TARGETS], mentions), [mentions]);
  const map = useAgentMap(project, (h) => h === 'human');
  const railRoles = useMemo(() => targetOptions.filter((t) => t.kind === 'role' && t.handle !== 'orchestrator'), [targetOptions]);

  const selectChannel = (ch: string) => {
    setChannel(ch);
    if (ch !== 'all' && ch !== 'human' && ch !== 'orchestrator') {
      setTarget(ch);
    }
  };

  const sender = (m: any) => {
    const address = m.context?.call;
    return address?.startsWith(m.from + '_') && targetOptions.some(t => t.handle === address) ? address : m.from;
  };
  const assignmentName = (m: any) => roleName(sender(m), mentions?.find(t => t.name === sender(m))?.strategy);
  const handleReplyClick = (msg: any) => {
    const who = msg.from && msg.from !== 'human' && msg.from !== 'orchestrator' ? sender(msg) : target;
    setTarget(who);
    setReplyTo({ id: msg.id, from: sender(msg) });
    requestAnimationFrame(() => inputRef.current?.focus());
  };

  const [threadProject, setThreadProject] = useState('');
  const newThread = threadProject === projectId && !replyTo;
  useEffect(() => { if (replyTo) setThreadProject(''); }, [replyTo]);
  const [intent, setIntent] = useState('contribute');
  const participating = project?.controls?.institution?.human?.joined;
  const sendMessage = async (mode: 'ask' | 'queue') => {
    const text = draft.trim();
    if (!text || sending !== 'none') return;
    setSending(mode);
    try {
      const to = [target];
      if (newThread) {
        await institutionalAction(projectId, participating ? intent : 'direct', {
          text, to: target === 'all' ? [] : to, thread: 'discussion',
        });
        setChannel('all');
        setDraft('');
        setThreadProject('');
        toast.success('Thread opened', { description: live ? 'Replies will appear on the Board.' : 'Invitations will be delivered on Continue.' });
      } else if (participating && mode === 'ask' && !/^\/(interview|pollinate|seminar|conference)\b/i.test(text)) {
        await institutionalAction(projectId, intent, { text, to: target === 'all' ? [] : to, reply_to: replyTo?.id });
        setDraft(''); setReplyTo(null);
        toast.success(intent === 'direct' ? 'Direction sent' : 'Contribution posted');
      } else if (mode === 'ask') {
        const res = await api.askBoard(projectId, text, { to, reply_to: replyTo?.id });
        setDraft('');
        setReplyTo(null);
        toast.success(deliveryNotice(res));
      } else {
        const res = await api.postBoard(projectId, text, {
          to,
          type: replyTo ? 'answer' : 'info',
          reply_to: replyTo?.id,
          force_board: true,
        });
        setDraft('');
        setReplyTo(null);
        toast.success('Brief saved', { description: res.mode === 'queued' ? 'Will be posted before proof work starts.' : 'Will be delivered on its next turn.' });
      }
      onRefresh();
    } catch (e: any) {
      toast.error(mode === 'ask' ? 'Ask failed' : 'Post failed', { description: e.message });
    } finally {
      setSending('none');
    }
  };

  const activeRoles = useMemo(() => {
    const s = new Set<string>();
    for (const a of agents) {
      if (a.active?.length && !a.waiting) s.add(a.role);
    }
    return s;
  }, [agents]);

  return (
    <div className="board-page">
      <aside className="board-rail card">
        <div className="board-rail-head">
          <span className="sub-cap" style={{ margin: 0 }}>Channels</span>
          <span className="mono dim">{roleCounts.all || 0}</span>
        </div>
        <button
          type="button"
          className={`board-ch${channel === 'all' ? ' on' : ''}`}
          onClick={() => selectChannel('all')}
        >
          <span className="board-ch-dot" style={{ background: 'var(--accent-text)' }} />
          <span className="board-ch-name">All board messages</span>
          <span className="mono dim">{roleCounts.all || 0}</span>
        </button>
        <button
          type="button"
          className={`board-ch${channel === 'human' ? ' on' : ''}`}
          onClick={() => selectChannel('human')}
        >
          <span className="board-ch-dot" style={{ background: 'var(--ok)' }} />
          <span className="board-ch-name">@human dialogue</span>
          <span className="mono dim">{roleCounts.human || 0}</span>
        </button>

        <div className="board-rail-sep">Roles</div>
        <div className="board-rail-list">
          {railRoles.map((t) => {
            const live = activeRoles.has(t.handle) || pendingReplies.some((p) => p.role === t.handle);
            const cnt = roleCounts[t.handle] || 0;
            return (
              <button
                key={t.handle}
                type="button"
                className={`board-ch${channel === t.handle ? ' on' : ''}`}
                onClick={() => selectChannel(t.handle)}
                title={t.desc}
              >
                <span className={`board-ch-dot${live ? ' live' : ''}`} />
                <span className="board-ch-name">{t.label}</span>
                {cnt > 0 ? <span className="mono dim">{cnt}</span> : null}
              </button>
            );
          })}
        </div>
      </aside>

      <section className="board-main card">
        <div className="board-head">
          <div>
            <strong>
              {channel === 'all' ? 'Agent Board — All Channels' : `Channel: @${publicHandle(channel)}`}
            </strong>
            <div className="dim" style={{ fontSize: '0.78rem' }}>
              Ask for a reply or send a brief for the next assignment.
            </div>
          </div>
          <label className="ev-tog">
            <span>System events</span>
            <Switch checked={showEvents} label="Show system events" onChange={setShowEvents} />
          </label>
        </div>

        <div className="board-stream selectable" onScroll={(e) => { const s = e.currentTarget; pinnedRef.current = s.scrollHeight - s.scrollTop - s.clientHeight < 48; }}>
          {!visibleMessages.length && !pendingReplies.length && !queued.length ? (
            <div className="board-empty">
              <p className="muted" style={{ margin: 0 }}>
                No messages in this channel yet. Pick an agent below and click <b>{askLabel}</b> to send a message, or <b>Brief for Run</b> to steer its next turn.
              </p>
            </div>
          ) : (
            visibleMessages.map((m) => {
              const isHuman = m.from === 'human';
              const isAuto = Boolean(m.context?.auto_summary);
              const isLive = Boolean(m.context?.live_chat);
              return (
                <article
                  key={m.id}
                  className={`bmsg${isHuman ? ' me' : ''}${m.type === 'event' ? ' ev' : ''}`}
                  style={!isHuman ? { borderLeftColor: m.color } : undefined}
                >
                  <div className="mhead">
                    <strong>
                      #{m.id} <span title={'@' + publicHandle(sender(m))}>{assignmentName(m)}</span>
                    </strong>
                    <span className="dim">→</span>
                    <span className="mono acc">
                      {m.to?.length ? m.to.map((x: string) => roleName(x)).join(', ') : 'board'}
                    </span>
                    <span
                      className={`badge ${
                        m.type === 'escalation'
                          ? 'bad'
                          : m.type === 'cannot_follow'
                            ? 'warn'
                            : m.type === 'question'
                              ? 'accent'
                              : m.type === 'answer'
                                ? 'ok'
                                : ''
                      }`}
                    >
                      <i />
                      {m.context?.director ? 'director' : m.context?.contribute ? 'contribution' :
                          m.context?.decision ? 'decision requested' : m.context?.progress ? 'progress' :
                          m.context?.verb === 'invite' ? 'invitation' :
                          isLive ? 'live reply' : isAuto ? 'agent update' : m.type.replace('_', ' ')}
                    </span>
                    {m.reply_to ? <span className="mono dim">re #{m.reply_to}</span> : null}
                    <span className="mono dim" style={{ marginLeft: 'auto' }}>
                      {m.ts}
                    </span>
                    {(!isHuman || m.context?.thread) && m.type !== 'event' ? (
                      <button
                        type="button"
                        className="btn-link"
                        style={{ fontSize: '0.74rem' }}
                        onClick={() => handleReplyClick(m)}
                      >
                        Reply
                      </button>
                    ) : null}
                  </div>
                  {m.text ? <BoardMessage key={[projectId, m.id, m.ts].join(':')} projectId={projectId} message={m} /> : null}
                    {project?.controls?.institution && (m.reply_to || m.type==='question' || m.context?.thread) &&
                      <BoardThread id={projectId} message={m.id}/>}
                </article>
              );
            })
          )}

          {pendingReplies.map((p) => (
            <div key={`pending-${p.id}-${p.role}`} className="bmsg pending">
              <div className="mhead">
                <span className="spin" style={{ width: '0.7rem', height: '0.7rem' }} />
                <strong>{roleName(p.role)}</strong>
                <span className="muted">is thinking and replying to #{p.id}…</span>
              </div>
            </div>
          ))}
          <QueuedAsks items={queued} projectId={projectId} channel={channel} refresh={onRefresh} />
          <div ref={feedEndRef} />
        </div>

        <div className="board-compose">
          <div className="board-compose-bar">
            <div className="board-to-lbl">
              <span className="dim">To</span>
              <RecipientPicker options={targetOptions} value={target} onChange={setTarget} map={map} />
            </div>
            {project?.controls?.institution && !replyTo &&
                <button type="button" className="btn-pill" aria-pressed={newThread} disabled={sending!=='none'}
                  onClick={() => {setThreadProject(newThread?'':projectId); inputRef.current?.focus();}}>
                  {newThread?'Cancel thread':'+ New thread'}
                </button>}
              {replyTo ? (
              <span className="badge accent">
                Replying to #{replyTo.id} ({roleName(replyTo.from)})
                <button
                  type="button"
                  className="btn-link"
                  style={{ marginLeft: '0.35rem' }}
                  onClick={() => setReplyTo(null)}
                >
                  ×
                </button>
              </span>
            ) : null}
          </div>

          {participating && <select className="institution-intent" aria-label="Board message intent" value={intent} onChange={e => setIntent(e.target.value)}>
              <option value="contribute">Contribute · as a researcher</option>
              <option value="direct">Direct · as director</option>
            </select>}
          <div className="board-compose-row">
            <textarea
              ref={inputRef}
              rows={2}
              value={draft}
              disabled={sending !== 'none'}
              placeholder={newThread ? 'Start a discussion. Add @mentions to invite more colleagues…' : `Message @${publicHandle(target)} or start with @key_prover_a8_r3_p1 for one assignment…`}
              onChange={(e) => setDraft(e.currentTarget.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) {
                  e.preventDefault();
                  void sendMessage('ask');
                }
              }}
            />
            <BoardActions thread={newThread} live={live} askLabel={askLabel} send={sendMessage} />
          </div>
        </div>
      </section>
    </div>
  );
}
