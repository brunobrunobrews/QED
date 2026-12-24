import { Institution, ResearchStrip, pendingCount } from './lib/components/ResearchView';
import { RetryQuota } from './lib/components/RetryQuota';
import { Subprojects } from './lib/components/Subprojects';
import { StopDialog, type StopTarget } from './lib/components/StopDialog';
import type { HarnessSession } from './useHarness';
import { ThemeSwitch } from './ThemeSwitch';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { AnimatePresence, MotionConfig, motion } from 'motion/react';
import { Toaster, toast } from 'sonner';
import { api } from './lib/api';
import { useSlidingPill } from './lib/useSlidingPill';
import { Accordion } from './lib/components/Accordion';
import { MathText } from './lib/components/MathText';
import { SidebarListSkeleton, WorkspaceSkeleton } from './lib/components/Skeleton';
import { ComposerDock, type ComposerDockHandle } from './lib/components/ComposerDock';
import { OverviewView } from './lib/views/OverviewView';
import { RoutesView } from './lib/views/RoutesView';
import { ProofView } from './lib/views/ProofView';
import { ActivityView } from './lib/views/ActivityView';
import { BoardView } from './lib/views/BoardView';
import { SettingsView } from './lib/views/SettingsView';
import { lead, publicHandle, roleName, setNameMode } from './lib/roles';

