import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { AnimatePresence, MotionConfig, motion } from 'motion/react';
import { Toaster, toast } from 'sonner';
import { api, connectWs, type ProjectSummary } from './lib/api';
import { useSlidingPill } from './lib/useSlidingPill';
import { Accordion } from './lib/components/Accordion';
import { MathText } from './lib/components/MathText';
import { ComposerDock, type ComposerDockHandle } from './lib/components/ComposerDock';
import { OverviewView } from './lib/views/OverviewView';
import { MagiView } from './lib/views/MagiView';
import { RoutesView } from './lib/views/RoutesView';
import { ProofView } from './lib/views/ProofView';
import { AgentCouncil } from './lib/eva/AgentCouncil';
import { BoardView } from './lib/views/BoardView';
import { ActivityView } from './lib/views/ActivityView';
import { SettingsView, type Prefs } from './lib/views/SettingsView';
import { EvaStatusPlate } from './lib/eva/EvaStatusPlate';
import { EvaTicker } from './lib/eva/EvaTicker';
import { magiDisplayText } from './lib/magi';

const LENSES = [
  { id: 'overview', label: 'Overview' },
  { id: 'magi', label: 'MAGI' },
  { id: 'committee', label: 'Committee' },
  { id: 'routes', label: 'Routes' },
  { id: 'proof', label: 'Proof' },
  { id: 'board', label: 'Board' },
  { id: 'activity', label: 'Activity' },
] as const;

type LensId = (typeof LENSES)[number]['id'];

const POP_MOTION = {
  initial: { opacity: 0, y: -4, scale: 0.97 },
  animate: { opacity: 1, y: 0, scale: 1 },
  exit: { opacity: 0, y: -4, scale: 0.97 },
  transition: { duration: 0.16, ease: [0.22, 1, 0.36, 1] as const },
};

