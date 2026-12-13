import { useEffect, useMemo, useRef, useState } from 'react';
import { toast } from 'sonner';
import { api } from '../api';
import { magiDisplayText } from '../magi';
import { MathText } from '../components/MathText';
import { Switch } from '../components/Switch';

interface BoardViewProps {
  projectId: string;
  activity: any;
  mentions: { name: string; desc: string }[];
  onRefresh: () => void;
}

const QUICK_TARGETS = [
  { handle: 'strategist', label: '@strategist', desc: 'Chair / route planner' },
  { handle: 'strategist_1', label: '@strategist_1', desc: 'MELCHIOR-1 (Structural & Algebraic)' },
  { handle: 'strategist_2', label: '@strategist_2', desc: 'BALTHASAR-2 (Analytic & Combinatorial)' },
  { handle: 'strategist_3', label: '@strategist_3', desc: 'CASPER-3 (Obstruction & Duality)' },
  { handle: 'decomposer', label: '@decomposer', desc: 'Step plan author' },
  { handle: 'key_prover', label: '@key_prover', desc: 'Key-step prover' },
  { handle: 'detail_prover', label: '@detail_prover', desc: 'Detail prover' },
  { handle: 'regulator', label: '@regulator', desc: 'Failure router' },
  { handle: 'structural_verifier', label: '@structural_verifier', desc: 'Structure check' },
  { handle: 'detailed_verifier', label: '@detailed_verifier', desc: 'Line-by-line check' },
  { handle: 'all', label: '@all', desc: 'Broadcast to all' },
];

