import { BoardThread } from '../../../../../web/src/lib/components/ResearchView';
import { institutionalAction } from '../../../../../web/src/lib/components/Institution';
import { useBoard } from '../../../../../web/src/Workspace';
import { useEffect, useMemo, useRef, useState } from 'react';
import { toast } from 'sonner';
import { api, deliveryNotice } from '../api';
import { chamberRing, magiDisplayText } from '../magi';
import { BoardActions } from '../../../../../web/src/lib/components/BoardActions';
import { BoardMessage } from '../../../../../web/src/lib/components/BoardMessage';
import { QueuedAsks } from '../../../../../web/src/lib/components/QueuedAsks';
import { Switch } from '../../../../../web/src/lib/components/Switch';
import { roleName, publicHandle } from '../../../../../web/src/lib/roles';
import { RecipientPicker, recipientOptions, type Mention } from '../../../../../web/src/lib/components/RecipientPicker';
import { useAgentMap } from '../../../../../web/src/lib/components/AgentPicker';

interface AgentEntry {
  role: string;
  name: string;
  active: unknown[];
  waiting?: boolean;
  waiting_until?: string;
  calls: number;
  now_text: string;
  now_elapsed: string;
  elapsed_text: string;
  model: string;
}

interface BoardViewProps {
  projectId: string;
  activity: any;
  mentions: (Mention & { strategy?: string })[];
  onRefresh: () => void;
  /** Routes and agents for the strategy-map selector. */
  project?: any;
}

const ROLE_TO_HANDLE: Record<string, string> = {
  literature: 'literature_survey',
  summary: 'proof_summary',
};

const HANDLE_TO_ROLE: Record<string, string> = {
  literature_survey: 'literature',
  proof_summary: 'summary',
};

