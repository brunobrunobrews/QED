import { useEffect, useMemo, useRef, useState } from 'react';
import { AnimatePresence, motion } from 'motion/react';
import { toast } from 'sonner';
import { institutionalAction } from '../components/Institution';
import { useBoard } from '../../Workspace';
import { api, deliveryNotice } from '../api';
import { BoardMessage } from '../components/BoardMessage';
import { CopyPill } from '../components/CopyPill';
import { MathText } from '../components/MathText';
import { QueuedAsks } from '../components/QueuedAsks';
import { RecipientPicker, recipientOptions, type Mention } from '../components/RecipientPicker';
import { useAgentMap } from '../components/AgentPicker';
import { ThreadDrawerSkeleton } from '../components/Skeleton';
import { roleName, publicHandle } from '../roles';
import './boardChat.css';

interface BoardViewProps {
  projectId: string;
  activity: any;
  mentions: (Mention & { strategy?: string })[];
  onRefresh: () => void;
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
] as const);
const HYBRID_TARGETS = ([
  ['strategist', 'Sets priorities and commissions research'],
  ['researcher', 'Investigate open questions'],
  ['synthesizer', 'Keeps the shared picture current'],
  ['immune', 'Hunts for counterexamples and hidden assumptions'],
  ['structural_verifier', 'Checks the proof\'s structure'],
  ['detailed_verifier', 'Checks every step'],
  ['all', 'Every agent'],
] as const);

function parseVerificationReceipt(m: any): { requestName: string; depends: string[]; rest: string } | null {
  if (m.from !== 'orchestrator' || typeof m.text !== 'string') return null;
  const match = /^Answer to your request\s+([^\s:]+):\s*\nverify(?:\s+--depends\s+([^\n]+))?\s*\n([\s\S]*)$/i.exec(m.text.trim());
  if (!match) return null;
  const depends = (match[2] || '')
    .split(/[,\s]+/)
    .map((s) => s.trim())
    .filter(Boolean);
  return { requestName: match[1], depends, rest: match[3].trim() };
}

function isTurnLogMessage(m: any): boolean {
  if (m.type === 'event') return true;
  if (m.context?.auto_summary) return true;
  return false;
}

function isDecisionMessage(m: any): boolean {
  return Boolean(
    m.context?.decision ||
      m.type === 'escalation' ||
      m.type === 'cannot_follow' ||
      m.type === 'question',
  );
}

function avatarColor(handle: string, explicit?: string): string {
  if (explicit) return explicit;
  const palette = ['#9dd3f5', '#c2a3f5', '#f0b956', '#67d5c8', '#5fd38d', '#f2867c'];
  let h = 0;
  for (let i = 0; i < handle.length; i++) h = (h * 31 + handle.charCodeAt(i)) >>> 0;
  return palette[h % palette.length];
}

