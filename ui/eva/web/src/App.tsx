import { Institution, ResearchStrip, pendingCount } from '../../../web/src/lib/components/ResearchView';
import { RetryQuota } from '../../../web/src/lib/components/RetryQuota';
import { Subprojects } from '../../../web/src/lib/components/Subprojects';
import { StopDialog, type StopTarget } from '../../../web/src/lib/components/StopDialog';
import { useBoard } from '../../../web/src/Workspace';
import type { HarnessSession } from '../../../web/src/useHarness';
import { ThemeSwitch } from '../../../web/src/ThemeSwitch';
import { Atmosphere, phaseFor } from './lib/eva/Atmosphere';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { AnimatePresence, MotionConfig, motion } from 'motion/react';
import { Toaster, toast } from 'sonner';
import { api } from './lib/api';
import { useSlidingPill } from '../../../web/src/lib/useSlidingPill';
import { Accordion } from '../../../web/src/lib/components/Accordion';
import { MathText } from './lib/components/MathText';
import { ComposerDock, type ComposerDockHandle } from '../../../web/src/lib/components/ComposerDock';
import { OverviewView } from './lib/views/OverviewView';
import { MagiView } from './lib/views/MagiView';
import { RoutesView } from '../../../web/src/lib/views/RoutesView';
import { ProofView } from '../../../web/src/lib/views/ProofView';
import { BoardView } from './lib/views/BoardView';
import { ActivityView } from '../../../web/src/lib/views/ActivityView';
import { SettingsView } from '../../../web/src/lib/views/SettingsView';
import { SkinContext } from '../../../web/src/lib/skin';
import { evaSkin } from './lib/skin';
import { EvaStatusPlate } from './lib/eva/EvaStatusPlate';
import { EvaTicker } from './lib/eva/EvaTicker';
import { EvaQuotaReestablishment } from './lib/eva/EvaQuotaReestablishment';
import { EvaAlertFlash, type AlertFlashVariant } from './lib/eva/AlertFlash';
import { magiDisplayText } from './lib/magi';
import { publicHandle, roleName } from '../../../web/src/lib/roles';

const seal = new URL('./qed.svg', import.meta.url).href;
const LENSES = [
  { id: 'overview', label: 'Overview' },
  { id: 'magi', label: 'MAGI' },
  { id: 'routes', label: 'Routes' },
  { id: 'proof', label: 'Proof' },
  { id: 'board', label: 'Board' },
  { id: 'activity', label: 'Activity' },
  { id: 'research', label: 'Research' },
] as const;



const POP_MOTION = {
  initial: { opacity: 0, y: -4, scale: 0.97 },
  animate: { opacity: 1, y: 0, scale: 1 },
  exit: { opacity: 0, y: -4, scale: 0.97 },
  transition: { duration: 0.16, ease: [0.22, 1, 0.36, 1] as const },
};