const LENSES = [
  { id: 'overview', label: 'Overview' },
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

function statusTone(stt: string): string {
  if (stt === 'Complete' || stt === 'Proof verified') return 'ok';
  if (stt === 'Running' || stt === 'Waiting' || stt === 'Awaiting approval') return 'accent';
  if (stt === 'Paused' || stt === 'Waiting for quota' || stt === 'Usage limit') return 'warn';
  if (stt === 'Failed') return 'bad';
  return '';
}

export default function App({session}: {session: HarnessSession}) {
  const {
    projectsList, listLoaded, activeId, setActiveId, activeIdRef, project, setProject, loadingProject, defaults, prefs, ready,
    screen, setScreen, lens, setLens, search, setSearch, filter, setFilter, inboxOpen, setInboxOpen,
    titleDraft, setTitleDraft, pauseExtra, setPauseExtra, inboxReplies, setInboxReplies,
    draftPrompt, setDraftPrompt, refreshList, refreshProject, refreshDefaults, openProject, updatePrefs,
  } = session;
  const [stopTarget, setStopTarget] = useState<StopTarget | null>(null);
  const [extOpen, setExtOpen] = useState(false);
  const [extPath, setExtPath] = useState('');
  const [editingTitle, setEditingTitle] = useState(false);
  const [giveUpExtra, setGiveUpExtra] = useState(5);
  const [overridingGiveUp, setOverridingGiveUp] = useState(false);
  const searchRef = useRef<HTMLInputElement | null>(null);
  const composerRef = useRef<ComposerDockHandle | null>(null);
  const institution = project?.controls?.institution;
  setNameMode(project?.controls?.quick?.harness_mode);
  const showResearch = !!institution;
  const showRoutes = !(project?.meta?.harness_mode === 'hybrid' && !project?.routes?.has_map);
  const visibleLenses = useMemo(
    () => LENSES.filter((item) => (item.id !== 'research' || showResearch) && (item.id !== 'routes' || showRoutes)),
    [showResearch, showRoutes],
  );
  const scrollBodyRef = useRef<HTMLDivElement | null>(null);
  const filterPillRef = useSlidingPill(filter);
  const lensPillRef = useSlidingPill(screen === 'workspace' ? lens : '');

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
        searchRef.current?.focus();
        searchRef.current?.select();
      } else if (activeIdRef.current && e.key >= '1' && e.key <= String(visibleLenses.length)) {
        e.preventDefault();
        setScreen('workspace');
        setLens(visibleLenses[Number(e.key) - 1].id);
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
  }, [visibleLenses]);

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
    composerRef.current?.focusWith(prompt);
  }, []);

  return (
    <MotionConfig reducedMotion={prefs.motion === 'off' ? 'always' : 'user'}>
      <div className="shell">
        <aside className="sidebar">
          <div className="sb-top">
            <div className="brand">QED</div>
            <button type="button" className="btn-pill" style={{ width: '100%' }} onClick={() => openProject(null)}>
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
            {!listLoaded ? (
              <SidebarListSkeleton />
            ) : !filteredProjects.length ? (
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
          ) : activeId && (!project || loadingProject) ? (
            <WorkspaceSkeleton title={projectsList.find((p) => p.id === activeId)?.name} />
          ) : !activeId || !project ? (
            <>
              <div className="hero-wrap">
                <div className="hero">
                  <h1>QED</h1>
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
                <div className="tb-left">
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
                  <span className={`badge tb-status ${statusTone(project.meta.status)}`}>
                    <i />
                    {project.meta.status}
                  </span>
                </div>

                <nav className="tb-center" aria-label="Workspace views">
                  <div className="seg-track" ref={lensPillRef}>
                    {visibleLenses.map((item, i) => (
                      <button
                        key={item.id}
                        type="button"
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
                        <span key={idx} className="av" style={{ background: av.color }} title={av.name}>
                          {av.initial}
                        </span>
                      ))}
                      {activeAvatars.length > 4 ? <span className="av more">+{activeAvatars.length - 4}</span> : null}
                    </div>
                  ) : null}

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
                                      placeholder={`Reply to ${roleName(it.from)}…`}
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

              <div className={`scroll-body${screen === 'workspace' && (lens === 'overview' || lens === 'board') ? ' full-h' : ''}`} ref={scrollBodyRef}>
                <Subprojects project={project} open={openProject} refresh={() => { refreshList(); refreshProject(); }}
 />
                {project.controls?.quick?.quota_brakes?.hit && (
                  <div className="banner warn" role="status"><strong>Quota brake</strong> {project.controls.quick.quota_brakes.hit}
                    {' '}Change the threshold in Settings or wait for the weekly reset before continuing.</div>
                )}
                {project.telemetry?.quota && (project.telemetry.quota.waiting || project.meta.status === 'Usage limit') ? (
                  <div className="banner warn">
                    <div className="b-top">
                      <div>
                        <strong>
                          Waiting for {project.telemetry.quota.provider ? `${project.telemetry.quota.provider} ` : ''}quota reset
                          {project.telemetry.quota.until_hm ? ` (${project.telemetry.quota.until_hm})` : ''}
                        </strong>
                        <div className="b-sub">
                          Agents are paused and will resume automatically once the limit resets
                          {project.telemetry.quota.remaining_text ? ` (~${project.telemetry.quota.remaining_text} remaining)` : ''}.
                          {project.telemetry.quota.message ? ` ${project.telemetry.quota.message}` : ''}
                        </div>
                      </div>
                      <div className="b-acts">
                        <RetryQuota project={project} refresh={refreshProject} />
                        <button
                          type="button"
                          className="btn-pill danger"
                          aria-haspopup="dialog"
                          onClick={() => setStopTarget(project.meta)}
                        >
                          Stop...
                        </button>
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

                {institution && screen === 'workspace' && lens !== 'research' &&
                  <ResearchStrip state={institution} running={project.meta.running} overview={lens === 'overview'}
                    open={() => setLens('research')} />}
                {project.controls.gate ? (
                  <div className="banner accent">
                    <div className="b-top">
                      <div>
                        <strong>
                          {project.controls.gate.kind === 'revision' ? 'Approval gate - referee feedback ready'
                            : project.controls.gate.kind === 'experiment' ? 'Approval gate - research assignment'
                            : project.controls.gate.kind === 'family_release' ? 'Family ' + lead() + ' · End this delegation?'
                            : project.controls.gate.kind === 'exchange' ? 'Approval gate - revisit a strategy'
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
                            toast.success('Approved', { description: project.controls.gate.kind === 'family_release'
                              ? 'Closing the child safely. The parent will continue without assuming the claim.' : 'Resuming pipeline.' });
                            refreshProject();
                          }}
                        >
                          {project.controls.gate.kind === 'family_release' ? 'Approve release' : 'Approve & Continue'}
                        </button>
                        {project.controls.gate.kind !== 'family_release' && <button
                          type="button"
                          className="btn-pill accent"
                          onClick={async () => {
                            await api.gateAction(project.meta.id, 'auto');
                            toast.success('Automatic mode enabled', { description: 'Resuming uninterrupted.' });
                            refreshProject();
                          }}
                        >
                          Switch to Auto & Continue
                        </button>}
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
                        <strong>{project.controls.quick.quota_only ? 'Paused — no eligible strategy' : 'Paused — strategy budget exhausted'}</strong>
                        <div className="b-sub">
                          <MathText text={project.controls.pause.reason || 'Request another route, add guidance, or stop.'} />
                        </div>
                      </div>
                      <div className="b-acts">
                        {!project.controls.quick.quota_only && <label className="mini-num">
                          <span>+Strategies</span>
                          <input
                            type="number"
                            min={0}
                            max={50}
                            value={pauseExtra}
                            onChange={(e) => setPauseExtra(Number(e.currentTarget.value))}
                          />
                        </label>}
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

                {project.controls.give_up ? (
                  <div className="banner warn">
                    <div className="b-top">
                      <div>
                        <strong>Stopped without proof — Regulator gave up</strong>
                        <div className="b-sub">
                          <MathText text={project.controls.give_up.reason} />
                        </div>
                      </div>
                      <div className="b-acts">
                        {!project.controls.quick.quota_only && <label className="mini-num" title="Grant additional fresh-plan rewrites (REWRITE)">
                          <span>+Fresh plans</span>
                          <input
                            type="number"
                            min={1}
                            max={50}
                            value={giveUpExtra}
                            onChange={(e) => setGiveUpExtra(Math.max(1, Number(e.currentTarget.value) || 1))}
                          />
                        </label>}
                        <button
                          type="button"
                          className="btn-pill"
                          onClick={() => {
                            setScreen('workspace');
                            setLens('board');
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
                                description: project.controls.quick.quota_only ? `Continuing under ${lead()} review. Previous work preserved.` : `Fresh-plan budget raised to ${res.max_decompositions}. Previous work preserved.`,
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
                ) : lens === 'research' && institution ? (
                  <Institution key={project.meta.id} project={project} openProject={openProject}
                    refresh={() => { refreshList(); refreshProject(); }} onBoard={() => setLens('board')} />
                ) : lens === 'overview' ? (
                  <OverviewView project={project} onOpenProof={() => setLens('proof')} onSteer={steer} />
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
                    projectId={project.meta.id}
                    activity={project.activity}
                    mentions={project.controls.mentions}
                    onRefresh={refreshProject}
                    project={project}
                  />
                ) : (
                  <ActivityView projectId={project.meta.id} activity={project.activity} project={project} />
                )}
              </div>

              <ComposerDock
                ref={composerRef}
                mode="project"
                onStop={() => setStopTarget(project.meta)}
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
            </>
          )}
        </main>
      </div>

      {stopTarget && stopTarget.id === project?.meta?.id &&
        stopTarget.run_pid === project.meta.run_pid && stopTarget.pending_stop === project.meta.pending_stop && (
        <StopDialog target={project.meta} close={() => setStopTarget(null)}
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
    </MotionConfig>
  );
}