function initialsOf(label: string): string {
  const parts = label.replace(/[#@·]/g, ' ').trim().split(/\s+/).filter(Boolean);
  if (parts.length >= 2) return (parts[0][0] + parts[1][0]).toUpperCase();
  return (parts[0] || '?').slice(0, 2).toUpperCase();
}

function CompactReceipt({ message, receipt }: { message: any; receipt: { requestName: string; depends: string[]; rest: string } }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="bc-receipt">
      <button type="button" className="bc-receipt-btn" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
        <span className="badge accent">
          <i />
          verify
        </span>
        <strong className="mono" style={{ fontSize: '0.76rem', color: 'var(--text)' }}>
          {receipt.requestName}
        </strong>
        {receipt.depends.length > 0 && (
          <span style={{ color: 'var(--text-muted)' }}>
            depends on {receipt.depends.slice(0, 5).join(', ')}
            {receipt.depends.length > 5 ? ` +${receipt.depends.length - 5}` : ''}
          </span>
        )}
        <span className="mono" style={{ marginLeft: 'auto', fontSize: '0.7rem', color: 'var(--text-dim)' }}>
          {message.ts} · {open ? 'Hide ▴' : 'Inspect ▾'}
        </span>
      </button>
      {open && (
        <div className="bc-receipt-body">
          <MathText text={receipt.rest || message.text} block />
        </div>
      )}
    </div>
  );
}

function ThreadDrawer({
  projectId,
  parent,
  allMessages,
  isHybrid,
  participating,
  intent,
  live,
  onClose,
  onPosted,
  nameOf,
}: {
  projectId: string;
  parent: any;
  allMessages: any[];
  isHybrid: boolean;
  participating: boolean;
  intent: string;
  live: boolean;
  onClose: () => void;
  onPosted: () => void;
  nameOf: (m: any) => string;
}) {
  const [remoteThread, setRemoteThread] = useState<any[] | null>(null);
  const [loading, setLoading] = useState(isHybrid);
  const [replyDraft, setReplyDraft] = useState('');
  const [sending, setSending] = useState(false);

  useEffect(() => {
    if (!isHybrid) {
      setRemoteThread(null);
      setLoading(false);
      return;
    }
    const ctrl = new AbortController();
    setLoading(true);
    fetch(`/api/project/research?id=${encodeURIComponent(projectId)}&thread=${parent.id}`, { signal: ctrl.signal })
      .then((r) => (r.ok ? r.json() : Promise.reject()))
      .then((rows) => {
        if (!ctrl.signal.aborted) {
          setRemoteThread(Array.isArray(rows) ? rows : []);
          setLoading(false);
        }
      })
      .catch(() => {
        if (!ctrl.signal.aborted) {
          setRemoteThread(null);
          setLoading(false);
        }
      });
    return () => ctrl.abort();
  }, [projectId, parent.id, isHybrid, allMessages.length]);

  const replies = useMemo(() => {
    if (remoteThread && remoteThread.length) {
      return remoteThread.filter((m) => m.id !== parent.id);
    }
    return allMessages.filter((m) => m.reply_to === parent.id);
  }, [remoteThread, allMessages, parent.id]);

  const sendReply = async () => {
    const text = replyDraft.trim();
    if (!text || sending) return;
    setSending(true);
    const target = parent.from && parent.from !== 'human' && parent.from !== 'orchestrator' ? parent.from : 'strategist';
    try {
      if (participating) {
        await institutionalAction(projectId, intent, { text, to: [target], reply_to: parent.id });
        toast.success(intent === 'direct' ? 'Direction sent in thread' : 'Reply posted in thread');
      } else {
        const res = await api.askBoard(projectId, text, { to: [target], reply_to: parent.id });
        toast.success(deliveryNotice(res));
      }
      setReplyDraft('');
      onPosted();
    } catch (e: any) {
      toast.error('Reply failed', { description: e.message });
    } finally {
      setSending(false);
    }
  };

  return (
    <motion.aside
      key={parent.id}
      className="bc-drawer"
      initial={{ opacity: 0, x: 18 }}
      animate={{ opacity: 1, x: 0 }}
      exit={{ opacity: 0, x: 18 }}
      transition={{ duration: 0.18, ease: [0.23, 1, 0.32, 1] }}
      aria-label="Thread drawer"
    >
      <header className="bc-head">
        <div>
          <div className="bc-head-title">Thread</div>
          <div className="bc-head-sub mono">
            M{parent.id} · {nameOf(parent)}
          </div>
        </div>
        <button type="button" className="btn-icon" style={{ width: '1.8rem', height: '1.8rem' }} aria-label="Close thread" onClick={onClose}>
          ×
        </button>
      </header>

      <div className="bc-drawer-parent">
        <div className="bc-msg-head">
          <span className="bc-msg-name">{nameOf(parent)}</span>
          <span className="bc-msg-ts">{parent.ts}</span>
        </div>
        <MathText text={parent.text || ''} block />
      </div>

      <div className="bc-drawer-stream">
        {loading ? (
          <ThreadDrawerSkeleton />
        ) : !replies.length ? (
          <p className="muted" style={{ fontSize: '0.8rem', margin: '0.5rem 0' }}>
            No replies in this thread yet. Reply below to continue this discussion.
          </p>
        ) : (
          replies.map((r: any) => (
            <div key={r.id} className="bc-drawer-reply">
              <div className="bc-msg-head">
                <span className="bc-msg-name" style={{ fontSize: '0.81rem' }}>
                  {r.from === 'human' ? 'You' : roleName(r.from)}
                </span>
                <span className="bc-msg-ts">M{r.id}</span>
                {r.ts && <span className="bc-msg-ts">{r.ts}</span>}
              </div>
              <MathText text={r.text || ''} block />
              {r.linkedWork?.map((w: any) => (
                <details key={w.id} className="research-thread">
                  <summary>
                    {w.number ? `#${w.number} · ` : ''}
                    {w.kind === 'connector' ? `${roleName('connector')} · Advisory` : `${w.seat} · ${w.state}`}
                    {w.report ? ` · Report M${w.report}` : ''}
                  </summary>
                  {w.text && <MathText text={w.text} block />}
                  {w.answer && <MathText text={w.answer} block />}
                </details>
              ))}
            </div>
          ))
        )}
      </div>

      <div className="bc-compose" style={{ padding: '0.55rem 0.7rem' }}>
        <div className="bc-compose-box">
          <textarea
            rows={2}
            value={replyDraft}
            disabled={sending}
            placeholder={live ? 'Reply in thread… (Enter to send)' : 'Queue thread reply for resume…'}
            onChange={(e) => setReplyDraft(e.currentTarget.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault();
                void sendReply();
              }
            }}
          />
          <div className="bc-compose-foot">
            <span style={{ fontSize: '0.7rem', color: 'var(--text-dim)' }}>Enter to reply</span>
            <button
              type="button"
              className="btn-pill primary"
              style={{ height: '1.75rem', fontSize: '0.76rem' }}
              disabled={!replyDraft.trim() || sending}
              onClick={() => void sendReply()}
            >
              {sending ? 'Sending…' : 'Reply'}
            </button>
          </div>
        </div>
      </div>
    </motion.aside>
  );
}