export default function App({session}: {session: HarnessSession}) {
  const {
    projectsList, activeId, setActiveId, activeIdRef, project, setProject, defaults, prefs, ready,
    screen, setScreen, lens, setLens, search, setSearch, filter, setFilter, inboxOpen, setInboxOpen,
    titleDraft, setTitleDraft, pauseExtra, setPauseExtra, inboxReplies, setInboxReplies,
    draftPrompt, setDraftPrompt, refreshList, refreshProject, refreshDefaults, openProject, updatePrefs,
  } = session;
  const [hideProjects,setHideProjects] = useState(false);
  const [hideDock,setHideDock] = useState(false);
  const {setChannel, setTarget} = useBoard();
  const [stopTarget, setStopTarget] = useState<StopTarget | null>(null);
  const [extOpen, setExtOpen] = useState(false);
  const [extPath, setExtPath] = useState('');
  const [editingTitle, setEditingTitle] = useState(false);
  const [giveUpExtra, setGiveUpExtra] = useState(5);
  const [overridingGiveUp, setOverridingGiveUp] = useState(false);
  const [alertFlash, setAlertFlash] = useState<{
    key: number;
    variant: AlertFlashVariant;
    word?: string;
    jp?: string;
    tag?: string;
    speed?: number;
    rate?: number;
    duration?: number;
  } | null>(null);

  // Polling refreshes the project frequently. Keep the dismissal timer independent of renders.
  const dismissAlert = useCallback(() => setAlertFlash(null), []);
  const fireAlert = useCallback(
    (opts: { variant: AlertFlashVariant; word?: string; jp?: string; tag?: string; speed?: number; rate?: number; duration?: number }) => {
      setAlertFlash({ key: Date.now(), duration: 2200, ...opts });
    },
    [],
  );

  const prevAlertSigRef = useRef<{
    id: string;
    crashed: boolean;
    failed: boolean;
    maxEscId: number;
    refuted: number;
    gateId: string;
    paused: boolean;
    quotaWait: boolean;
  } | null>(null);

  const searchRef = useRef<HTMLInputElement | null>(null);
  const composerRef = useRef<ComposerDockHandle | null>(null);
  const institution = project?.controls?.institution;
  const showResearch = !!institution;
  const scrollBodyRef = useRef<HTMLDivElement | null>(null);
  const filterPillRef = useSlidingPill(filter);

  // Reset scroll to top on view or project change
  useEffect(() => {
    scrollBodyRef.current?.scrollTo({ top: 0 });
  }, [lens, screen, activeId]);

  // Edge-triggered dramatic EVA alerts on live state transitions (never fires on project switch)
  useEffect(() => {
    if (!project?.meta?.id) {
      prevAlertSigRef.current = null;
      return;
    }
    const id = String(project.meta.id);
    const crashed = !!project.controls?.crash;
    const failed = project.meta.status === 'Failed';
    const escIds = (project.activity?.messages ?? [])
      .filter((m: any) => m.type === 'escalation')
      .map((m: any) => Number(m.id || 0));
    const maxEscId = escIds.length ? Math.max(...escIds) : 0;
    const refuted = (project.routes?.cards ?? []).filter((c: any) => c.status === 'refuted').length;
    const gateId = project.controls?.gate ? String(project.controls.gate.gate_id || project.controls.gate.kind || '1') : '';
    const paused = !!project.controls?.pause;
    const quotaWait = !!(project.telemetry?.quota?.waiting || project.meta.status === 'Usage limit');

    const prev = prevAlertSigRef.current;
    prevAlertSigRef.current = { id, crashed, failed, maxEscId, refuted, gateId, paused, quotaWait };
    if (!prev || prev.id !== id) return;

    if ((crashed && !prev.crashed) || (failed && !prev.failed)) {
      fireAlert({ variant: 'emergency', word: 'EMERGENCY', jp: '非常事態', speed: 0.55, rate: 2.4, duration: 2400 });
    } else if (maxEscId > prev.maxEscId) {
      fireAlert({ variant: 'danger', word: 'DANGER', jp: '危険', tag: 'ESCALATION', speed: 0.22, rate: 2.0, duration: 2200 });
    } else if (refuted > prev.refuted) {
      fireAlert({ variant: 'danger', word: 'DANGER', jp: '危険', tag: 'REFUTED', speed: 0.22, rate: 2.0, duration: 2200 });
    } else if (gateId && gateId !== prev.gateId) {
      fireAlert({ variant: 'alert', word: 'ALERT', jp: '警報', tag: 'GATE LOCK', speed: 0.32, rate: 1.4, duration: 2200 });
    } else if (paused && !prev.paused) {
      fireAlert({ variant: 'alert', word: 'ALERT', jp: '警報', tag: 'BUDGET CAP', speed: 0.32, rate: 1.4, duration: 2200 });
    } else if (quotaWait && !prev.quotaWait) {
      fireAlert({ variant: 'alert', word: 'ALERT', jp: '警報', tag: 'QUOTA LIMIT', speed: 0.32, rate: 1.4, duration: 2200 });
    }
  }, [project, fireAlert]);

  // Global keyboard shortcuts & outside click close
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      const el = document.activeElement as HTMLElement | null;
      const inInput =
        !!el && (el.tagName === 'INPUT' || el.tagName === 'TEXTAREA' || el.tagName === 'SELECT' || el.isContentEditable);
      if (e.key === 'Escape') {
        setInboxOpen(false);
        setExtOpen(false);
        if (el === searchRef.current) searchRef.current?.blur();
        return;
      }
      if (inInput || e.ctrlKey || e.metaKey || e.altKey) return;
      if (e.key === '/') {
        e.preventDefault();
        setHideProjects(false);
        requestAnimationFrame(()=>{
          searchRef.current?.focus();
          searchRef.current?.select();
        });
      } else if (activeIdRef.current && e.key >= '1' && e.key <= String(LENSES.length - (showResearch ? 0 : 1))) {
        e.preventDefault();
        setScreen('workspace');
        setLens(LENSES[Number(e.key) - 1].id);
      } else if (activeIdRef.current && e.key === ',') {
        e.preventDefault();
        setScreen((s) => (s === 'settings' ? 'workspace' : 'settings'));
      }
    };
    const onClick = (e: MouseEvent) => {
      if (!(e.target as HTMLElement)?.closest('.inbox-anchor')) setInboxOpen(false);
    };
    window.addEventListener('keydown', onKeyDown);
    window.addEventListener('click', onClick);
    return () => {
      window.removeEventListener('keydown', onKeyDown);
      window.removeEventListener('click', onClick);
    };
  }, [showResearch]);

  const filteredProjects = useMemo(
    () =>
      projectsList.filter((p) => {
        if (filter !== 'all' && p.group !== filter) return false;
        const q = search.trim().toLowerCase();
        if (q && !`${p.name} ${p.statement}`.toLowerCase().includes(q)) return false;
        return true;
      }),
    [projectsList, filter, search],
  );

  const inbox: any[] = project?.telemetry?.inbox ?? [];
  const activeAvatars: any[] = project?.activity?.active_avatars ?? [];

  const commitRename = async () => {
    if (!project) return;
    const v = titleDraft.trim();
    if (!v || v === project.meta.name) {
      setTitleDraft(project.meta.name);
      return;
    }
    const prev = project.meta.name;
    try {
      await api.rename(project.meta.id, v);
      toast.success('Renamed', {
        description: v,
        action: {
          label: 'Undo',
          onClick: async () => {
            await api.rename(project.meta.id, prev);
            refreshProject();
            refreshList();
          },
        },
      });
      refreshProject();
      refreshList();
    } catch (e: any) {
      setTitleDraft(prev);
      toast.error('Rename failed', { description: e.message });
    }
  };

  const addExternal = async () => {
    try {
      const res = await api.addExternal(extPath);
      setExtPath('');
      setExtOpen(false);
      await refreshList();
      await openProject(res.id);
    } catch (e: any) {
      toast.error('Could not open folder', { description: e.message });
    }
  };

  const sendInboxReply = async (msgId: number, recipient: string) => {
    const text = (inboxReplies[msgId] || '').trim();
    if (!project || !text) return;
    try {
      await api.postBoard(project.meta.id, text, { to: [recipient], type: 'answer', reply_to: msgId, force_board: true });
      setInboxReplies((prev) => ({ ...prev, [msgId]: '' }));
      toast.success('Reply sent', { description: `Delivered to @${publicHandle(recipient)}.` });
      refreshProject();
    } catch (e: any) {
      toast.error('Reply failed', { description: e.message });
    }
  };

  const steer = useCallback((prompt: string) => {
    setHideDock(false);
    composerRef.current?.focusWith(prompt);
  }, []);

  return (
    <SkinContext.Provider value={evaSkin}>
    <MotionConfig reducedMotion={prefs.motion === 'off' ? 'always' : 'user'}>
      <Atmosphere ready={ready} project={project} motion={prefs.motion} seal={seal}/>
      <div className="shell" data-phase={phaseFor(project)} data-hide-projects={hideProjects} data-hide-dock={hideDock}>
        <aside className="sidebar">
          <div className="sb-top">
            <div className="eva-brand-block">
              <div className="eva-brand-eyebrow">QED // MAGI-01</div>
              <div className="eva-brand-row">
                <img className="qed-seal" src={seal} alt="QED Proof Operations" />
                <span className="eva-brand-jp">第一発令所</span>
              </div>
            </div>
            <button type="button" className="btn-pill primary" style={{ width: '100%' }} onClick={() => openProject(null)}>
              <span>+</span>
              <span>New project</span>
            </button>
            <input
              ref={searchRef}
              className="sb-search"
              value={search}
              onChange={(e) => setSearch(e.currentTarget.value)}
              placeholder="Search projects…  ( / )"
            />
            <div className="seg-track sb-filters" ref={filterPillRef}>
              <button type="button" className={filter === 'all' ? 'on' : undefined} onClick={() => setFilter('all')}>
                All
              </button>
              <button type="button" className={filter === 'running' ? 'on' : undefined} onClick={() => setFilter('running')}>
                Run
              </button>
              <button type="button" className={filter === 'open' ? 'on' : undefined} onClick={() => setFilter('open')}>
                Open
              </button>
              <button type="button" className={filter === 'proved' ? 'on' : undefined} onClick={() => setFilter('proved')}>
                Proved
              </button>
            </div>
          </div>

          <div className="sb-cap">Projects</div>
          <div className={`sb-list${activeId ? ' has-active' : ''}`}>
            {!filteredProjects.length ? (
              <div className="sb-empty">{search || filter !== 'all' ? 'No projects match.' : 'No projects yet.'}</div>
            ) : (
              filteredProjects.map((p) => {
                const on = activeId === p.id;
                const indent = Math.min(p.depth || 0, 6) * 1.1;
                return (
                  <button key={p.id} type="button" className={`prow${p.parent ? ' subproject-row' : ''}${on ? ' on' : ''}`} onClick={() => openProject(p.id)} title={p.name}
                    style={indent ? { marginInlineStart: indent + 'rem', width: 'calc(100% - ' + indent + 'rem)' } : undefined}>
                    <div className="prow-name">
                      {p.running ? <span className="spin" style={{ width: '0.65rem', height: '0.65rem' }} /> : null}
                      <span className="prow-title">
                        <MathText text={p.name} />
                      </span>
                    </div>
                    <div className="prow-meta">
                      {p.parent && (p.ephemeral == null ? 'Subproject' : p.ephemeral ? 'Ephemeral' : 'Permanent')}{p.parent && ' · '}
                      {p.dismiss_pending ? 'Review dismissal' : p.delegation_state === 'parked' ? 'Parked' : p.delegation_state === 'declined' ? 'Archived' : p.status}
                      {p.ago ? ` · ${p.ago}` : ''}
                    </div>
                  </button>
                );
              })
            )}
          </div>

          <div className="sb-foot">
            <ThemeSwitch />
            <button
              type="button"
              className={`btn-pill${screen === 'defaults' ? ' accent' : ''}`}
              style={{ width: '100%' }}
              onClick={() => {
                setActiveId(null);
                activeIdRef.current = null;
                setProject(null);
                setScreen('defaults');
                refreshDefaults();
              }}
            >
              <svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
                <circle cx="12" cy="12" r="3" />
                <path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09a1.65 1.65 0 0 0-1-1.51 1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09a1.65 1.65 0 0 0 1.51-1 1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33h.01a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51h.01a1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82v.01a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z" />
              </svg>
              <span>Preferences & Defaults</span>
            </button>
          </div>
        </aside>

        <main className="main">
          {screen === 'defaults' ? (
            <div className="scroll-body" ref={scrollBodyRef}>
              <SettingsView
                mode="defaults"
                prefs={prefs}
                project={null}
                defaults={defaults}
                onPrefChange={updatePrefs}
                onRefresh={refreshDefaults}
                onOpenProject={openProject}
              />
            </div>
          ) : !activeId || !project ? (
            <>
              <div className="hero-wrap">
                <div className="hero">
                  <div className="hero-eyebrow">THEOREM DEFENSE SYSTEM</div>
                  <h1><img className="qed-seal" src={seal} alt="QED Proof Operations" /></h1>
                  <div className="hero-jp">自動証明探索システム · MAGI-01</div>
                  <p>State a theorem below to launch an autonomous or human-guided proof search.</p>
                  <div style={{ marginTop: '1.1rem', position: 'relative', display: 'inline-block' }}>
                    <button type="button" className="btn-pill" onClick={() => setExtOpen((v) => !v)}>
                      Open existing run folder
                    </button>
                    <AnimatePresence>
                      {extOpen ? (
                        <motion.div key="ext-pop" className="ext-pop card" {...POP_MOTION}>
                          <input
                            className="sb-search"
                            value={extPath}
                            onChange={(e) => setExtPath(e.currentTarget.value)}
                            placeholder="D:/…/my_run"
                            onKeyDown={(e) => e.key === 'Enter' && addExternal()}
                          />
                          <button type="button" className="btn-pill accent" onClick={addExternal}>
                            Add
                          </button>
                        </motion.div>
                      ) : null}
                    </AnimatePresence>
                  </div>
                </div>
              </div>
              <ComposerDock
                mode="new"
                project={null}
                defaultsQuick={defaults?.quick}
                draftText=""
                onDraftChange={() => {}}
                onCreated={async (id) => {
                  await refreshList();
                  await openProject(id);
                }}
                onRefresh={refreshDefaults}
                onOpenSettings={() => setScreen('defaults')}
              />
            </>
          ) : (
            <>
              <header className={showResearch ? "topbar with-research" : "topbar"}>
                <div className="panel-switches">
                  <button type="button" aria-expanded={!hideProjects} aria-label="Project sidebar"
                    title={hideProjects?'Show project sidebar':'Hide project sidebar'} onClick={()=>setHideProjects(hidden=>!hidden)}>
                    <svg viewBox="0 0 20 16" aria-hidden><rect x="1" y="1" width="18" height="14"/><path d="M7 1V15"/></svg>
                  </button>
                  <button type="button" aria-expanded={!hideDock} aria-label="Theorem and prompt dock"
                    title={hideDock?'Show theorem and prompt':'Hide theorem and prompt'} onClick={()=>setHideDock(hidden=>!hidden)}>
                    <svg viewBox="0 0 20 16" aria-hidden><rect x="1" y="1" width="18" height="14"/><path d="M1 10H19"/></svg>
                  </button>
                </div>
                <div className="tb-left">
                  <div className="eva-tb-eyebrow">
                    MAGI-01 // {(project.meta.harness_mode || 'tight').toUpperCase()} PROOF HARNESS
                  </div>
                  <div className="eva-tb-title-row">
                    {editingTitle ? (
                      <input
                        id="inline-title"
                        className="titlefield"
                        autoFocus
                        value={titleDraft}
                        onChange={(e) => setTitleDraft(e.currentTarget.value)}
                        title={`${project.meta.name} (Enter to save, Esc to cancel)`}
                        onBlur={() => {
                          setEditingTitle(false);
                          commitRename();
                        }}
                        onKeyDown={(e) => {
                          if (e.key === 'Enter') e.currentTarget.blur();
                          if (e.key === 'Escape') {
                            setTitleDraft(project.meta.name);
                            setEditingTitle(false);
                          }
                        }}
                      />
                    ) : (
                      <button
                        type="button"
                        className="titlebtn"
                        title={`${project.meta.name} (click to rename)`}
                        onClick={() => {
                          setTitleDraft(project.meta.name);
                          setEditingTitle(true);
                        }}
                      >
                        <MathText text={project.meta.name} />
                      </button>
                    )}
                    <span className="eva-tb-jp">証明解析 第一発令所</span>
                  </div>
                </div>

                <nav className="tb-center" aria-label="Workspace views">
                  <div className="seg-track">
                    {LENSES.map((item, i) => (item.id !== "research" || showResearch) && (
                      <button
                        key={item.id}
                        type="button"
                        aria-current={screen === 'workspace' && lens === item.id ? 'page' : undefined}
                        className={screen === 'workspace' && lens === item.id ? 'on' : undefined}
                        title={`${item.label} (${i + 1})`}
                        onClick={() => {
                          setScreen('workspace');
                          setLens(item.id);
                        }}
                      >
                        {item.label}
                        {item.id === 'research' && pendingCount(institution) > 0 &&
                          <span className="rs-count">{pendingCount(institution)}</span>}
                      </button>
                    ))}
                  </div>
                </nav>

                <div className="tb-right">
                  {project.meta.running && !project.telemetry?.quota?.waiting && activeAvatars.length ? (
                    <div className="stack" title="Agents working now">
                      <span className="spin" style={{ width: '0.75rem', height: '0.75rem', marginRight: '0.25rem' }} />
                      {activeAvatars.slice(0, 4).map((av: any, idx: number) => (
                        <span key={idx} className="av" style={{ background: av.color }} title={magiDisplayText(av.name)}>
                          {av.initial}
                        </span>
                      ))}
                      {activeAvatars.length > 4 ? <span className="av more">+{activeAvatars.length - 4}</span> : null}
                    </div>
                  ) : null}

                  <EvaStatusPlate
                    label="HARNESS STATUS"
                    status={project.meta.status}
                    activeCount={activeAvatars.length}
                  />

                  <div className="inbox-anchor">
                    <button
                      type="button"
                      className={`btn-pill${inbox.length > 0 ? ' warn' : ''}`}
                      onClick={() => setInboxOpen((v) => !v)}
                      title="Attention Inbox"
                    >
                      <span>Inbox</span>
                      {inbox.length > 0 ? <span className="cnt">{inbox.length}</span> : null}
                    </button>
                    <AnimatePresence>
                      {inboxOpen ? (
                        <motion.div key="inbox-pop" className="inbox-pop card" {...POP_MOTION}>
                          <div className="ip-head">Attention Inbox</div>
                          {!inbox.length ? (
                            <div className="ip-empty">All clear — no pending approvals, questions, or escalations.</div>
                          ) : (
                            inbox.map((it: any) => (
                              <div key={it.id} className={`icard ${it.severity}`}>
                                <div className="ititle">{it.title}</div>
                                <div className="idetail">{it.detail}</div>
                                {it.kind === 'question' ? (
                                  <div className="ireply">
                                    <input
                                      placeholder={`Reply to ${magiDisplayText(roleName(it.from))}…`}
                                      value={inboxReplies[it.msg_id] || ''}
                                      onChange={(e) =>
                                        setInboxReplies((prev) => ({ ...prev, [it.msg_id]: e.currentTarget.value }))
                                      }
                                      onKeyDown={(e) => e.key === 'Enter' && sendInboxReply(it.msg_id, it.from)}
                                    />
                                    <button
                                      type="button"
                                      className="btn-pill accent"
                                      onClick={() => sendInboxReply(it.msg_id, it.from)}
                                    >
                                      Send
                                    </button>
                                  </div>
                                ) : (
                                  <button
                                    type="button"
                                    className="btn-pill"
                                    style={{ height: '1.8rem', fontSize: '0.76rem', marginTop: '0.35rem' }}
                                    onClick={() => {
                                      setInboxOpen(false);
                                      setScreen('workspace');
                                      setLens(
                                        it.target_view === 'Strategies'
                                          ? 'routes'
                                          : it.target_view === 'Progress'
                                            ? 'proof'
                                            : 'activity',
                                      );
                                    }}
                                  >
                                    Inspect →
                                  </button>
                                )}
                              </div>
                            ))
                          )}
                        </motion.div>
                      ) : null}
                    </AnimatePresence>
                  </div>

                  <button
                    type="button"
                    className={`btn-icon${screen === 'settings' ? ' on' : ''}`}
                    title="Project settings ( , )"
                    onClick={() => setScreen((s) => (s === 'settings' ? 'workspace' : 'settings'))}
                  >
                    <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
                      <line x1="4" y1="6" x2="20" y2="6" />
                      <circle cx="9" cy="6" r="2" fill="var(--bg)" />
                      <line x1="4" y1="12" x2="20" y2="12" />
                      <circle cx="15" cy="12" r="2" fill="var(--bg)" />
                      <line x1="4" y1="18" x2="20" y2="18" />
                      <circle cx="11" cy="18" r="2" fill="var(--bg)" />
                    </svg>
                  </button>
                </div>
              </header>

              <div className={`scroll-body${screen === 'workspace' && (lens === 'overview' || lens === 'magi' || lens === 'board') ? ' full-h' : ''}`} ref={scrollBodyRef}>
                {project.controls?.quick?.quota_brakes?.hit && (
                  <div className="banner warn" role="status"><strong>Quota brake</strong> {project.controls.quick.quota_brakes.hit}
                    {' '}Change the threshold in Settings or wait for the weekly reset before continuing.</div>
                )}
                {project.telemetry?.quota && (project.telemetry.quota.waiting || project.meta.status === 'Usage limit') ? (
                  <EvaQuotaReestablishment
                    quota={project.telemetry.quota}
                    retry={<RetryQuota project={project} refresh={refreshProject} eva />}
                    waitingUntilTs={project.activity?.heartbeat?.waiting_until}
                    onStop={() => setStopTarget(project.meta)}
                  />
                ) : null}

                {project.controls.crash ? (
                  <div className="banner bad">
                    <div className="eva-banner-row">
                      <div className="eva-banner-af">
                        <EvaAlertFlash variant="emergency" word="EMERGENCY" jp="非常事態" speed={0.55} rate={2.4} contained />
                      </div>
                      <div className="eva-banner-content">
                        <div className="b-top">
                          <div>
                            <strong>Run crashed{project.controls.crash.stage ? ` during ${project.controls.crash.stage}` : ''}</strong>
                            <div className="b-sub">{project.controls.crash.reason}</div>
                          </div>
                          <div className="b-acts">
                            <button
                              type="button"
                              className="btn-pill"
                              onClick={() => {
                                setScreen('workspace');
                                setLens('activity');
                              }}
                            >
                              Inspect Activity
                            </button>
                          </div>
                        </div>
                        {project.controls.crash.tail ? (
                          <Accordion title="Pipeline log tail">
                            <pre className="mini-pre selectable">{project.controls.crash.tail}</pre>
                          </Accordion>
                        ) : null}
                      </div>
                    </div>
                  </div>
                ) : null}

                <Subprojects project={project} open={openProject} refresh={() => { refreshList(); refreshProject(); }}
 />
                {institution && screen === 'workspace' && lens !== 'research' &&
                  <ResearchStrip state={institution} running={project.meta.running} overview={lens === 'overview'}
                    open={() => setLens('research')} />}
                {project.controls.gate ? (
                  <div className="banner accent">
                    <div className="eva-banner-row">
                      <div className="eva-banner-af">
                        <EvaAlertFlash
                          variant="alert"
                          word="ALERT"
                          jp="警報"
                          tag={project.controls.gate.kind === 'revision' ? 'REVIEW' : project.controls.gate.kind === 'map' ? 'MAP GATE' : 'PLAN GATE'}
                          contained
                        />
                      </div>
                      <div className="eva-banner-content">
                        <div className="b-top">
                          <div>
                            <strong>
                              {project.controls.gate.kind === 'revision' ? 'Approval gate - referee feedback ready'
                            : project.controls.gate.kind === 'map'
                                ? 'Approval gate — strategy map ready'
                                : 'Approval gate — proof plan ready'}
                            </strong>
                            <div className="b-sub">{project.controls.gate.summary}</div>
                          </div>
                          <div className="b-acts">
                            <button
                              type="button"
                              className="btn-pill primary"
                              onClick={async () => {
                                await api.gateAction(project.meta.id, 'approve');
                                toast.success('Approved', { description: 'Resuming pipeline.' });
                                refreshProject();
                              }}
                            >
                              Approve & Continue
                            </button>
                            <button
                              type="button"
                              className="btn-pill accent"
                              onClick={async () => {
                                await api.gateAction(project.meta.id, 'auto');
                                toast.success('Automatic mode enabled', { description: 'Resuming uninterrupted.' });
                                refreshProject();
                              }}
                            >
                              Switch to Auto & Continue
                            </button>
                            <button
                              type="button"
                              className="btn-pill"
                              onClick={async () => {
                                await api.gateAction(project.meta.id, 'dismiss');
                                refreshProject();
                              }}
                            >
                              Dismiss
                            </button>
                          </div>
                        </div>
                        {project.controls.gate.plan_yaml ? (
                          <Accordion title="Preview proposed plan YAML">
                            <pre className="mini-pre selectable">{project.controls.gate.plan_yaml}</pre>
                          </Accordion>
                        ) : null}
                      </div>
                    </div>
                  </div>
                ) : null}

                {project.controls.pause ? (
                  <div className="banner warn">
                    <div className="eva-banner-row">
                      <div className="eva-banner-af">
                        <EvaAlertFlash variant="alert" word="ALERT" jp="警報" tag="CAUTION" contained />
                      </div>
                      <div className="eva-banner-content">
                        <div className="b-top">
                          <div>
                            <strong>Paused — strategy budget exhausted</strong>
                            <div className="b-sub">
                              <MathText text={project.controls.pause.reason || 'Grant more strategies, add guidance, or stop.'} />
                            </div>
                          </div>
                          <div className="b-acts">
                            <label className="mini-num">
                              <span>+Strategies</span>
                              <input
                                type="number"
                                min={0}
                                max={50}
                                value={pauseExtra}
                                onChange={(e) => setPauseExtra(Number(e.currentTarget.value))}
                              />
                            </label>
                            <button
                              type="button"
                              className="btn-pill primary"
                              onClick={async () => {
                                await api.pauseAction(project.meta.id, 'continue', pauseExtra, true);
                                refreshProject();
                              }}
                            >
                              Continue Run
                            </button>
                            <button
                              type="button"
                              className="btn-pill"
                              onClick={async () => {
                                await api.pauseAction(project.meta.id, 'stop');
                                refreshProject();
                              }}
                            >
                              Stop Here
                            </button>
                          </div>
                        </div>
                        {project.controls.pause.report_text ? (
                          <Accordion title="Exhaustion report">
                            <MathText text={project.controls.pause.report_text} block />
                          </Accordion>
                        ) : null}
                      </div>
                    </div>
                  </div>
                ) : null}

                {project.controls.give_up ? (
                  <div className="banner warn">
                    <div className="eva-banner-row">
                      <div className="eva-banner-af">
                        <EvaAlertFlash variant="alert" word="HALT" jp="中断" tag="GIVE UP" contained />
                      </div>
                      <div className="eva-banner-content">
                        <div className="b-top">
                          <div>
                            <strong>Stopped without proof — Regulator gave up</strong>
                            <div className="b-sub">
                              <MathText text={project.controls.give_up.reason} />
                            </div>
                          </div>
                          <div className="b-acts">
                            <label className="mini-num" title="Grant additional fresh-plan rewrites (REWRITE)">
                              <span>+Fresh plans</span>
                              <input
                                type="number"
                                min={1}
                                max={50}
                                value={giveUpExtra}
                                onChange={(e) => setGiveUpExtra(Math.max(1, Number(e.currentTarget.value) || 1))}
                              />
                            </label>
                            <button
                              type="button"
                              className="btn-pill"
                              onClick={() => {
                                setScreen('workspace');
                                setLens('board');
                                setChannel('strategist');
                                setTarget('strategist');
                                composerRef.current?.focusWith(`@${publicHandle('strategist')} `);
                              }}
                              title={`Queue a request for @${publicHandle('strategist')} when you continue`}
                            >
                              Prompt @{publicHandle('strategist')}
                            </button>
                            <button
                              type="button"
                              className="btn-pill primary"
                              disabled={overridingGiveUp}
                              onClick={async () => {
                                setOverridingGiveUp(true);
                                try {
                                  const res = await api.overrideGiveUp(project.meta.id, giveUpExtra);
                                  toast.success(`Continuing at Plan ${res.next_attempt}`, {
                                    description: `Fresh-plan budget raised to ${res.max_decompositions}. Previous work preserved.`,
                                  });
                                  refreshProject();
                                  refreshList();
                                } catch (e: any) {
                                  toast.error('Could not override Give Up', { description: e.message });
                                } finally {
                                  setOverridingGiveUp(false);
                                }
                              }}
                            >
                              {overridingGiveUp ? 'Launching…' : 'Override Give Up & Continue'}
                            </button>
                          </div>
                        </div>
                        {project.controls.give_up.failure_analysis ? (
                          <Accordion title="Failure analysis">
                            <MathText text={project.controls.give_up.failure_analysis} block />
                          </Accordion>
                        ) : null}
                      </div>
                    </div>
                  </div>
                ) : null}

                {screen === 'settings' ? (
                  <SettingsView
                    mode="project"
                    prefs={prefs}
                    project={project}
                    defaults={defaults}
                    onPrefChange={updatePrefs}
                    onRefresh={() => {
                      refreshProject();
                      refreshList();
                    }}
                    onOpenProject={openProject}
                    onCheckpointRestored={() =>
                      fireAlert({ variant: 'danger', word: 'DANGER', jp: '危険', tag: 'PURGE', speed: 0.22, rate: 2.0, duration: 2000 })
                    }
                  />
                ) : lens === 'research' && institution ? (
                  <Institution key={project.meta.id} project={project} openProject={openProject}
                    refresh={() => { refreshList(); refreshProject(); }} onBoard={() => setLens('board')} />
                ) : lens === 'overview' ? (
                  <OverviewView project={project} onOpenProof={() => setLens('proof')} onOpenMagi={() => setLens('magi')} onSteer={steer} />
                ) : lens === 'magi' ? (
                  <MagiView
                    project={project}
                    onRefresh={() => {
                      refreshProject();
                      refreshList();
                    }}
                    onOpenRoutes={() => setLens('routes')}
                  />
                ) : lens === 'routes' ? (
                  <RoutesView
                    routes={project.routes}
                    onSteer={steer}
                    project={project}
                    onOpenProject={openProject}
                    refresh={() => {
                      refreshProject();
                      refreshList();
                    }}
                  />
                ) : lens === 'proof' ? (
                  <ProofView projectId={project.meta.id} proof={project.proof} />
                ) : lens === 'board' ? (
                  <BoardView
                    key={project.meta.id}
                    projectId={project.meta.id}
                    activity={project.activity}
                    mentions={project.controls.mentions}
                    onRefresh={refreshProject}
                    project={project}
                  />
                ) : (
                  <ActivityView key={project.meta.id} onConnect={role => {
                    setChannel(role);
                    if (!['all','human','orchestrator'].includes(role)) {
                      setTarget(role === 'literature' ? 'literature_survey' : role === 'summary' ? 'proof_summary' : role);
                    }
                    setLens('board');
                  }} projectId={project.meta.id} activity={project.activity} project={project} />
                )}
              </div>

              <ComposerDock
                ref={composerRef}
                mode="project"
                project={project}
                defaultsQuick={defaults?.quick}
                draftText={draftPrompt}
                onDraftChange={setDraftPrompt}
                onCreated={openProject}
                onRefresh={() => {
                  refreshProject();
                  refreshList();
                }}
                onOpenSettings={() => setScreen('settings')}
                onStop={() => setStopTarget(project.meta)}
              />

              <EvaTicker project={project} running={!!project.meta.running} />
            </>
          )}
        </main>
      </div>

      {stopTarget && stopTarget.id === project?.meta?.id &&
        stopTarget.run_pid === project.meta.run_pid && stopTarget.pending_stop === project.meta.pending_stop && (
        <StopDialog target={project.meta} close={() => setStopTarget(null)}
          onImmediate={() => fireAlert({ variant: 'emergency', duration: 2000 })}
          refresh={() => { refreshProject(); refreshList(); }} />
      )}
      <Toaster
        theme={prefs.theme}
        position="bottom-right"
        richColors
        offset={{ bottom: 168, right: 20 }}
        toastOptions={{
          style: {
            background: 'var(--surface)',
            border: '1px solid var(--border)',
            color: 'var(--text)',
            fontFamily: 'var(--font-body)',
          },
        }}
      />
      {alertFlash ? (
        <EvaAlertFlash
          key={alertFlash.key}
          variant={alertFlash.variant}
          word={alertFlash.word}
          jp={alertFlash.jp}
          tag={alertFlash.tag}
          speed={alertFlash.speed}
          rate={alertFlash.rate}
          duration={alertFlash.duration}
          open
          onDone={dismissAlert}
        />
      ) : null}
    </MotionConfig>
    </SkinContext.Provider>
  );
}