export default function App() {
  const [projectsList, setProjectsList] = useState<ProjectSummary[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [project, setProject] = useState<any>(null);
  const [defaults, setDefaults] = useState<any>(null);
  const [prefs, setPrefs] = useState<Prefs>({ ui_scale: 1, theme: 'dark', motion: 'on' });

  const [screen, setScreen] = useState<'workspace' | 'settings' | 'defaults'>('workspace');
  const [hideProjects,setHideProjects] = useState(false);
  const [hideDock,setHideDock] = useState(false);
  const [channel, setChannel] = useState('');
  const [lens, setLens] = useState<LensId>('overview');

  const [search, setSearch] = useState('');
  const [filter, setFilter] = useState<'all' | 'running' | 'open' | 'proved'>('all');

  const [inboxOpen, setInboxOpen] = useState(false);
  const [extOpen, setExtOpen] = useState(false);
  const [extPath, setExtPath] = useState('');
  const [titleDraft, setTitleDraft] = useState('');
  const [editingTitle, setEditingTitle] = useState(false);
  const [pauseExtra, setPauseExtra] = useState(3);
  const [inboxReplies, setInboxReplies] = useState<Record<number, string>>({});
  const [draftPrompt, setDraftPrompt] = useState('');

  const searchRef = useRef<HTMLInputElement | null>(null);
  const composerRef = useRef<ComposerDockHandle | null>(null);
  const scrollBodyRef = useRef<HTMLDivElement | null>(null);
  const activeIdRef = useRef<string | null>(null);
  activeIdRef.current = activeId;

  const filterPillRef = useSlidingPill(filter);

  const applyPrefs = useCallback((p: Prefs) => {
    setPrefs(p);
    document.documentElement.style.setProperty('--ui', String(p.ui_scale));
    document.documentElement.dataset.theme = p.theme;
    document.documentElement.dataset.motion = p.motion;
  }, []);

  const updatePrefs = useCallback(
    async (patch: Partial<Prefs>) => {
      setPrefs((prev) => {
        const next = { ...prev, ...patch };
        document.documentElement.style.setProperty('--ui', String(next.ui_scale));
        document.documentElement.dataset.theme = next.theme;
        document.documentElement.dataset.motion = next.motion;
        return next;
      });
      try {
        applyPrefs(await api.putPrefs(patch));
      } catch {
        /* ignore */
      }
    },
    [applyPrefs],
  );

  const refreshList = useCallback(async () => {
    try {
      const res = await api.listProjects();
      setProjectsList(res.projects);
    } catch {
      /* ignore */
    }
  }, []);

  const refreshProject = useCallback(async (id?: string | null) => {
    const target = id !== undefined ? id : activeIdRef.current;
    if (!target) {
      setProject(null);
      return;
    }
    try {
      const snap = await api.getProject(target);
      if (activeIdRef.current === target) {
        setProject(snap);
        if (document.activeElement?.id !== 'inline-title') {
          setTitleDraft(snap.meta.name);
        }
      }
    } catch {
      /* ignore */
    }
  }, []);

  const refreshDefaults = useCallback(async () => {
    try {
      setDefaults(await api.getDefaults());
    } catch {
      /* ignore */
    }
  }, []);

  const openProject = useCallback(
    async (id: string | null) => {
      setActiveId(id);
      activeIdRef.current = id;
      setScreen('workspace');
      setLens('overview');
      setInboxOpen(false);
      setDraftPrompt('');
      if (id) {
        await refreshProject(id);
      } else {
        setProject(null);
      }
    },
    [refreshProject],
  );

  // Initial load + live WebSocket
  useEffect(() => {
    api.getPrefs().then(applyPrefs).catch(() => {});
    refreshList();
    refreshDefaults();
    const closeWs = connectWs(() => {
      refreshList();
      if (activeIdRef.current) refreshProject(activeIdRef.current);
    });
    return () => closeWs();
  }, [applyPrefs, refreshList, refreshDefaults, refreshProject]);

  // Reset scroll to top on view or project change
  useEffect(() => {
    scrollBodyRef.current?.scrollTo({ top: 0 });
  }, [lens, screen, activeId]);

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
      } else if (activeIdRef.current && e.key >= '1' && e.key <= String(LENSES.length)) {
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
  }, []);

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
      toast.success('Reply sent', { description: `Delivered to @${recipient}.` });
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
    <MotionConfig reducedMotion={prefs.motion === 'off' ? 'always' : 'user'}>
      <div className="shell" data-hide-projects={hideProjects} data-hide-dock={hideDock}>
        <aside className="sidebar">
          <div className="sb-top">
            <div className="eva-brand-block">
              <div className="eva-brand-eyebrow">NERV // MAGI-01</div>
              <div className="eva-brand-row">
                <div className="brand">QED</div>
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
                return (
                  <button key={p.id} type="button" className={`prow${on ? ' on' : ''}`} onClick={() => openProject(p.id)} title={p.name}>
                    <div className="prow-name">
                      {p.running ? <span className="spin" style={{ width: '0.65rem', height: '0.65rem' }} /> : null}
                      <span className="prow-title">
                        <MathText text={p.name} />
                      </span>
                    </div>
                    <div className="prow-meta">
                      {p.status}
                      {p.ago ? ` · ${p.ago}` : ''}
                    </div>
                  </button>
                );
              })
            )}
          </div>

          <div className="sb-foot">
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
                  <div className="hero-eyebrow">NERV CENTRAL DOGMA // THEOREM HARNESS</div>
                  <h1>QED</h1>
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
              <header className="topbar">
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
                    {LENSES.map((item, i) => (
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
                                      placeholder={`Reply to @${it.from}…`}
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
                {project.telemetry?.quota?.waiting ? (
                  <div className="banner warn">
                    <div className="b-top">
                      <div>
                        <strong>
                          QUOTA WAIT — {project.telemetry.quota.provider ? `${project.telemetry.quota.provider.toUpperCase()} ` : ''}limit reached
                          {project.telemetry.quota.until_hm ? ` (auto-resumes at ${project.telemetry.quota.until_hm})` : ''}
                        </strong>
                        <div className="b-sub">
                          Agents are paused and will resume automatically once quota refills
                          {project.telemetry.quota.remaining_text ? ` (~${project.telemetry.quota.remaining_text} remaining)` : ''}.
                          {project.telemetry.quota.message ? ` ${project.telemetry.quota.message}` : ''}
                        </div>
                      </div>
                    </div>
                  </div>
                ) : null}

                {project.controls.crash ? (
                  <div className="banner bad">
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
                ) : null}

                {project.controls.gate ? (
                  <div className="banner accent">
                    <div className="b-top">
                      <div>
                        <strong>
                          {project.controls.gate.kind === 'map'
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
                ) : null}

                {project.controls.pause ? (
                  <div className="banner warn">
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
                  />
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
                ) : lens === 'committee' ? (
                  <AgentCouncil key={project.meta.id} projectId={project.meta.id}
                    agents={project.activity?.agents ?? []} messages={project.activity?.messages ?? []}
                    pendingReplies={project.activity?.pending_replies ?? []}
                    mentions={project.controls.mentions} channel={channel} select={setChannel}
                    onRefresh={refreshProject} />
                ) : lens === 'routes' ? (
                  <RoutesView routes={project.routes} onSteer={steer} />
                ) : lens === 'proof' ? (
                  <ProofView projectId={project.meta.id} proof={project.proof} />
                ) : lens === 'board' ? (
                  <BoardView
                    projectId={project.meta.id}
                    activity={project.activity}
                    mentions={project.controls.mentions}
                    onRefresh={refreshProject}
                  />
                ) : (
                  <ActivityView key={project.meta.id} onConnect={role => {
                    setChannel(role);
                    setLens('committee');
                  }} projectId={project.meta.id} activity={project.activity} />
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
              />

              <EvaTicker project={project} running={!!project.meta.running} />
            </>
          )}
        </main>
      </div>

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
    </MotionConfig>
  );
}