export function BoardView({ projectId, activity, mentions, onRefresh, project }: BoardViewProps) {
  const {
    channel, setChannel, target, setTarget, showEvents, setShowEvents,
    draft, setDraft, replyTo, setReplyTo, sending, setSending,
  } = useBoard();

  const feedEndRef = useRef<HTMLDivElement | null>(null);
  const inputRef = useRef<HTMLTextAreaElement | null>(null);

  const isHybrid = Boolean(project?.controls?.institution);
  const participating = Boolean(project?.controls?.institution?.human?.joined);
  const queued = activity?.queued_asks ?? [];
  const live = Boolean(activity?.can_ask_now);
  const askLabel = participating ? 'Post' : live ? 'Send' : 'Send on Continue';

  const rawMessages: any[] = activity?.messages ?? [];
  const flowHistory: any[] = activity?.flowHistory ?? [];
  const calls: any[] = activity?.calls ?? [];
  const pendingReplies: { id: number; role: string; started: number }[] = activity?.pending_replies ?? [];
  const agents: any[] = activity?.agents ?? [];

  const [historyLoaded, setHistoryLoaded] = useState(0);
  const [activeThreadId, setActiveThreadId] = useState<number | null>(null);
  const [threadProject, setThreadProject] = useState('');
  const [intent, setIntent] = useState<'contribute' | 'direct'>('contribute');

  useEffect(() => { setHistoryLoaded(0); setActiveThreadId(null); }, [projectId]);
  const newThread = threadProject === projectId && !replyTo;
  useEffect(() => { if (replyTo) setThreadProject(''); }, [replyTo]);

  // Combine loaded earlier history + newest 160 messages chronologically (oldest -> newest)
  const chronological = useMemo(() => {
    const recent = [...rawMessages].reverse();
    if (!historyLoaded || !flowHistory.length) return recent;
    const older = flowHistory.slice(-historyLoaded).map((m) => ({
      ...m,
      ts: m.at ? new Date(m.at * 1000).toTimeString().slice(0, 8) : '',
      color: avatarColor(m.from || 'agent'),
      context: m.context || {},
    }));
    return [...older, ...recent];
  }, [rawMessages, flowHistory, historyLoaded]);

  const targetOptions = useMemo(() => recipientOptions((project?.controls?.quick?.harness_mode === 'hybrid' ? HYBRID_TARGETS : QUICK_TARGETS).map(([handle, desc]) => ({ handle, label: roleName(handle), desc })), mentions), [mentions, project?.controls?.quick?.harness_mode]);
  const map = useAgentMap(project, (h) => h === 'human');

  const sender = (m: any) => {
    const address = m.context?.call;
    return address?.startsWith(m.from + '_') && targetOptions.some((t) => t.handle === address) ? address : m.from;
  };
  const assignmentName = (m: any) =>
    m.from === 'human' ? 'You' : roleName(sender(m), mentions?.find((t) => t.name === sender(m))?.strategy);

  // Build Hybrid-aware Colleagues list (real active roster + posters) vs Tight pipeline roles
  const activeRoles = useMemo(() => {
    const s = new Set<string>();
    for (const a of agents) {
      if (a.active?.length && !a.waiting) s.add(a.role);
      for (const act of a.active ?? []) {
        if (act.handle) s.add(act.handle);
      }
    }
    for (const p of pendingReplies) s.add(p.role);
    return s;
  }, [agents, pendingReplies]);

  const streamCounts = useMemo(() => {
    let main = 0, decisions = 0, human = 0, turns = calls.length;
    const byHandle: Record<string, number> = {};
    for (const m of chronological) {
      const turnLog = isTurnLogMessage(m);
      if (turnLog) {
        turns += 1;
      } else {
        main += 1;
      }
      if (isDecisionMessage(m)) decisions += 1;
      if (m.from === 'human' || (m.to || []).includes('human')) human += 1;
      const participants = new Set<string>([m.from, ...(m.to || [])]);
      for (const p of participants) byHandle[p] = (byHandle[p] || 0) + 1;
    }
    return { main, decisions, human, turns, byHandle };
  }, [chronological, calls.length]);

  const colleaguesRail = useMemo(() => {
    if (!isHybrid) {
      return targetOptions
        .filter((t) => t.kind === 'role' && t.handle !== 'orchestrator')
        .map((t) => ({ handle: t.handle, label: t.label, desc: t.desc }));
    }
    const seen = new Set<string>();
    const list: { handle: string; label: string; desc: string }[] = [];
    const add = (handle: string, desc = '') => {
      if (!handle || handle === 'human' || handle === 'all' || handle === 'board' || handle === 'orchestrator' || seen.has(handle)) return;
      seen.add(handle);
      list.push({ handle, label: roleName(handle), desc });
    };
    add('strategist', 'Lead Chair · coordinates the research programme');
    for (const seat of project?.controls?.institution?.colleagues ?? []) {
      add(seat.address, seat.question || seat.seat || '');
    }
    for (const fixed of ['methodologist', 'teacher', 'cartographer', 'connector']) {
      add(fixed);
    }
    // Include any researcher handle that has actually posted on the board
    for (const m of chronological) {
      if (m.from && m.from !== 'human' && m.from !== 'orchestrator') add(m.from);
    }
    return list;
  }, [isHybrid, targetOptions, project?.controls?.institution?.colleagues, chronological]);

  const visibleMessages = useMemo(() => {
    if (channel === 'turns') return [];
    return chronological.filter((m) => {
      if (channel === 'decisions') return isDecisionMessage(m);
      if (channel === 'human') return m.from === 'human' || (m.to || []).includes('human');
      if (channel === 'all') return showEvents ? true : !isTurnLogMessage(m);
      return m.from === channel || (m.to || []).includes(channel) || (m.to || []).includes('all');
    });
  }, [chronological, channel, showEvents]);

  // Unified chronological stream for #agent-turns (finished agent calls + system events + auto-summaries + verification receipts)
  const turnLogItems = useMemo(() => {
    if (channel !== 'turns') return [];
    const items: { key: string; kind: 'call' | 'msg'; ts: string; data: any }[] = [];
    for (const m of chronological) {
      if (isTurnLogMessage(m) || parseVerificationReceipt(m)) {
        items.push({ key: `m-${m.id}`, kind: 'msg', ts: m.ts || '', data: m });
      }
    }
    // calls arrive newest-first from server; show chronologically oldest -> newest
    for (let i = calls.length - 1; i >= 0; i--) {
      const c = calls[i];
      items.push({ key: `c-${c.call}-${i}`, kind: 'call', ts: c.ts || '', data: c });
    }
    return items;
  }, [channel, chronological, calls]);

  const activeThreadParent = useMemo(
    () => (activeThreadId != null ? chronological.find((m) => m.id === activeThreadId) ?? null : null),
    [activeThreadId, chronological],
  );

  // Reply counts from local reply_to + institution discussionLinks
  const replyCounts = useMemo(() => {
    const mapCnt: Record<number, number> = {};
    for (const m of chronological) {
      if (m.reply_to) mapCnt[m.reply_to] = (mapCnt[m.reply_to] || 0) + 1;
    }
    return mapCnt;
  }, [chronological]);

  // Jump to newest on channel open/change; glide smoothly on new arrivals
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
      if (visibleMessages.length || turnLogItems.length) jumpRef.current = false;
      const toEnd = () => { if (pinnedRef.current) stream.scrollTop = stream.scrollHeight; };
      toEnd();
      const frame = requestAnimationFrame(toEnd);
      const timers = [150, 500].map((ms) => setTimeout(toEnd, ms));
      return () => {
        cancelAnimationFrame(frame);
        timers.forEach(clearTimeout);
      };
    }
    if (stream.querySelector('.board-expand[aria-expanded="true"]')) return;
    feedEndRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' });
  }, [visibleMessages.length, turnLogItems.length, pendingReplies.length, queued.length, channel, showEvents]);

  const selectChannel = (ch: string) => {
    setChannel(ch);
    if (!['all', 'decisions', 'turns', 'human', 'orchestrator'].includes(ch)) {
      setTarget(ch);
    }
  };

  const handleReplyClick = (msg: any) => {
    const who = msg.from && msg.from !== 'human' && msg.from !== 'orchestrator' ? sender(msg) : target;
    setTarget(who);
    setReplyTo({ id: msg.id, from: sender(msg) });
    requestAnimationFrame(() => inputRef.current?.focus());
  };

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
        setDraft('');
        setReplyTo(null);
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
      toast.error(mode === 'ask' ? 'Send failed' : 'Post failed', { description: e.message });
    } finally {
      setSending('none');
    }
  };

  const channelTitle =
    channel === 'all'
      ? '# research-board'
      : channel === 'decisions'
        ? '# decisions'
        : channel === 'turns'
          ? '# agent-turns'
          : channel === 'human'
            ? '@ mentions & you'
            : `${roleName(channel)} (@${publicHandle(channel)})`;

  const channelDesc =
    channel === 'all'
      ? 'Findings, colleague discussions, and guidance (turn completions live in #agent-turns)'
      : channel === 'decisions'
        ? 'Director decision requests, escalations, and open questions'
        : channel === 'turns'
          ? 'Completed agent turns, verification receipts, and system events — nothing lost when an agent finishes'
          : channel === 'human'
            ? 'Direct dialogue between you and the research team'
            : `Direct channel with ${roleName(channel)}`;

  const remainingHistory = Math.max(0, flowHistory.length - historyLoaded);

  return (
    <div className="bc-wrap">
      {/* Left Sidebar: Slack-Style Streams + Colleagues */}
      <aside className="bc-rail" aria-label="Board channels">
        <div>
          <div className="bc-cap">Streams</div>
          <button type="button" className={`bc-item${channel === 'all' ? ' on' : ''}`} onClick={() => selectChannel('all')}>
            <span className="mono" style={{ opacity: 0.65 }}>#</span>
            <span className="bc-item-txt">research-board</span>
            <span className="bc-cnt">{streamCounts.main}</span>
          </button>
          <button type="button" className={`bc-item${channel === 'decisions' ? ' on' : ''}`} onClick={() => selectChannel('decisions')}>
            <span className="mono" style={{ color: 'var(--warn)' }}>!</span>
            <span className="bc-item-txt">decisions</span>
            {streamCounts.decisions > 0 ? <span className="bc-badge-warn">{streamCounts.decisions}</span> : <span className="bc-cnt">0</span>}
          </button>
          <button type="button" className={`bc-item${channel === 'turns' ? ' on' : ''}`} onClick={() => selectChannel('turns')} title="Finished agent turns, auto-summaries, and system events">
            <span className="mono" style={{ color: 'var(--teal)' }}>#</span>
            <span className="bc-item-txt">agent-turns</span>
            <span className="bc-cnt">{streamCounts.turns}</span>
          </button>
          <button type="button" className={`bc-item${channel === 'human' ? ' on' : ''}`} onClick={() => selectChannel('human')}>
            <span className="mono" style={{ color: 'var(--ok)' }}>@</span>
            <span className="bc-item-txt">mentions & you</span>
            <span className="bc-cnt">{streamCounts.human}</span>
          </button>
        </div>

        <div style={{ flex: 1, minHeight: 0, display: 'flex', flexDirection: 'column' }}>
          <div className="bc-cap">{isHybrid ? `Colleagues (${colleaguesRail.length})` : 'Roles'}</div>
          <div style={{ flex: 1, overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: '0.12rem' }}>
            {colleaguesRail.map((c) => {
              const isOnline = activeRoles.has(c.handle);
              const cnt = streamCounts.byHandle[c.handle] || 0;
              return (
                <button
                  key={c.handle}
                  type="button"
                  className={`bc-item${channel === c.handle ? ' on' : ''}`}
                  onClick={() => selectChannel(c.handle)}
                  title={c.desc || `@${publicHandle(c.handle)}`}
                >
                  <span className="bc-av sm" style={{ background: avatarColor(c.handle) }}>
                    {initialsOf(c.label)}
                    {isOnline && <span className="bc-live-dot" />}
                  </span>
                  <span className="bc-item-txt">{c.label}</span>
                  {cnt > 0 && <span className="bc-cnt">{cnt}</span>}
                </button>
              );
            })}
          </div>
        </div>
      </aside>

      {/* Center Grouped Chat Stream */}
      <section className="bc-main">
        <header className="bc-head">
          <div style={{ minWidth: 0 }}>
            <div className="bc-head-title">{channelTitle}</div>
            <div className="bc-head-sub">{channelDesc}</div>
          </div>
          {channel === 'all' && (
            <button
              type="button"
              className={`btn-pill${showEvents ? ' accent' : ''}`}
              style={{ height: '1.85rem', fontSize: '0.76rem' }}
              aria-pressed={showEvents}
              onClick={() => setShowEvents(!showEvents)}
              title="Inline turn events live in #agent-turns by default"
            >
              {showEvents ? 'Turn events: inline' : 'Turn events: #agent-turns'}
            </button>
          )}
        </header>

        <div
          className="bc-stream selectable"
          onScroll={(e) => {
            const s = e.currentTarget;
            pinnedRef.current = s.scrollHeight - s.scrollTop - s.clientHeight < 48;
          }}
        >
          {channel !== 'turns' && remainingHistory > 0 && (
            <button
              type="button"
              className="btn-pill bc-earlier"
              style={{ height: '1.8rem', fontSize: '0.76rem' }}
              onClick={() => setHistoryLoaded((n) => n + 120)}
            >
              Load earlier messages ({remainingHistory} archived)
            </button>
          )}

          {channel === 'turns' ? (
            !turnLogItems.length ? (
              <div className="board-empty">
                <p className="muted" style={{ margin: 0 }}>
                  Finished agent turns, verification receipts, and system events appear here automatically.
                </p>
              </div>
            ) : (
              turnLogItems.map((item) => {
                if (item.kind === 'msg') {
                  const m = item.data;
                  const receipt = parseVerificationReceipt(m);
                  if (receipt) return <CompactReceipt key={item.key} message={m} receipt={receipt} />;
                  if (m.type === 'event') {
                    return (
                      <div key={item.key} className="bc-sys-pill">
                        <span>•</span>
                        <span>{m.text}</span>
                        <span className="mono" style={{ opacity: 0.7 }}>{m.ts}</span>
                      </div>
                    );
                  }
                  const name = assignmentName(m);
                  return (
                    <div key={item.key} className="bc-turn-row">
                      <span className="bc-av sm" style={{ background: avatarColor(m.from, m.color) }}>
                        {initialsOf(name)}
                      </span>
                      <div style={{ minWidth: 0 }}>
                        <div className="bc-msg-head">
                          <span className="bc-msg-name">{name}</span>
                          <span className="badge">turn summary</span>
                          <span className="bc-msg-ts">{m.ts}</span>
                        </div>
                        <BoardMessage key={[projectId, m.id, m.ts].join(':')} projectId={projectId} message={m} />
                      </div>
                    </div>
                  );
                }
                const c = item.data;
                const name = roleName(c.role || (c.author || '').replace(/^@/, ''));
                return (
                  <div key={item.key} className="bc-turn-row">
                    <span className="bc-av sm" style={{ background: avatarColor(c.role || c.author, c.color) }}>
                      {initialsOf(name)}
                    </span>
                    <div style={{ minWidth: 0 }}>
                      <div className="bc-msg-head">
                        <span className="bc-msg-name">{name}</span>
                        <span className={`badge ${c.ok ? 'ok' : 'bad'}`}>
                          <i />
                          {c.ok ? 'finished' : 'failed'}
                        </span>
                        <span className="mono" style={{ fontSize: '0.73rem', color: 'var(--text-secondary)' }}>
                          {c.assignmentLabel ? [c.assignmentLabel, c.task].filter(Boolean).join(' · ') : c.call}
                        </span>
                        <span className="bc-msg-ts" style={{ marginLeft: 'auto' }}>
                          {c.model || 'default'} · {c.seconds}s · {c.ts}
                        </span>
                      </div>
                      {c.artifacts?.length > 0 && (
                        <div className="bc-turn-arts">
                          {c.artifacts.slice(0, 6).map((addr: string) => (
                            <CopyPill key={addr} value={addr} />
                          ))}
                        </div>
                      )}
                    </div>
                  </div>
                );
              })
            )
          ) : !visibleMessages.length && !pendingReplies.length && !queued.length ? (
            <div className="board-empty">
              <p className="muted" style={{ margin: 0 }}>
                No messages in {channelTitle} yet. Write below to message the team or open a new discussion thread.
              </p>
            </div>
          ) : (
            visibleMessages.map((m, idx) => {
              if (m.type === 'event') {
                return (
                  <div key={m.id} className="bc-sys-pill">
                    <span>•</span>
                    <span>{m.text}</span>
                    <span className="mono" style={{ opacity: 0.7 }}>{m.ts}</span>
                  </div>
                );
              }
              const receipt = parseVerificationReceipt(m);
              if (receipt) {
                return <CompactReceipt key={m.id} message={m} receipt={receipt} />;
              }

              const isHuman = m.from === 'human';
              const isDecision = isDecisionMessage(m);
              const name = assignmentName(m);
              const prev = visibleMessages[idx - 1];
              const grouped = Boolean(
                prev &&
                  prev.from === m.from &&
                  prev.type !== 'event' &&
                  !parseVerificationReceipt(prev) &&
                  !isDecision &&
                  !m.reply_to,
              );
              const links = project?.controls?.institution?.discussionLinks?.[m.id] ?? [];
              const threadCount = replyCounts[m.id] || 0;
              const hasThread = Boolean(
                threadCount > 0 || links.length > 0 || (isHybrid && (m.reply_to || m.type === 'question' || m.context?.thread)),
              );
              const runningLinks = links.filter((l: any) => l.state === 'running').length;

              return (
                <article key={m.id} className={`bc-msg${isHuman ? ' me' : ''}${isDecision ? ' decision' : ''}`}>
                  <div className="bc-hover-bar">
                    <button type="button" className="bc-mini-btn" onClick={() => setActiveThreadId(m.id)}>
                      💬 Thread
                    </button>
                    {(!isHuman || m.context?.thread) && (
                      <button type="button" className="bc-mini-btn" onClick={() => handleReplyClick(m)}>
                        ↩ Reply
                      </button>
                    )}
                    {!isHuman && (
                      <button
                        type="button"
                        className="bc-mini-btn"
                        onClick={() => {
                          setDraft(`${draft}${draft && !draft.endsWith(' ') ? ' ' : ''}@${publicHandle(sender(m))} `);
                          inputRef.current?.focus();
                        }}
                      >
                        @Mention
                      </button>
                    )}
                  </div>

                  {grouped ? (
                    <span className="bc-gutter-ts">{m.ts?.slice(0, 5)}</span>
                  ) : (
                    <span
                      className={`bc-av${isHuman ? ' human' : ''}`}
                      style={!isHuman ? { background: avatarColor(m.from, m.color) } : undefined}
                      title={isHuman ? 'You' : '@' + publicHandle(sender(m))}
                    >
                      {isHuman ? 'Y' : initialsOf(name)}
                    </span>
                  )}

                  <div style={{ minWidth: 0 }}>
                    {!grouped && (
                      <div className="bc-msg-head">
                        <span className="bc-msg-name" title={isHuman ? 'You' : '@' + publicHandle(sender(m))}>
                          {name}
                        </span>
                        {m.to?.length > 0 && !m.to.includes('all') && !m.to.includes('board') && (
                          <span className="bc-msg-to">→ {m.to.map((x: string) => roleName(x)).join(', ')}</span>
                        )}
                        {m.context?.director && <span className="badge accent">director</span>}
                        {m.context?.decision && <span className="badge warn">decision needed</span>}
                        {m.type === 'escalation' && <span className="badge bad">escalation</span>}
                        {m.type === 'question' && <span className="badge accent">question</span>}
                        {m.reply_to && <span className="bc-msg-ts">re M{m.reply_to}</span>}
                        <span className="bc-msg-ts">{m.ts}</span>
                      </div>
                    )}

                    {m.text ? (
                      <BoardMessage key={[projectId, m.id, m.ts].join(':')} projectId={projectId} message={m} />
                    ) : null}

                    {hasThread && (
                      <div>
                        <button type="button" className="bc-thread-btn" onClick={() => setActiveThreadId(m.id)}>
                          <strong>
                            {threadCount > 0
                              ? `${threadCount} ${threadCount === 1 ? 'reply' : 'replies'}`
                              : `Discussion · M${m.id}`}
                          </strong>
                          {links.length > 0 && (
                            <span className="badge accent">
                              {links.length} linked {runningLinks > 0 ? `· ${runningLinks} running` : ''}
                            </span>
                          )}
                          <span style={{ opacity: 0.7 }}>→</span>
                        </button>
                      </div>
                    )}
                  </div>
                </article>
              );
            })
          )}

          {pendingReplies.map((p) => (
            <div key={`pending-${p.id}-${p.role}`} className="bc-msg pending">
              <span className="spin" style={{ width: '0.85rem', height: '0.85rem', margin: '0.45rem auto' }} />
              <div className="bc-msg-head" style={{ alignItems: 'center' }}>
                <span className="bc-msg-name">{roleName(p.role)}</span>
                <span className="muted">is thinking and replying to M{p.id}…</span>
              </div>
            </div>
          ))}

          <QueuedAsks items={queued} projectId={projectId} channel={channel} refresh={onRefresh} />
          <div ref={feedEndRef} />
        </div>

        {/* Unified Chat Composer */}
        <div className="bc-compose">
          <div className="bc-compose-top">
            <div className="board-to-lbl" style={{ flex: '1 1 16rem' }}>
              <span className="dim">To</span>
              <RecipientPicker options={targetOptions} value={target} onChange={setTarget} map={map} />
            </div>
            {isHybrid && !replyTo && (
              <button
                type="button"
                className="btn-pill"
                style={{ height: '1.85rem', fontSize: '0.76rem' }}
                aria-pressed={newThread}
                disabled={sending !== 'none'}
                onClick={() => {
                  setThreadProject(newThread ? '' : projectId);
                  inputRef.current?.focus();
                }}
              >
                {newThread ? 'Cancel thread' : '+ New thread'}
              </button>
            )}
            {replyTo && (
              <span className="badge accent">
                Replying to M{replyTo.id} ({roleName(replyTo.from)})
                <button
                  type="button"
                  className="btn-link"
                  style={{ marginLeft: '0.35rem' }}
                  onClick={() => setReplyTo(null)}
                >
                  ×
                </button>
              </span>
            )}
          </div>

          <div className="bc-compose-box">
            <textarea
              ref={inputRef}
              rows={2}
              value={draft}
              aria-label={newThread ? 'New thread' : `Message @${publicHandle(target)}`}
              disabled={sending !== 'none'}
              placeholder={
                newThread
                  ? 'Start a discussion thread. Add @mentions to invite colleagues… (Enter to post)'
                  : `Message @${publicHandle(target)}… (Enter to send, Shift+Enter for newline)`
              }
              onChange={(e) => setDraft(e.currentTarget.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey) {
                  e.preventDefault();
                  void sendMessage('ask');
                }
              }}
            />
            <div className="bc-compose-foot">
              <div className="bc-compose-tools">
                {participating && (
                  <button
                    type="button"
                    className={`btn-pill${intent === 'direct' ? ' accent' : ''}`}
                    style={{ height: '1.7rem', fontSize: '0.74rem' }}
                    onClick={() => setIntent((v) => (v === 'contribute' ? 'direct' : 'contribute'))}
                    title="Toggle between peer researcher contribution and Director guidance"
                  >
                    {intent === 'direct' ? '★ Directing as Director' : 'Role: Contributor'}
                  </button>
                )}
                {!newThread && (
                  <button
                    type="button"
                    className="btn-pill"
                    style={{ height: '1.7rem', fontSize: '0.74rem' }}
                    disabled={!draft.trim() || sending !== 'none' || /^\/(interview|pollinate|seminar|conference)\b/i.test(draft)}
                    onClick={() => void sendMessage('queue')}
                    title="Save guidance for the agent's next turn without waking it now"
                  >
                    {sending === 'queue' ? 'Saving…' : 'Queue brief'}
                  </button>
                )}
              </div>
              <button
                type="button"
                className="btn-pill primary"
                style={{ height: '1.85rem', fontSize: '0.78rem' }}
                disabled={!draft.trim() || sending !== 'none'}
                onClick={() => void sendMessage('ask')}
              >
                {sending === 'ask' ? 'Sending…' : newThread ? 'Open thread ↵' : `${askLabel} ↵`}
              </button>
            </div>
          </div>
        </div>
      </section>

      {/* Right Slide-Over Thread Drawer */}
      <AnimatePresence initial={false}>
        {activeThreadParent && (
          <ThreadDrawer
            projectId={projectId}
            parent={activeThreadParent}
            allMessages={chronological}
            isHybrid={isHybrid}
            participating={participating}
            intent={intent}
            live={live}
            onClose={() => setActiveThreadId(null)}
            onPosted={onRefresh}
            nameOf={assignmentName}
          />
        )}
      </AnimatePresence>
    </div>
  );
}