export function BoardView({ projectId, activity, mentions, onRefresh }: BoardViewProps) {
  const [channel, setChannel] = useState<string>('all');
  const [target, setTarget] = useState<string>('strategist');
  const [showEvents, setShowEvents] = useState<boolean>(false);
  const [draft, setDraft] = useState<string>('');
  const [replyTo, setReplyTo] = useState<{ id: number; from: string } | null>(null);
  const [sending, setSending] = useState<'none' | 'ask' | 'queue'>('none');

  const feedEndRef = useRef<HTMLDivElement | null>(null);
  const inputRef = useRef<HTMLTextAreaElement | null>(null);

  const rawMessages: any[] = activity?.messages ?? [];
  const pendingReplies: { id: number; role: string; started: number }[] = activity?.pending_replies ?? [];
  const agents: any[] = activity?.agents ?? [];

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
    feedEndRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' });
  }, [visibleMessages.length, pendingReplies.length]);

  const targetOptions = useMemo(() => {
    const seen = new Set<string>();
    const out: { handle: string; label: string; desc: string }[] = [];
    for (const t of QUICK_TARGETS) {
      seen.add(t.handle);
      out.push(t);
    }
    for (const m of mentions || []) {
      if (!seen.has(m.name) && m.name !== 'human') {
        seen.add(m.name);
        out.push({ handle: m.name, label: `@${m.name}`, desc: m.desc });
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
        toast.success(`Transmitted to @${magiDisplayText(res.target)}`, {
          description: 'Awaiting live agent response on the board…',
        });
      } else {
        await api.postBoard(projectId, text, {
          to,
          type: replyTo ? 'answer' : 'info',
          reply_to: replyTo?.id,
          force_board: true,
        });
        setDraft('');
        setReplyTo(null);
        toast.success(`Queued for @${magiDisplayText(target)}`, {
          description: 'Will be injected on next pipeline turn.',
        });
      }
      onRefresh();
    } catch (e: any) {
      toast.error(mode === 'ask' ? 'Transmission failed' : 'Queue failed', { description: e.message });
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
          <span className="sub-cap" style={{ margin: 0 }}>COMM CHANNELS // 通信</span>
          <span className="mono dim">{roleCounts.all || 0}</span>
        </div>
        <button
          type="button"
          className={`board-ch${channel === 'all' ? ' on' : ''}`}
          onClick={() => selectChannel('all')}
        >
          <span className="board-ch-dot" style={{ background: 'var(--accent-text)' }} />
          <span className="board-ch-name">ALL DISPATCHES</span>
          <span className="mono dim">{roleCounts.all || 0}</span>
        </button>
        <button
          type="button"
          className={`board-ch${channel === 'human' ? ' on' : ''}`}
          onClick={() => selectChannel('human')}
        >
          <span className="board-ch-dot" style={{ background: 'var(--ok)' }} />
          <span className="board-ch-name">@HUMAN THREAD</span>
          <span className="mono dim">{roleCounts.human || 0}</span>
        </button>

        <div className="board-rail-sep">AGENTS</div>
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
                <span className="board-ch-name">@{magiDisplayText(t.handle)}</span>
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
              {channel === 'all' ? 'AGENT BOARD // ALL CHANNELS' : `CHANNEL // @${magiDisplayText(channel)}`}
            </strong>
            <div className="dim" style={{ fontSize: '0.78rem' }}>
              Direct two-way comms · Ask &amp; Reply Now for immediate response, or Queue for next pipeline turn.
            </div>
          </div>
          <label className="ev-tog">
            <span>System events</span>
            <Switch checked={showEvents} label="Show system events" onChange={setShowEvents} />
          </label>
        </div>

        <div className="board-stream selectable">
          {!visibleMessages.length && !pendingReplies.length ? (
            <div className="board-empty">
              <p className="muted" style={{ margin: 0 }}>
                No dispatches on this channel yet. Select a target below and press <b>Ask &amp; Reply Now</b> to speak
                directly with an agent, or <b>Queue for Run</b> to steer its next turn.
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
                  data-type={m.type}
                  className={`bmsg${isHuman ? ' me' : ''}${m.type === 'event' ? ' ev' : ''}`}
                  style={!isHuman ? { borderLeftColor: m.color } : undefined}
                >
                  <div className="mhead">
                    <strong>
                      #{m.id} @{magiDisplayText(m.from)}
                    </strong>
                    <span className="dim">→</span>
                    <span className="mono acc">
                      {m.to?.length ? m.to.map((x: string) => `@${magiDisplayText(x)}`).join(' ') : 'board'}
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
                  {m.text ? <MathText text={m.text} block /> : null}
                </article>
              );
            })
          )}

          {pendingReplies.map((p) => (
            <div key={`pending-${p.id}-${p.role}`} className="bmsg pending">
              <div className="mhead">
                <span className="spin" style={{ width: '0.7rem', height: '0.7rem' }} />
                <strong>@{magiDisplayText(p.role)}</strong>
                <span className="muted">is composing a reply to #{p.id}…</span>
              </div>
            </div>
          ))}
          <div ref={feedEndRef} />
        </div>

        <div className="board-compose">
          <div className="board-compose-bar">
            <label className="board-to-lbl">
              <span className="dim">TO</span>
              <select
                aria-label="Recipient agent"
                value={target}
                onChange={(e) => setTarget(e.currentTarget.value)}
              >
                {targetOptions.map((o) => (
                  <option key={o.handle} value={o.handle}>
                    @{magiDisplayText(o.handle)} — {o.desc}
                  </option>
                ))}
              </select>
            </label>
            {replyTo ? (
              <span className="badge accent">
                Replying to #{replyTo.id} (@{magiDisplayText(replyTo.from)})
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
              placeholder={`Transmit to @${magiDisplayText(target)}… (Ctrl+Enter to Ask & Reply Now)`}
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
                title="Transmit and invoke the agent immediately for a live reply"
              >
                {sending === 'ask' ? 'TRANSMITTING…' : 'Ask & Reply Now'}
              </button>
              <button
                type="button"
                className="btn-pill"
                disabled={!draft.trim() || sending !== 'none'}
                onClick={() => void sendMessage('queue')}
                title="Queue on the board for the agent's next pipeline turn"
              >
                {sending === 'queue' ? 'QUEUING…' : 'Queue for Run'}
              </button>
            </div>
          </div>
        </div>
      </section>
    </div>
  );
}