const QUICK_TARGETS = [
  { handle: 'strategist', label: '@orchestrator', desc: 'Orchestrator / route planner' },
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

const padNum = (i: number) => String(i + 1).padStart(2, '0');

export function BoardView({
  projectId,
  activity,
  mentions,
  onRefresh,
  project,
}: BoardViewProps) {
  const { channel, setChannel, target, setTarget, showEvents, setShowEvents,
    draft, setDraft, replyTo, setReplyTo, sending, setSending } = useBoard();
  const [paused, setPaused] = useState(false);
  const feedEndRef = useRef<HTMLDivElement | null>(null);
  const inputRef = useRef<HTMLTextAreaElement | null>(null);

  const queued = activity?.queued_asks ?? [];
  const live = Boolean(activity?.can_ask_now);
  const askLabel = project?.controls?.institution?.human?.joined ? 'Post on Board' : live ? 'Send message' : 'Send on Continue';
  const rawMessages: any[] = activity?.messages ?? [];
  const pendingReplies: { id: number; role: string; started: number }[] = activity?.pending_replies ?? [];
  const rawAgents: AgentEntry[] = activity?.agents ?? [];

  // Keep the 3D monolith chamber populated even before the first run creates agent stats
  const agents: AgentEntry[] = useMemo(() => {
    if (rawAgents.length) return rawAgents;
    return QUICK_TARGETS.filter((t) => t.handle !== 'all').map((t) => ({
      role: t.handle,
      name: t.handle,
      active: [],
      calls: 0,
      now_text: '',
      now_elapsed: '',
      elapsed_text: '',
      model: '',
    }));
  }, [rawAgents]);

  // Normalize channel to board handle for message filtering and compose targeting
  const channelHandle = ROLE_TO_HANDLE[channel] ?? channel;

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
      if (channelHandle === 'all') return true;
      return (
        m.from === channelHandle ||
        (m.to || []).includes(channelHandle) ||
        (m.to || []).includes('all')
      );
    });
  }, [chronological, showEvents, channelHandle]);

  // Open on the newest message: jump (no animation) when the Board opens or the
  // channel changes, and hold the bottom while math and fonts finish laying out,
  // unless the reader scrolls up. Later arrivals still glide into view.
  const jumpRef = useRef(true);
  const pinnedRef = useRef(true);
  useEffect(() => {
    jumpRef.current = true;
    pinnedRef.current = true;
  }, [channelHandle, showEvents]);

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
  }, [visibleMessages.length, pendingReplies.length, queued.length, channelHandle, showEvents]);

  const targetOptions = useMemo(() => recipientOptions(QUICK_TARGETS, mentions), [mentions]);
  const map = useAgentMap(project, (h) => h === 'human');

  const selectedAgent = useMemo(() => {
    if (channel === 'all' || channel === 'human') return null;
    const mappedRole = HANDLE_TO_ROLE[channel] ?? channel;
    return agents.find((a) => a.role === channel || a.role === mappedRole || (ROLE_TO_HANDLE[a.role] ?? a.role) === channelHandle) ?? null;
  }, [agents, channel, channelHandle]);

  const selectFilter = (ch: string) => {
    setChannel(ch);
    const h = ROLE_TO_HANDLE[ch] ?? ch;
    if (h !== 'all' && h !== 'human' && h !== 'orchestrator') {
      setTarget(h);
    }
  };

  const connectMonolith = (a: AgentEntry) => {
    const h = ROLE_TO_HANDLE[a.role] ?? a.role;
    if (channel === a.role || channelHandle === h) {
      // Clicking the active monolith toggles back to ALL DISPATCHES
      setChannel('all');
      return;
    }
    setChannel(a.role);
    setTarget(h);
    requestAnimationFrame(() => inputRef.current?.focus());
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
        toast.success('Brief saved', {
          description: res.mode === 'queued' ? 'Will be posted before proof work starts.' : 'Will be delivered on its next turn.',
        });
      }
      onRefresh();
    } catch (e: any) {
      toast.error(mode === 'ask' ? 'Transmission failed' : 'Queue failed', { description: e.message });
    } finally {
      setSending('none');
    }
  };

  return (
    <section className="committee committee-board" aria-label="Proof committee and agent board">
      <header>
        <strong>TEXT ONLY</strong>
        <span>PROOF COMMITTEE // {agents.length} CHANNELS</span>
        <div className="committee-filters" role="tablist" aria-label="Board channel filter">
          <button
            type="button"
            className={`cf-pill${channelHandle === 'all' ? ' on' : ''}`}
            onClick={() => selectFilter('all')}
          >
            ALL ({roleCounts.all || 0})
          </button>
          <button
            type="button"
            className={`cf-pill${channelHandle === 'human' ? ' on' : ''}`}
            onClick={() => selectFilter('human')}
          >
            @HUMAN ({roleCounts.human || 0})
          </button>
        </div>
        <button
          type="button"
          className="orbit-toggle"
          aria-pressed={paused}
          onClick={() => setPaused((p) => !p)}
        >
          {paused ? 'RESUME ORBIT' : 'PAUSE ORBIT'}
        </button>
      </header>

      <div className="committee-body committee-board-body">
        <div className="chamber">
          <div className="camera" style={chamberRing(agents.length)}>
            <div className="table-plane" aria-hidden />
            <div className="orbit" data-paused={paused}>
              {agents.map((a, i) => {
                const h = ROLE_TO_HANDLE[a.role] ?? a.role;
                const isSelected = channel === a.role || channelHandle === h;
                const isLive = (a.active?.length > 0 && !a.waiting) || pendingReplies.some((p) => p.role === h || p.role === a.role);
                const msgCount = roleCounts[h] || roleCounts[a.role] || 0;
                const statusTxt = a.waiting
                  ? 'QUOTA WAIT'
                  : isLive
                    ? 'LIVE'
                    : msgCount > 0
                      ? `${msgCount} MSG`
                      : 'STANDBY';
                return (
                  <button
                    key={a.role}
                    type="button"
                    className={`monolith${isLive ? ' is-live' : ''}`}
                    aria-pressed={isSelected}
                    aria-label={magiDisplayText(a.name)}
                    title={`${magiDisplayText(a.name)} / ${a.model || "Default"} — click to filter & message (${statusTxt})`}
                    onClick={() => connectMonolith(a)}
                    style={{
                      transform: `rotateY(${(360 * i) / agents.length}deg) translateZ(calc(-1 * var(--radius)))`,
                    }}
                  >
                    <span className="slab-front">
                      {msgCount > 0 && <i key={msgCount} className="slab-signal" aria-hidden/>}
                      <strong>{padNum(i)}</strong>
                      <b>{magiDisplayText(a.name)}</b>
                      <small>{statusTxt}</small>
                      {a.model && <span className="slab-model">{a.model}</span>}
                    </span>
                    <span className="slab-back">
                      <strong>{padNum(i)}</strong>
                      <small>Q.E.D.</small>
                    </span>
                    <i className="edge-left" />
                    <i className="edge-right" />
                    <i className="edge-top" />
                    <i className="edge-bottom" />
                  </button>
                );
              })}
            </div>
          </div>
          <div className="chamber-caption">
            {selectedAgent ? (
              <>
                <span className="cc-focus">LOCKED: @{magiDisplayText(selectedAgent.name)}</span>
                <span className="cc-meta">
                  {selectedAgent.model || 'DEFAULT'} · {selectedAgent.calls} CALLS
                  {selectedAgent.elapsed_text ? ` · ${selectedAgent.elapsed_text}` : ''}
                </span>
                <button type="button" className="cc-clear" onClick={() => selectFilter('all')}>
                  SHOW ALL
                </button>
              </>
            ) : (
              <span className="cc-meta">CLICK A MONOLITH TO FILTER CHANNEL &amp; TARGET AGENT</span>
            )}
          </div>
        </div>

        <div className="committee-board-pane">
          <div className="board-head committee-board-head">
            <div style={{ minWidth: 0 }}>
              <strong>
                {channelHandle === 'all'
                  ? 'AGENT BOARD // ALL DISPATCHES'
                  : `CHANNEL // @${magiDisplayText(publicHandle(channelHandle))}`}
              </strong>
              <div className="cb-sub">
                {selectedAgent?.now_text
                  ? `${selectedAgent.now_text}${selectedAgent.now_elapsed ? ` (${selectedAgent.now_elapsed})` : ''}`
                  : 'Send to active inboxes or ask an idle agent. Brief for Run saves guidance for later.'}
              </div>
            </div>
            <label className="ev-tog">
              <span>System events</span>
              <Switch checked={showEvents} label="Show system events" onChange={setShowEvents} />
            </label>
          </div>

          <div className="board-stream committee-board-stream selectable" onScroll={(e) => { const s = e.currentTarget; pinnedRef.current = s.scrollHeight - s.scrollTop - s.clientHeight < 48; }}>
            {!visibleMessages.length && !pendingReplies.length && !queued.length ? (
              <div className="board-empty">
                <p className="muted" style={{ margin: 0 }}>
                  No dispatches on this channel yet. Click a monolith or choose a recipient below and press{' '}
                  <b>{askLabel}</b> to message current agents, or <b>Brief for Run</b> to steer its next turn.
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
                    {m.reply_to && <svg className="reply-link" viewBox="0 0 90 18" aria-hidden>
                      <path d="M1 2H28L42 16H89" fill="none" stroke="currentColor"/>
                      <path d="M1 2H28L42 16H89" pathLength="1" fill="none" className="signal-packet"/>
                    </svg>}
                    <div className="mhead">
                      <strong>
                        #{m.id} {magiDisplayText(assignmentName(m))}
                      </strong>
                      <span className="dim">→</span>
                      <span className="mono acc">
                        {m.to?.length ? m.to.map((x: string) => `@${magiDisplayText(publicHandle(x))}`).join(' ') : 'board'}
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
                      <BoardThread id={projectId} message={m.id} links={project.controls.institution.discussionLinks?.[m.id]}/>}
                  </article>
                );
              })
            )}

            {pendingReplies.map((p) => (
              <div key={`pending-${p.id}-${p.role}`} className="bmsg pending">
                <div className="mhead">
                  <span className="spin" style={{ width: '0.7rem', height: '0.7rem' }} />
                  <strong>{magiDisplayText(roleName(p.role))}</strong>
                  <span className="muted">is composing a reply to #{p.id}…</span>
                </div>
              </div>
            ))}
            <QueuedAsks items={queued} projectId={projectId} channel={channel} refresh={onRefresh} />
            <div ref={feedEndRef} />
          </div>

          <div className="board-compose committee-board-compose">
            <div className="board-compose-bar">
              <div className="board-to-lbl">
                <span className="dim">TO</span>
                <RecipientPicker options={targetOptions} value={target} onChange={setTarget} display={magiDisplayText} map={map} />
              </div>
              {project?.controls?.institution && !replyTo &&
                <button type="button" className="btn-pill" aria-pressed={newThread} disabled={sending!=='none'}
                  onClick={() => {setThreadProject(newThread?'':projectId); inputRef.current?.focus();}}>
                  {newThread?'Cancel thread':'+ New thread'}
                </button>}
              {replyTo ? (
                <span className="badge accent">
                  Replying to #{replyTo.id} (@{magiDisplayText(publicHandle(replyTo.from))})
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
                placeholder={newThread ? 'Start a discussion. Add @mentions to invite more colleagues…' : `Transmit to @${magiDisplayText(publicHandle(target))}… (Ctrl+Enter to ${askLabel})`}
                onChange={(e) => setDraft(e.currentTarget.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) {
                    e.preventDefault();
                    void sendMessage('ask');
                  }
                }}
              />
              <BoardActions thread={newThread} live={live} askLabel={askLabel} send={sendMessage} eva />
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
