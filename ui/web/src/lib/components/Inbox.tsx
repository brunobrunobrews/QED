import { useState, type MouseEvent } from 'react';
import { AnimatePresence, motion, type HTMLMotionProps } from 'motion/react';
import { useBoard } from '../../Workspace';
import { roleName } from '../roles';
import { useSkin } from '../skin';
import { MathText } from './MathText';
import './inbox.css';

type Target = 'routes' | 'proof' | 'board' | 'activity';
const TARGETS: Record<string, Target> = { Strategies: 'routes', Progress: 'proof', Board: 'board' };

interface InboxProps {
  projectId: string;
  items: any[];
  open: boolean;
  setOpen: (open: boolean) => void;
  replies: Record<number, string>;
  setReply: (id: number, text: string) => void;
  send: (id: number, recipient: string) => void;
  go: (view: Target) => void;
  pop: Pick<HTMLMotionProps<'div'>, 'initial' | 'animate' | 'exit' | 'transition'>;
}

function Detail({ text }: { text: string }) {
  const [full, setFull] = useState(false);
  const long = text.length > 240 || text.split('\n').length > 4;
  return (
    <>
      <div className={`idetail${long && !full ? ' clamp' : ''}`}><MathText text={text} block /></div>
      {long ? (
        <button type="button" className="ib-link" aria-expanded={full} onClick={() => setFull(!full)}>
          {full ? 'Show less' : 'Show more'}
        </button>
      ) : null}
    </>
  );
}

/** What needs the user, apart from what the agents only report. Mount with the project as key. */
export function Inbox({ projectId, items, open, setOpen, replies, setReply, send, go, pop }: InboxProps) {
  const skin = useSkin();
  const { setChannel } = useBoard();
  const key = 'qed.inbox.dismissed:' + projectId;
  const [dismissed, setDismissed] = useState<string[]>(() => JSON.parse(localStorage.getItem(key) || '[]'));
  const [tab, setTab] = useState<'needs' | 'notices'>('needs');
  const shown = items.filter((it) => !dismissed.includes(it.id));
  const needs = shown.filter((it) => it.kind !== 'notice');
  const notices = shown.filter((it) => it.kind === 'notice');
  const count = needs.length || notices.length;
  const activeTab = tab === 'notices' && notices.length ? 'notices' : needs.length ? 'needs' : notices.length ? 'notices' : 'needs';

  const dismiss = (e: MouseEvent, ids: string[]) => {
    e.stopPropagation(); // The clicked card is gone by the time the shell looks for a click outside the inbox.
    // Only messages still in the inbox are remembered, so the list cannot grow forever.
    const next = items.map((it) => it.id).filter((id) => dismissed.includes(id) || ids.includes(id));
    localStorage.setItem(key, JSON.stringify(next));
    setDismissed(next);
  };

  const card = (it: any) => (
    <div key={it.id} className={`icard ${it.severity}`}>
      <div className="ititle">{it.title}</div>
      <Detail text={it.detail} />
      {it.kind === 'question' ? (
        <div className="ireply">
          <input
            aria-label={`Reply to ${skin.text(roleName(it.from))}`}
            placeholder={`Reply to ${skin.text(roleName(it.from))}…`}
            value={replies[it.msg_id] || ''}
            onChange={(e) => setReply(it.msg_id, e.currentTarget.value)}
            onKeyDown={(e) => e.key === 'Enter' && send(it.msg_id, it.from)}
          />
          <button type="button" className="btn-pill accent" onClick={() => send(it.msg_id, it.from)}>Send</button>
        </div>
      ) : null}
      <div className="ib-acts">
        <button
          type="button"
          className="ib-link"
          onClick={() => {
            const view = TARGETS[it.target_view] ?? 'activity';
            if (view === 'board') setChannel('human');
            setOpen(false);
            go(view);
          }}
        >
          {it.target_view === 'Board' ? 'Open on Board' : 'Inspect'}
        </button>
        {it.msg_id ? <button type="button" className="ib-link" onClick={(e) => dismiss(e, [it.id])}>Dismiss</button> : null}
      </div>
    </div>
  );

  return (
    <div className="inbox-anchor">
      <button
        type="button"
        className={`btn-pill${needs.length ? ' warn' : ''}`}
        aria-expanded={open}
        onClick={() => setOpen(!open)}
        title={`${needs.length} need you · ${notices.length} notices`}
      >
        <span>Attention</span>
        {count ? <span className={`cnt${needs.length ? '' : ' quiet'}`}>{count}</span> : null}
      </button>
      <AnimatePresence>
        {open ? (
          <motion.div
            key="inbox-pop"
            className="inbox-pop card"
            initial={{ opacity: 0, x: 18 }}
            animate={{ opacity: 1, x: 0 }}
            exit={{ opacity: 0, x: 18 }}
            transition={{ duration: 0.2, ease: [0.23, 1, 0.32, 1] }}
          >
            <div className="inbox-drawer-head">
              <strong style={{ fontSize: '0.9rem' }}>Attention</strong>
              <button type="button" className="btn-icon" style={{ width: '1.75rem', height: '1.75rem' }} aria-label="Close attention" onClick={() => setOpen(false)}>
                ×
              </button>
            </div>
            <div className="inbox-tabs">
              <button type="button" className={activeTab === 'needs' ? 'on' : undefined} onClick={() => setTab('needs')}>
                Needs you ({needs.length})
              </button>
              <button type="button" className={activeTab === 'notices' ? 'on' : undefined} onClick={() => setTab('notices')}>
                Notices ({notices.length})
              </button>
            </div>
            <div className="inbox-scroll">
              {activeTab === 'needs' ? (
                needs.length ? needs.map(card) : <div className="ip-empty">Nothing is waiting for you.</div>
              ) : notices.length ? (
                <>
                  <div className="ip-head ib-row" style={{ marginTop: 0 }}>
                    <span>Notices ({notices.length})</span>
                    <button type="button" className="ib-link" onClick={(e) => dismiss(e, notices.map((it) => it.id))}>Dismiss all</button>
                  </div>
                  {notices.map(card)}
                </>
              ) : (
                <div className="ip-empty">No unread notices.</div>
              )}
            </div>
          </motion.div>
        ) : null}
      </AnimatePresence>
    </div>
  );
}
