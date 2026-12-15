import { useBoard } from '../../Workspace';
import { useEffect, useMemo, useRef, useState } from 'react';
import { toast } from 'sonner';
import { api } from '../api';
import { BoardMessage } from '../components/BoardMessage';
import { QueuedAsks } from '../components/QueuedAsks';
import { Switch } from '../components/Switch';
import { handleOf, roleName } from '../roles';

interface BoardViewProps {
  projectId: string;
  activity: any;
  mentions: { name: string; desc: string }[];
  onRefresh: () => void;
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

export function BoardView({ projectId, activity, mentions, onRefresh }: BoardViewProps) {
  const { channel, setChannel, target, setTarget, showEvents, setShowEvents,
    draft, setDraft, replyTo, setReplyTo, sending, setSending } = useBoard();
  const feedEndRef = useRef<HTMLDivElement | null>(null);
  const inputRef = useRef<HTMLTextAreaElement | null>(null);

  const queued = activity?.queued_asks ?? [];
  const live = Boolean(activity?.can_ask_now);
  const askLabel = live ? 'Ask & Reply Now' : 'Ask on Continue';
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

  useEffect(() => {
    // Leave the reader in place when a new update arrives during expansion.
    if (feedEndRef.current?.parentElement?.querySelector('.board-expand[aria-expanded="true"]')) return;
    feedEndRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' });
  }, [visibleMessages.length, pendingReplies.length, queued.length]);

  const targetOptions = useMemo(() => {
    const seen = new Set<string>();
    const out: { handle: string; label: string; desc: string }[] = [];
    for (const t of QUICK_TARGETS) {
      seen.add(t.handle);
      out.push(t);
    }
    for (const m of mentions || []) {
      const handle = handleOf(m.name);
      if (!seen.has(handle) && handle !== 'human') {
        seen.add(handle);
        out.push({ handle, label: roleName(handle), desc: m.desc });
      }
    }
    return out;
  }, [mentions]);

  const selectChannel = (ch: string) => {
    setChannel(ch);
    if (ch !== 'all' && ch !== 'human' && ch !== 'orchestrator') {
      setTarget(ch);
    }
  };

  const handleReplyClick = (msg: any) => {
    const who = msg.from && msg.from !== 'human' && msg.from !== 'orchestrator' ? msg.from : target;
    setTarget(who);
    setReplyTo({ id: msg.id, from: msg.from });
    requestAnimationFrame(() => inputRef.current?.focus());
  };

  const sendMessage = async (mode: 'ask' | 'queue') => {
    const text = draft.trim();
    if (!text || sending !== 'none') return;
    setSending(mode);
    try {
      const to = [target];
      if (mode === 'ask') {
        const res = await api.askBoard(projectId, text, { to, reply_to: replyTo?.id });
        setDraft('');
        setReplyTo(null);
        if (res.mode === 'queued') {
          toast.success('Request queued', { description: 'The agent will reply when you start or continue this project.' });
        } else {
          toast.success('Asked @' + res.target, { description: 'Waiting for a live reply on the Board.' });
        }
      } else {
        const res = await api.postBoard(projectId, text, {
          to,
          type: replyTo ? 'answer' : 'info',
          reply_to: replyTo?.id,
          force_board: true,
        });
        setDraft('');
        setReplyTo(null);
        toast.success(`Queued for @${target}`, { description: res.mode === 'queued' ? 'Will be posted before proof work starts.' : 'Will be delivered on its next turn.' });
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

        <div className="board-rail-sep">Agents</div>
        <div className="board-rail-list">
          {QUICK_TARGETS.filter((t) => t.handle !== 'all').map((t) => {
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
              {channel === 'all' ? 'Agent Board — All Channels' : `Channel: @${channel}`}
            </strong>
            <div className="dim" style={{ fontSize: '0.78rem' }}>
              Two-way dialogue with agents · Ask Now for an immediate reply or Queue for the next pipeline turn.
            </div>
          </div>
          <label className="ev-tog">
            <span>System events</span>
            <Switch checked={showEvents} label="Show system events" onChange={setShowEvents} />
          </label>
        </div>

        <div className="board-stream selectable">
          {!visibleMessages.length && !pendingReplies.length && !queued.length ? (
            <div className="board-empty">
              <p className="muted" style={{ margin: 0 }}>
                No messages in this channel yet. Pick an agent below and click <b>{askLabel}</b> to talk
                directly, or <b>Queue for Run</b> to steer its next turn.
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
                      #{m.id} <span title={'@' + m.from}>{roleName(m.from)}</span>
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
                      {isLive ? 'live reply' : isAuto ? 'agent update' : m.type.replace('_', ' ')}
                    </span>
                    {m.reply_to ? <span className="mono dim">re #{m.reply_to}</span> : null}
                    <span className="mono dim" style={{ marginLeft: 'auto' }}>
                      {m.ts}
                    </span>
                    {!isHuman && m.type !== 'event' ? (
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
            <label className="board-to-lbl">
              <span className="dim">To</span>
              <select
                aria-label="Recipient agent"
                value={target}
                onChange={(e) => setTarget(e.currentTarget.value)}
              >
                {targetOptions.map((o) => (
                  <option key={o.handle} value={o.handle}>
                    {o.label} — {o.desc}
                  </option>
                ))}
              </select>
            </label>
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

          <div className="board-compose-row">
            <textarea
              ref={inputRef}
              rows={2}
              value={draft}
              disabled={sending !== 'none'}
              placeholder={`Message @${target}… (Ctrl+Enter to ${askLabel})`}
              onChange={(e) => setDraft(e.currentTarget.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) {
                  e.preventDefault();
                  void sendMessage('ask');
                }
              }}
            />
            <div className="board-compose-acts">
              <button
                type="button"
                className="btn-pill primary"
                disabled={!draft.trim() || sending !== 'none'}
                onClick={() => void sendMessage('ask')}
                title={live ? 'Ask for a live reply' : 'The agent will reply when you start or continue the project. No quota is used now.'}
              >
                {sending === 'ask' ? 'Asking…' : askLabel}
              </button>
              <button
                type="button"
                className="btn-pill"
                disabled={!draft.trim() || sending !== 'none'}
                onClick={() => void sendMessage('queue')}
                title="Queue message on the board for the agent's next pipeline turn (0 tokens now)"
              >
                {sending === 'queue' ? 'Posting…' : 'Queue for Run'}
              </button>
            </div>
          </div>
        </div>
      </section>
    </div>
  );
}
