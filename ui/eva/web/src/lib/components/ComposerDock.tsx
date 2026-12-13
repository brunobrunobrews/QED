import { forwardRef, useEffect, useImperativeHandle, useRef, useState } from 'react';
import { AnimatePresence, motion } from 'motion/react';
import { toast } from 'sonner';
import { MathText } from './MathText';
import { ModelWheel } from './ModelWheel';
import { useSlidingPill } from '../useSlidingPill';
import { api } from '../api';
import { magiDisplayText, magiRoleLabel } from '../magi';
import { EvaAlertFlash, type AlertFlashVariant } from '../eva/AlertFlash';

export interface ComposerDockHandle {
  focusWith: (prefix: string) => void;
}

interface ComposerDockProps {
  mode: 'new' | 'project';
  project: any;
  defaultsQuick: any;
  draftText: string;
  onDraftChange: (v: string) => void;
  onCreated: (id: string) => void;
  onRefresh: () => void;
  onOpenSettings: () => void;
  onTriggerAlert?: (opts: { variant: AlertFlashVariant; word?: string; jp?: string; tag?: string; speed?: number; rate?: number; duration?: number }) => void;
}

const POP_MOTION = {
  initial: { opacity: 0, y: 6, scale: 0.97 },
  animate: { opacity: 1, y: 0, scale: 1 },
  exit: { opacity: 0, y: 4, scale: 0.97 },
  transition: { duration: 0.16, ease: [0.22, 1, 0.36, 1] as const },
};

