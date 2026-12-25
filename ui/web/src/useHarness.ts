import { useCallback, useEffect, useRef, useState } from 'react';
import { api, connectWs, type ProjectSummary } from './lib/api';
import { labelActivity } from './lib/activityAssignments';
import { toast } from 'sonner';
import type { Prefs } from './lib/views/SettingsView';
import { useRunSounds } from './lib/runSounds';
import { useRunNotices } from './lib/runNotices';

type LensId = 'research' | 'overview' | 'routes' | 'proof' | 'activity' | 'board' | 'magi';

// Owned above both themes so a theme change never reconnects the socket or reloads a run.
export function useHarness() {
  const [projectsList, setProjectsList] = useState<ProjectSummary[]>([]);
  const [listLoaded, setListLoaded] = useState(false);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [project, setProject] = useState<any>(null);
  const [loadingProject, setLoadingProject] = useState(false);
  const [defaults, setDefaults] = useState<any>(null);
  const [prefs, setPrefs] = useState<Prefs>({ ui_scale: 1, theme: 'dark', motion: 'on' });

  const [screen, setScreen] = useState<'workspace' | 'settings' | 'defaults'>('workspace');
  const [lens, setLens] = useState<LensId>('overview');

  const hybrid = !!project?.controls?.institution;
  const hideRoutes = project?.meta?.harness_mode === 'hybrid' && !project?.routes?.has_map;
  useEffect(() => {
    if (!hybrid && lens === 'research') setLens('overview');
    if (hideRoutes && lens === 'routes') setLens('overview');
  }, [hybrid, hideRoutes, lens]);

  const [search, setSearch] = useState('');
  const [filter, setFilter] = useState<'all' | 'running' | 'open' | 'proved'>('all');

  const [inboxOpen, setInboxOpen] = useState(false);
  const [titleDraft, setTitleDraft] = useState('');
  const [pauseExtra, setPauseExtra] = useState(3);
  const [inboxReplies, setInboxReplies] = useState<Record<number, string>>({});
  const [draftPrompt, setDraftPrompt] = useState('');
  const activeIdRef = useRef<string | null>(null);
  activeIdRef.current = activeId;
  const lensRef = useRef(lens);
  lensRef.current = lens;

  const [ready, setReady] = useState(false);
  const applyPrefs = useCallback((p: Prefs) => {
    setPrefs(p);
    setReady(true);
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

  const sequence = useRef(0);
  const applied = useRef({ list: 0, project: 0 });
  const refreshList = useCallback(async () => {
    try {
      const order = ++sequence.current;
      const res = await api.listProjects();
      if (order <= applied.current.list) return;
      applied.current.list = order;
      setProjectsList(res.projects);
      setListLoaded(true);
    } catch {
      setListLoaded(true);
    }
  }, []);

  const refreshProject = useCallback(async (id?: string | null) => {
    const order = ++sequence.current;
    const target = id !== undefined ? id : activeIdRef.current;
    if (!target) {
      setProject(null);
      return;
    }
    try {
      const snap = await api.getProject(target, lensRef.current);
      if (activeIdRef.current === target && order > applied.current.project) {
        applied.current.project = order;
        toast.dismiss('stale-project');
        labelActivity(snap.activity);
        // Only Activity and Board receive the long histories. Keep the last ones for a quick return.
        setProject((prev: any) => prev?.meta.id !== snap.meta.id ? snap : {
          ...snap,
          activity: { flowActions: prev.activity?.flowActions, flowHistory: prev.activity?.flowHistory, ...snap.activity },
        });
        setLoadingProject(false);
        if (document.activeElement?.id !== 'inline-title') {
          setTitleDraft(snap.meta.name);
        }
      }
    } catch {
      if (activeIdRef.current === target && order > applied.current.project) {
        setLoadingProject(false);
        toast.warning('Connection lost. Activity shows the last known state.', {
          id: 'stale-project', duration: Infinity, dismissible: false,
        });
      }
    }
  }, []);

  useEffect(() => {
    if (lens === 'activity' || lens === 'board') void refreshProject();
  }, [lens, refreshProject]);

  const refreshDefaults = useCallback(async () => {
    try {
      setDefaults(await api.getDefaults());
    } catch {
      /* ignore */
    }
  }, []);

  const openProject = useCallback(
    async (id: string | null) => {
      toast.dismiss('stale-project');
      const switching = activeIdRef.current !== id;
      if (switching) setProject(null);
      setActiveId(id);
      activeIdRef.current = id;
      setScreen('workspace');
      setLens('overview');
      lensRef.current = 'overview';
      setInboxOpen(false);
      setDraftPrompt('');
      if (id) {
        if (switching) setLoadingProject(true);
        await refreshProject(id);
      } else {
        setLoadingProject(false);
        setProject(null);
      }
    },
    [refreshProject],
  );

  // Initial load + live WebSocket
  useEffect(() => {
    api.getPrefs().then(applyPrefs).catch(() => {});
    refreshDefaults();
    // Bursts of file changes can arrive faster than a large project snapshot.
    // Keep one background refresh in flight and one trailing update.
    let busy = false, pending = false, disposed = false;
    let trailing: number | undefined;
    const sync = () => {
      if (disposed || document.hidden) return;
      if (busy) { pending = true; return; }
      window.clearTimeout(trailing);
      pending = false;
      busy = true;
      void Promise.all([refreshList(), activeIdRef.current ? refreshProject() : undefined]).finally(() => {
        busy = false;
        if (pending && !disposed) trailing = window.setTimeout(sync, 400);
      });
    };
    sync();
    const closeWs = connectWs(sync);
    const timer = window.setInterval(sync, 15000);
    document.addEventListener('visibilitychange', sync);
    window.addEventListener('focus', sync);
    return () => {
      disposed = true;
      window.clearTimeout(trailing);
      closeWs();
      window.clearInterval(timer);
      document.removeEventListener('visibilitychange', sync);
      window.removeEventListener('focus', sync);
    };
  }, [applyPrefs, refreshList, refreshDefaults, refreshProject]);

  useRunSounds(projectsList, project, ready && prefs.sounds !== 'off');
  useRunNotices(projectsList, ready && prefs.notify === 'on', (id) => { void openProject(id); });

  return {
    projectsList, listLoaded, activeId, setActiveId, activeIdRef, project, setProject, loadingProject, defaults, prefs, ready,
    screen, setScreen, lens, setLens, search, setSearch, filter, setFilter, inboxOpen, setInboxOpen,
    titleDraft, setTitleDraft, pauseExtra, setPauseExtra, inboxReplies, setInboxReplies,
    draftPrompt, setDraftPrompt, refreshList, refreshProject, refreshDefaults, openProject, updatePrefs,
  };
}
export type HarnessSession = ReturnType<typeof useHarness>;
