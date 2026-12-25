import { kindOf, type RecipientKind } from './RecipientPicker';
import { usePromptFiles } from './PromptFiles';
import { AbortSafeStop } from './StopDialog';
import { useModelSwitch } from './ModelSwitch';
import { useConfirm } from './ConfirmDialog';
import { useNewDraft } from '../../ThemeSwitch';
import { forwardRef, useEffect, useImperativeHandle, useRef, useState } from 'react';
import { AnimatePresence, motion } from 'motion/react';
import { toast } from 'sonner';
import { MathText } from './MathText';
import { ModelWheel } from './ModelWheel';
import { LimitWheel } from './LimitWheel';
import { useSlidingPill } from '../useSlidingPill';
import { api, deliveryNotice } from '../api';
import { useSkin } from '../skin';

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
  onStop?: () => void;
  /** 'input' leaves out the theorem; 'compact' also folds the text box behind a button. */
  layout?: 'full' | 'input' | 'compact';
}

function fmtTok(n: number): string {
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(2)}M`;
  if (n >= 1_000) return n < 100_000 ? `${(n / 1_000).toFixed(1)}k` : `${Math.round(n / 1_000)}k`;
  return String(n);
}

export const ComposerDock = forwardRef<ComposerDockHandle, ComposerDockProps>(function ComposerDock(
  { mode, project, defaultsQuick, draftText, onDraftChange, onCreated, onRefresh, onOpenSettings, onStop, layout = 'full' },
  ref,
) {
  const { newTheorem, setNewTheorem, newBrief, setNewBrief, showBriefBox, setShowBriefBox } = useNewDraft();
  const skin = useSkin();
  const POP_MOTION = skin.popMotion;
  const [openPop, setOpenPop] = useState<'none' | 'models' | 'branches' | 'attempts' | 'context'>('none');
  const [previewFocused, setPreviewFocused] = useState(false);
  const [mentionItems, setMentionItems] = useState<{ name: string; desc: string; kind?: RecipientKind }[]>([]);
  const [mentionSel, setMentionSel] = useState(0);
  const [sending, setSending] = useState(false);
  const [unfolded, setUnfolded] = useState(false);
  const folded = layout === 'compact' && !unfolded;

  const attachments = usePromptFiles(mode === 'new' ? 'new' : project?.meta?.id, sending);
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

  const proved = ['Complete', 'Proof verified'].includes(project?.meta?.status);
  const brake: string | undefined = quick?.quota_brakes?.hit;

  const activeInput = mode === 'new' ? newTheorem : draftText;
  const hasTex = /\$|\\[a-zA-Z]|\\\(|\\\[/.test(activeInput);
  const routeBadge = (() => {
    if (mode !== 'project') return null;
    const trimmed = draftText.trim();
    const tagged = /(^|[^\w@])@([a-zA-Z0-9_]+)/g;
    const matched = Array.from(trimmed.matchAll(tagged)).find((m) => mentions.some((h: any) => h.name === m[2].toLowerCase()));
    if (matched) return { label: `→ @${matched[2].toLowerCase()}`, direct: true };
    if (!started && !hasMap && !trimmed.startsWith('@')) return { label: '→ Brief', direct: false };
    return { label: '→ Guidance', direct: false };
  })();

  const hitlRef = useSlidingPill(quick?.hitl_mode);
  const harnessMode = quick?.chair_led ? 'hybrid' : quick?.harness_mode;
  const harnessRef = useSlidingPill(harnessMode);

  useImperativeHandle(ref, () => ({
    focusWith(prefix: string) {
      setUnfolded(true);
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
    const order = { role: 0, agent: 1, group: 2 } as const;
    setMentionItems(mentions.filter((h: any) => h.name.startsWith(q) || h.name.includes('_' + q))
      .sort((a: any, b: any) => order[kindOf(a.name, a.kind)] - order[kindOf(b.name, b.kind)]));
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
        const res = await api.createProject(newTheorem, newBrief);
        await attachments.attachNew(res.id);
        setNewTheorem('');
        setNewBrief('');
        setShowBriefBox(false);
        toast.success('Project created', { description: 'Press Start when ready.' });
        onCreated(res.id);
      } else if (project) {
        const text = draftText.trim();
        if (!text && !attachments.files.length) return;
        const references = await attachments.upload(project.meta.id);
        const tagged = /(^|[^\w@])@([a-zA-Z0-9_]+)/g;
        const directed = Array.from(text.matchAll(tagged)).some(m => mentions.some((h: any) => h.name === m[2].toLowerCase()));
        if (!started && !hasMap && !directed && !text.startsWith('@')) {
          const res = text ? await api.updateGuidance(project.meta.id, { brief: text }) : { changed: [] };
          toast.success(references ? 'Files attached to brief' : res.changed?.length ? 'Brief saved' : 'Nothing changed');
        } else {
          const res = await api.postBoard(project.meta.id, [text, references].filter(Boolean).join('\n\n'));
          onDraftChange('');
          if (res.mode !== 'guidance') {
            toast.success(deliveryNotice(res));
          } else {
            toast.success('Guidance added', { description: 'Provers read it at their next call.' });
          }
        }
        attachments.clear();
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

  const [requestSwitch, switchDialog] = useModelSwitch(onRefresh);
  const [ask, confirmDialog] = useConfirm();

  const pickQuick = async (patch: Record<string, any>) => {
    try {
      if (mode === 'project' && project) {
        const result = await api.updateConfig(project.meta.id, { quick: patch });
        if (result.effortTiming) toast.success(result.effortTiming === 'next'
          ? 'Effort updated for the next call' : 'Effort saved for the next start or resume');
        if (running && patch.hitl_mode) {
          toast.success(project.meta.live_timing
            ? 'Approval mode updated for the next checkpoint'
            : 'Approval mode saved for the next run');
        }
        if (running && patch.branches) {
          toast.success(project.meta.live_branches
            ? 'Parallel strategy count updated'
            : 'Strategy count saved for the next run');
        }
        onRefresh();
      } else {
        await api.putDefaults({ quick: patch });
        onRefresh();
      }
    } catch (e: any) {
      toast.error('Setting not changed', { description: e.message });
    }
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

  return (
    <div className="dock" data-transmitting={sending}>
      {switchDialog}
      {confirmDialog}
      <div className="dock-inner">
        <AnimatePresence>
          {previewFocused && hasTex && !mentionItems.length ? (
            <motion.div key="tex-pop" className="tex-pop" {...POP_MOTION}>
              <div className="pop-cap">LaTeX Preview</div>
              <MathText text={activeInput} block className={skin.mathClass} />
            </motion.div>
          ) : null}
        </AnimatePresence>

        <AnimatePresence>
          {mentionItems.length > 0 ? (
            <motion.div key="mention-pop" className="mention-pop" {...POP_MOTION}>
              {mentionItems.map((it, i) => [
                kindOf(it.name, it.kind) !== (i ? kindOf(mentionItems[i - 1].name, mentionItems[i - 1].kind) : null) ? (
                  <div key={'h-' + i} className="m-sec">
                    {{ role: 'Roles · whoever next fills the role', agent: 'Agents · one exact assignment', group: 'Groups' }[kindOf(it.name, it.kind)]}
                  </div>
                ) : null,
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
                    {skin.mentionSuffix(it.name)}
                  </span>
                  <span className="m-desc">{skin.text(it.desc)}</span>
                </button>,
              ])}
            </motion.div>
          ) : null}
        </AnimatePresence>

        {mode === 'project' && layout === 'full' && project?.meta?.statement ? (
          <div className="thm-strip">
            <span className="thm-lbl">Theorem</span>
            <div className="thm-body">
              <MathText text={project.meta.statement} />
            </div>
          </div>
        ) : null}

        {folded ? null : attachments.chips}
        {folded ? null : <div {...attachments.drop}>
          {routeBadge ? (
            <span className={`route-tag${routeBadge.direct ? ' direct' : ''}`} title="Where this message will be routed when sent">
              {routeBadge.label}
            </span>
          ) : null}
          {mode === 'new' ? (
            <textarea
              ref={taRef}
              value={newTheorem}
              rows={2}
              aria-label="Theorem"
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
              aria-label="Guidance for the agents"
              placeholder={
                hasMap
                  ? skin.copy.composerHint
                  : skin.copy.composerBriefHint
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
            {attachments.button}
            {mode === 'new' ? (
              <button
                type="button"
                className={`btn-pill${showBriefBox ? ' accent' : ''}`}
                onClick={() => setShowBriefBox((v) => !v)}
              >
                {showBriefBox ? 'Hide brief' : '+ Brief'}
              </button>
            ) : null}
            <button type="button" className="send-btn" aria-busy={sending} disabled={sending} onClick={submit} title="Send (Ctrl+Enter)" aria-label="Send">
              <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round">
                <path d="M12 19V5M5 12l7-7 7 7" />
              </svg>
            </button>
          </div>
        </div>}

        {mode === 'new' && showBriefBox ? (
          <textarea
            className="brief-extra"
            value={newBrief}
            aria-label="Brief"
            onChange={(e) => setNewBrief(e.currentTarget.value)}
            rows={2}
            placeholder={skin.copy.newBriefHint}
          />
        ) : null}

        <div className="chips-bar">
          {layout === 'compact' ? (
            <button type="button" className="btn-pill" aria-expanded={unfolded} onClick={() => {
              setUnfolded(!unfolded);
              if (!unfolded) requestAnimationFrame(() => taRef.current?.focus());
            }}>
              {unfolded ? 'Hide guidance' : draftText.trim() ? 'Edit draft' : 'Write guidance'}
            </button>
          ) : null}
          {quick ? (
            <>
              <div className="pop-anchor">
                <button
                  type="button"
                  className="btn-pill"
                  onClick={() => setOpenPop((p) => (p === 'models' ? 'none' : 'models'))}
                  title="Configure model & thinking effort per category"
                >
                  <span>{quick.summary || 'Models'}</span>
                </button>
                <AnimatePresence>
                  {openPop === 'models' ? (
                    <motion.div key="models-pop" className="pop-card" {...POP_MOTION}>
                      <ModelWheel
                        roles={skin.roles(quick.roles ?? [])}
                        models={quick.models}
                        onPick={(role, field, value) => {
                          if (field === 'model' && (running || quotaExhausted)) {
                            const current = quick.roles.find((r: { id: string }) => r.id === role);
                            if (!current || current.model === value || current.model_id === value) return;
                            setOpenPop('none');
                            requestSwitch(project.meta, current, value);
                            return;
                          }
                          pickQuick({ [field === 'model' ? role : `${role}_effort`]: value });
                        }}
                      />
                    </motion.div>
                  ) : null}
                </AnimatePresence>
              </div>

              {harnessMode === 'tight' && <div className="pop-anchor">
                <button
                  type="button"
                  className="btn-pill chip-drop"
                  onClick={() => setOpenPop((p) => (p === 'branches' ? 'none' : 'branches'))}
                  title='Parallel strategy slots, including attached subprojects'
                >
                  <span>{quick.branches === 1 ? '1 strat' : `${quick.branches}× par`}</span>
                  <svg viewBox="0 0 24 24" width="12" height="12" fill="none" stroke="currentColor" strokeWidth="2.3" strokeLinecap="round" strokeLinejoin="round">
                    <path d="M6 9l6 6 6-6" />
                  </svg>
                </button>
                <AnimatePresence>
                  {openPop === 'branches' ? (
                    <motion.div key="br-pop" className="pop-card br-pop" style={{ maxHeight: 'min(55vh, 27rem)', overflowY: 'auto' }} {...POP_MOTION}>
                      <div className="pop-cap">Parallel Tight strategies</div>
                      <div className="muted">Each attached subproject uses one parent slot.</div>
                      {/* No upper limit: the list always reaches four past the current count. */}
                      {Array.from({ length: Math.max(8, quick.branches + 4) }, (_, i) => i + 1).map((v) => ({
                        v, lbl: v === 1 ? '1 strategy (serial)' : `${v} parallel branches`,
                      })).map((opt) => (
                        <button
                          key={opt.v}
                          type="button"
                          className={`br-opt${quick.branches === opt.v ? ' on' : ''}`}
                          onClick={async () => {
                            setOpenPop('none');
                            if (opt.v === quick.branches) return;
                            if (running && project.meta.live_branches) {
                              const fewer = opt.v < quick.branches;
                              if (!(await ask({
                                title: `Change to ${opt.v} concurrent strategies?`,
                                confirm: `Use ${opt.v}`, danger: fewer,
                                body: fewer
                                  ? 'Extra branches will stop. Unsaved progress in those branches will be lost. Saved checkpoints will remain.'
                                  : 'Additional branches may increase token usage.',
                              }))) return;
                            }
                            pickQuick({ branches: opt.v });
                          }}
                        >
                          {opt.lbl}
                        </button>
                      ))}
                    </motion.div>
                  ) : null}
                </AnimatePresence>
              </div>}

              {quick.harness_mode === 'loose' && (
              <div className="pop-anchor">
                <button
                  type="button"
                  className="btn-pill chip-drop"
                  onClick={() => setOpenPop((p) => (p === 'attempts' ? 'none' : 'attempts'))}
                  title="Loose Mode referee rounds"
                >
                  <span>max {quick.loose_verify_rounds ?? 5} rounds</span>
                  <svg viewBox="0 0 24 24" width="12" height="12" fill="none" stroke="currentColor" strokeWidth="2.3" strokeLinecap="round" strokeLinejoin="round">
                    <path d="M6 9l6 6 6-6" />
                  </svg>
                </button>
                <AnimatePresence>
                  {openPop === 'attempts' ? (
                    <motion.div key="att-pop" className="pop-card" {...POP_MOTION}>
                      <LimitWheel
                        looseVerifyRounds={quick.loose_verify_rounds ?? 5}
                        onPick={(key, value) => pickQuick({ [key]: value })}
                      />
                    </motion.div>
                  ) : null}
                </AnimatePresence>
              </div>
              )}

              <div className="seg-track compact" ref={harnessRef}>
                <button
                  type="button"
                  aria-pressed={harnessMode === 'tight'}
                  className={harnessMode === 'tight' ? 'on' : undefined}
                  disabled={running}
                  title="Tight Mode: structured multi-agent decomposition, verification cascade & regulator"
                  onClick={() => pickQuick({ harness_mode: 'tight' })}
                >
                  Tight
                </button>
                  <button type="button" aria-pressed={harnessMode === 'hybrid'}
                  className={harnessMode === 'hybrid' ? 'on' : undefined}
                    disabled={running}
                    title="Explorers start research and share discoveries. The Attention Allocator sets priorities."
                    onClick={() => pickQuick({ harness_mode: 'hybrid' })}>
                    Hybrid
                  </button>
                <button
                  type="button"
                  aria-pressed={quick.harness_mode === 'loose'}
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
                  aria-pressed={quick.hitl_mode !== 'hitl'}
                  className={quick.hitl_mode !== 'hitl' ? 'on' : undefined}
                  title="Run autonomously without pausing"
                  onClick={() => pickQuick({ hitl_mode: 'auto' })}
                >
                  Auto
                </button>
                <button
                  type="button"
                  aria-pressed={quick.hitl_mode === 'hitl'}
                  className={quick.hitl_mode === 'hitl' ? 'on' : undefined}
                  title={harnessMode === 'hybrid' ? 'Review new investigations, subprojects, Seminars and submissions. Join as a contributor in Research → People.' : quick.harness_mode === 'loose' ? 'Pause after brainstorming and before proof revisions' : 'Pause after strategy map and plans for human approval'}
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

              {running && project?.meta?.pending_stop && (
                <AbortSafeStop target={project.meta} refresh={onRefresh} />
              )}
              {!running && !quotaExhausted && (project?.meta?.stop_parent?.running || project?.meta?.stop_children > 0) && (
                <button type="button" className="btn-pill danger" onClick={onStop} aria-haspopup="dialog">
                  {project?.meta?.stop_parent ? 'Stop delegation...' : 'Stop subprojects...'}
                </button>
              )}
              {running || quotaExhausted ? (
                <button type="button" className="btn-pill danger" onClick={onStop} aria-haspopup="dialog">
                  {project?.meta?.stopping ? 'Stopping...' : 'Stop...'}
                </button>
              ) : project?.meta?.launch_blocked ? (
                <span className="set-muted" title={project.meta.launch_blocked}>Resume from parent</span>
              ) : (
                <button type="button" className={`btn-pill${proved ? '' : ' primary'}`} disabled={project?.meta?.inherited_stop || !!brake}
                  title={brake || undefined} onClick={startRun}>
                  {project?.meta.resume_children ? 'Continue (+' + project.meta.resume_children + ')' : started ? 'Continue' : 'Start'}
                </button>
              )}
            </>
          ) : null}
        </div>
      </div>
    </div>
  );
});