function fmtTok(n: number): string {
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(2)}M`;
  if (n >= 1_000) return n < 100_000 ? `${(n / 1_000).toFixed(1)}k` : `${Math.round(n / 1_000)}k`;
  return String(n);
}

export const ComposerDock = forwardRef<ComposerDockHandle, ComposerDockProps>(function ComposerDock(
  { mode, project, defaultsQuick, draftText, onDraftChange, onCreated, onRefresh, onOpenSettings, onTriggerAlert },
  ref,
) {
  const [newTheorem, setNewTheorem] = useState('');
  const [newBrief, setNewBrief] = useState('');
  const [showBriefBox, setShowBriefBox] = useState(false);
  const [openPop, setOpenPop] = useState<'none' | 'models' | 'branches' | 'context' | 'stop'>('none');
  const [previewFocused, setPreviewFocused] = useState(false);
  const [mentionItems, setMentionItems] = useState<{ name: string; desc: string }[]>([]);
  const [mentionSel, setMentionSel] = useState(0);
  const [sending, setSending] = useState(false);
  const [newCfg, setNewCfg] = useState<any>(null);

  const taRef = useRef<HTMLTextAreaElement | null>(null);
  const mentionStartRef = useRef(-1);

  const quick = mode === 'project' ? project?.controls?.quick : defaultsQuick;
  const running = mode === 'project' && !!project?.meta?.running;
  const started = mode === 'project' && !!project?.meta?.started;
  const hasMap = mode === 'project' && !!project?.meta?.has_map;
  const mentions = project?.controls?.mentions ?? [];
  const ctx = project?.telemetry?.context ?? { items: [], count: 0 };
  const usage = project?.telemetry?.usage ?? { has_data: false };
  const quota = project?.telemetry?.quota ?? null;
  const quotaExhausted =
    mode === 'project' &&
    (!!quota?.waiting ||
      project?.meta?.status === 'Usage limit' ||
      project?.meta?.status === 'Waiting for quota');

  const activeInput = mode === 'new' ? newTheorem : draftText;
  const hasTex = /\$|\\[a-zA-Z]|\\\(|\\\[/.test(activeInput);

  const hitlRef = useSlidingPill(quick?.hitl_mode);
  const harnessRef = useSlidingPill(quick?.harness_mode);

  useImperativeHandle(ref, () => ({
    focusWith(prefix: string) {
      onDraftChange(prefix);
      requestAnimationFrame(() => {
        taRef.current?.focus();
        if (taRef.current) {
          taRef.current.setSelectionRange(prefix.length, prefix.length);
        }
      });
    },
  }));

  useEffect(() => {
    const onDocClick = (e: MouseEvent) => {
      if (!(e.target as HTMLElement)?.closest('.pop-anchor')) setOpenPop('none');
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpenPop('none');
    };
    window.addEventListener('click', onDocClick);
    window.addEventListener('keydown', onKey);
    return () => {
      window.removeEventListener('click', onDocClick);
      window.removeEventListener('keydown', onKey);
    };
  }, []);

  const checkMention = (el: HTMLTextAreaElement) => {
    const before = el.value.slice(0, el.selectionStart);
    const m = before.match(/(^|[^\w@])@(\w*)$/);
    if (!m) {
      setMentionItems([]);
      mentionStartRef.current = -1;
      return;
    }
    mentionStartRef.current = el.selectionStart - m[2].length;
    const q = m[2].toLowerCase();
    setMentionItems(mentions.filter((h: any) => h.name.startsWith(q) || h.name.includes('_' + q)));
    setMentionSel(0);
  };

  const applyMention = (idx: number) => {
    const el = taRef.current;
    const item = mentionItems[idx];
    const start = mentionStartRef.current;
    if (!el || !item || start < 0) return;
    const v = el.value;
    const caret = el.selectionStart;
    const nextVal = v.slice(0, start) + item.name + ' ' + v.slice(caret);
    const nextPos = start + item.name.length + 1;
    onDraftChange(nextVal);
    setMentionItems([]);
    mentionStartRef.current = -1;
    requestAnimationFrame(() => {
      el.focus();
      el.setSelectionRange(nextPos, nextPos);
    });
  };

  const submit = async () => {
    if (sending) return;
    setSending(true);
    try {
      if (mode === 'new') {
        if (!newTheorem.trim()) {
          toast.warning('Write the theorem first');
          return;
        }
        const res = await api.createProject(newTheorem, newBrief, newCfg || undefined);
        setNewTheorem('');
        setNewBrief('');
        setShowBriefBox(false);
        toast.success('Project created', { description: 'Press Start when ready.' });
        onCreated(res.id);
      } else if (project) {
        const text = draftText.trim();
        if (!text) return;
        if (!started && !hasMap && !text.startsWith('@')) {
          const res = await api.updateGuidance(project.meta.id, { brief: text });
          toast.success(res.changed?.length ? 'Brief saved' : 'Nothing changed');
        } else {
          const res = await api.postBoard(project.meta.id, text);
          onDraftChange('');
          if (res.mode === 'board') {
            toast.success('Posted to board', {
              description: res.to?.map((t: string) => `@${t}`).join(' ') || undefined,
            });
          } else {
            toast.success('Guidance added', { description: 'Provers read it at their next call.' });
          }
        }
        onRefresh();
      }
    } catch (e: any) {
      toast.error('Could not send', { description: e.message });
    } finally {
      setSending(false);
    }
  };

  const onKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (mentionItems.length > 0) {
      if (e.key === 'Tab' || e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault();
        const dir = e.key === 'ArrowUp' || (e.key === 'Tab' && e.shiftKey) ? -1 : 1;
        setMentionSel((s) => (s + dir + mentionItems.length) % mentionItems.length);
        return;
      }
      if (e.key === 'Enter' && !e.ctrlKey && !e.metaKey) {
        e.preventDefault();
        applyMention(mentionSel);
        return;
      }
      if (e.key === 'Escape') {
        e.preventDefault();
        setMentionItems([]);
        return;
      }
    }
    if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
      e.preventDefault();
      submit();
    }
  };

  const pickQuick = async (patch: Record<string, any>) => {
    try {
      if (mode === 'project' && project) {
        await api.updateConfig(project.meta.id, { quick: patch });
        onRefresh();
      } else {
        const res = await api.putDefaults({ quick: patch });
        setNewCfg(res.config);
        onRefresh();
      }
    } catch (e: any) {
      toast.error('Model not changed', { description: e.message });
    }
  };

  const uploadFiles = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const inp = e.currentTarget;
    if (!project || !inp.files?.length) return;
    try {
      const res = await api.uploadAttachments(project.meta.id, inp.files);
      toast.success('Attached files', { description: res.saved.join(', ') });
      onRefresh();
    } catch (err: any) {
      toast.error('Upload failed', { description: err.message });
    }
    inp.value = '';
  };

  const startRun = async () => {
    if (!project) return;
    try {
      await api.start(project.meta.id);
      toast.success(started ? 'Continuing run' : 'Run started', { description: 'Agents are working.' });
      onRefresh();
    } catch (e: any) {
      toast.error('Could not start', { description: e.message });
    }
  };

  const stopRun = async () => {
    if (!project) return;
    setOpenPop('none');
    try {
      await api.stop(project.meta.id);
      onTriggerAlert?.({
        variant: 'emergency',
        word: 'EMERGENCY',
        jp: '緊急停止',
        speed: 0.55,
        rate: 2.4,
        duration: 2000,
      });
      toast('Run stopped', { description: 'Finished work is kept; Continue picks up from here.' });
      onRefresh();
    } catch (e: any) {
      toast.error('Could not stop', { description: e.message });
    }
  };

  return (
    <div className="dock" data-transmitting={sending}>
      <div className="dock-inner">
        <AnimatePresence>
          {previewFocused && hasTex && !mentionItems.length ? (
            <motion.div key="tex-pop" className="tex-pop" {...POP_MOTION}>
              <div className="pop-cap">LaTeX Preview</div>
              <MathText text={activeInput} block />
            </motion.div>
          ) : null}
        </AnimatePresence>

        <AnimatePresence>
          {mentionItems.length > 0 ? (
            <motion.div key="mention-pop" className="mention-pop" {...POP_MOTION}>
              {mentionItems.map((it, i) => (
                <button
                  key={it.name}
                  type="button"
                  className={i === mentionSel ? 'on' : undefined}
                  onMouseDown={(e) => {
                    e.preventDefault();
                    applyMention(i);
                  }}
                >
                  <span className="m-name">
                    @{it.name}
                    {it.name.startsWith('strategist') ? ` · ${magiRoleLabel(it.name, it.name)}` : ''}
                  </span>
                  <span className="m-desc">{magiDisplayText(it.desc)}</span>
                </button>
              ))}
            </motion.div>
          ) : null}
        </AnimatePresence>

        {mode === 'project' && project?.meta?.statement ? (
          <div className="thm-strip">
            <span className="thm-lbl">Theorem</span>
            <div className="thm-body">
              <MathText text={project.meta.statement} />
            </div>
          </div>
        ) : null}

        <div className="input-pill">
          {mode === 'new' ? (
            <textarea
              ref={taRef}
              value={newTheorem}
              rows={2}
              placeholder="State a theorem — plain text or LaTeX… (Ctrl+Enter to create)"
              onChange={(e) => setNewTheorem(e.currentTarget.value)}
              onFocus={() => setPreviewFocused(true)}
              onBlur={() => setTimeout(() => setPreviewFocused(false), 140)}
              onKeyDown={onKeyDown}
            />
          ) : (
            <textarea
              ref={taRef}
              value={draftText}
              rows={2}
              placeholder={
                hasMap
                  ? 'Type @ to message an agent or MAGI unit, or write guidance for all provers… (Ctrl+Enter)'
                  : 'Brief for MAGI-01 (routes to try or avoid, or rules for verifiers)… (Ctrl+Enter)'
              }
              onChange={(e) => {
                onDraftChange(e.currentTarget.value);
                checkMention(e.currentTarget);
              }}
              onFocus={() => setPreviewFocused(true)}
              onBlur={() =>
                setTimeout(() => {
                  setPreviewFocused(false);
                  setMentionItems([]);
                }, 140)
              }
              onKeyDown={onKeyDown}
            />
          )}

          <div className="inp-actions">
            {mode === 'new' ? (
              <button
                type="button"
                className={`btn-pill${showBriefBox ? ' accent' : ''}`}
                onClick={() => setShowBriefBox((v) => !v)}
              >
                {showBriefBox ? 'Hide brief' : '+ Brief'}
              </button>
            ) : !hasMap ? (
              <label className="btn-icon" title="Attach papers or notes for MAGI-01">
                <svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
                  <path d="M21.44 11.05l-9.19 9.19a6 6 0 0 1-8.49-8.49l9.19-9.19a4 4 0 0 1 5.66 5.66l-9.2 9.19a2 2 0 0 1-2.83-2.83l8.49-8.48" />
                </svg>
                <input type="file" multiple hidden onChange={uploadFiles} />
              </label>
            ) : null}
            <button type="button" className="send-btn" aria-busy={sending} disabled={sending} onClick={submit} title="Send (Ctrl+Enter)">
              <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round">
                <path d="M12 19V5M5 12l7-7 7 7" />
              </svg>
            </button>
          </div>
        </div>

        {mode === 'new' && showBriefBox ? (
          <textarea
            className="brief-extra"
            value={newBrief}
            onChange={(e) => setNewBrief(e.currentTarget.value)}
            rows={2}
            placeholder="Optional MAGI-01 brief: approaches to try or avoid, verifier rules…"
          />
        ) : null}

        <div className="chips-bar">
          {quick ? (
            <>
              <div className="pop-anchor">
                <button
                  type="button"
                  className="btn-pill"
                  disabled={running}
                  onClick={() => setOpenPop((p) => (p === 'models' ? 'none' : 'models'))}
                  title="Configure model & thinking effort per role"
                >
                  <span>{quick.summary || 'Models'}</span>
                </button>
                <AnimatePresence>
                  {openPop === 'models' ? (
                    <motion.div key="models-pop" className="pop-card" {...POP_MOTION}>
                      <ModelWheel
                        roles={quick.roles}
                        models={quick.models}
                        disabled={running}
                        onPick={(role, field, value) =>
                          pickQuick({ [field === 'model' ? role : `${role}_effort`]: value })
                        }
                      />
                    </motion.div>
                  ) : null}
                </AnimatePresence>
              </div>

              <div className="pop-anchor">
                <button
                  type="button"
                  className="btn-pill chip-drop"
                  disabled={running}
                  onClick={() => setOpenPop((p) => (p === 'branches' ? 'none' : 'branches'))}
                  title="Parallel strategy branches"
                >
                  <span>{quick.branches === 1 ? '1 strat' : `${quick.branches}× par`}</span>
                  <svg viewBox="0 0 24 24" width="12" height="12" fill="none" stroke="currentColor" strokeWidth="2.3" strokeLinecap="round" strokeLinejoin="round">
                    <path d="M6 9l6 6 6-6" />
                  </svg>
                </button>
                <AnimatePresence>
                  {openPop === 'branches' ? (
                    <motion.div key="br-pop" className="pop-card br-pop" {...POP_MOTION}>
                      <div className="pop-cap">Parallel Branches</div>
                      {[
                        { v: 1, lbl: '1 strategy (serial)' },
                        { v: 2, lbl: '2 parallel branches' },
                        { v: 3, lbl: '3 parallel branches' },
                        { v: 4, lbl: '4 parallel branches' },
                      ].map((opt) => (
                        <button
                          key={opt.v}
                          type="button"
                          className={`br-opt${quick.branches === opt.v ? ' on' : ''}`}
                          onClick={() => {
                            setOpenPop('none');
                            pickQuick({ branches: opt.v });
                          }}
                        >
                          {opt.lbl}
                        </button>
                      ))}
                    </motion.div>
                  ) : null}
                </AnimatePresence>
              </div>

              <div className="seg-track compact" ref={harnessRef}>
                <button
                  type="button"
                  className={quick.harness_mode !== 'loose' ? 'on' : undefined}
                  disabled={running}
                  title="Tight Mode: structured multi-agent decomposition, verification cascade & regulator"
                  onClick={() => pickQuick({ harness_mode: 'tight' })}
                >
                  Tight
                </button>
                <button
                  type="button"
                  className={quick.harness_mode === 'loose' ? 'on' : undefined}
                  disabled={running}
                  title="Loose Mode: unhobbled frontier session with direct tools & warm verification loop"
                  onClick={() => pickQuick({ harness_mode: 'loose' })}
                >
                  Loose
                </button>
              </div>

              <div className="seg-track compact" ref={hitlRef}>
                <button
                  type="button"
                  className={quick.hitl_mode !== 'hitl' ? 'on' : undefined}
                  disabled={running}
                  title="Run autonomously without pausing"
                  onClick={() => pickQuick({ hitl_mode: 'auto' })}
                >
                  Auto
                </button>
                <button
                  type="button"
                  className={quick.hitl_mode === 'hitl' ? 'on' : undefined}
                  disabled={running}
                  title="Pause after strategy map and plans for human approval"
                  onClick={() => pickQuick({ hitl_mode: 'hitl' })}
                >
                  HITL
                </button>
              </div>
            </>
          ) : null}

          {mode === 'project' ? (
            <>
              <div className="pop-anchor">
                <button
                  type="button"
                  className={`btn-pill${ctx.count > 0 ? ' accent' : ''}`}
                  onClick={() => setOpenPop((p) => (p === 'context' ? 'none' : 'context'))}
                >
                  Context{ctx.count ? ` · ${ctx.count}` : ''}
                </button>
                <AnimatePresence>
                  {openPop === 'context' ? (
                    <motion.div key="ctx-pop" className="pop-card ctx-pop" {...POP_MOTION}>
                      <div className="pop-cap">Active Context Injected Into Agents</div>
                      {!ctx.items.length ? (
                        <div className="muted">No active brief, guidance, or pitfalls yet.</div>
                      ) : (
                        ctx.items.map((ci: any, idx: number) => (
                          <div key={idx} className="ctx-row">
                            <div className="ctx-top">
                              <span className={`badge ${ci.tone}`}>
                                <i />
                                {ci.label}
                              </span>
                              <span className="mono dim">{ci.scope}</span>
                            </div>
                            <div className="ctx-prev">{ci.preview}</div>
                          </div>
                        ))
                      )}
                      <button
                        type="button"
                        className="btn-pill"
                        style={{ marginTop: '0.45rem', width: '100%', justifyContent: 'center' }}
                        onClick={() => {
                          setOpenPop('none');
                          onOpenSettings();
                        }}
                      >
                        Edit brief & guidance
                      </button>
                    </motion.div>
                  ) : null}
                </AnimatePresence>
              </div>

              {quota?.waiting && quota?.until_hm ? (
                <span className="telem warn">
                  Quota resumes <b>{quota.until_hm}</b>
                  {quota.remaining_text ? ` · ~${quota.remaining_text}` : ''}
                </span>
              ) : usage.has_data ? (
                <span className="telem" title="Live output tokens, cache hit rate, estimated API cost & calls">
                  {usage.output_tokens ? (
                    <>
                      <b>{fmtTok(usage.output_tokens)}</b> out ·{' '}
                    </>
                  ) : null}
                  {usage.cache_read ? `${usage.cache_hit_pct}% cache · ` : null}
                  {usage.cost_usd > 0 ? (
                    <>
                      <b>${usage.cost_usd.toFixed(2)}</b> ·{' '}
                    </>
                  ) : null}
                  {usage.calls} calls
                </span>
              ) : null}

              <div className="spacer" />

              {running || quotaExhausted ? (
                <div className="pop-anchor">
                  <button
                    type="button"
                    className="btn-pill danger"
                    onClick={() => setOpenPop((p) => (p === 'stop' ? 'none' : 'stop'))}
                  >
                    Stop
                  </button>
                  <AnimatePresence>
                    {openPop === 'stop' ? (
                      <motion.div key="stop-pop" className="pop-card right" style={{ width: '19.5rem' }} {...POP_MOTION}>
                        <div className="eva-pop-af">
                          <EvaAlertFlash variant="danger" word="DANGER" jp="危険" tag="ALERT" contained />
                        </div>
                        <div style={{ fontSize: '0.82rem', color: 'var(--text-secondary)', lineHeight: 1.45, marginBottom: '0.6rem' }}>
                          {quotaExhausted && !running
                            ? 'Stop waiting for quota reset? Finished work is kept; you can switch models or resume anytime.'
                            : 'Stop the active run? Finished work is kept and Continue resumes from here.'}
                        </div>
                        <button
                          type="button"
                          className="btn-pill danger"
                          style={{ width: '100%', justifyContent: 'center' }}
                          onClick={stopRun}
                        >
                          Stop now
                        </button>
                      </motion.div>
                    ) : null}
                  </AnimatePresence>
                </div>
              ) : (
                <button type="button" className="btn-pill primary" onClick={startRun}>
                  {started ? 'Continue' : 'Start'}
                </button>
              )}
            </>
          ) : null}
        </div>
      </div>
    </div>
  );
});
