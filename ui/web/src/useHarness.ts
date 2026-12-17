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
  const [activeId, setActiveId] = useState<string | null>(null);
  const [project, setProject] = useState<any>(null);
  const [defaults, setDefaults] = useState<any>(null);
  const [prefs, setPrefs] = useState<Prefs>({ ui_scale: 1, theme: 'dark', motion: 'on' });

  const [screen, setScreen] = useState<'workspace' | 'settings' | 'defaults'>('workspace');
  const [lens, setLens] = useState<LensId>('overview');

  const hybrid = !!project?.controls?.institution;
  useEffect(() => {
    if (!hybrid && lens === 'research') setLens('overview');
  }, [hybrid, lens]);

  const [search, setSearch] = useState('');
  const [filter, setFilter] = useState<'all' | 'running' | 'open' | 'proved'>('all');

  const [inboxOpen, setInboxOpen] = useState(false);
  const [titleDraft, setTitleDraft] = useState('');
  const [pauseExtra, setPauseExtra] = useState(3);
  const [inboxReplies, setInboxReplies] = useState<Record<number, string>>({});
  const [draftPrompt, setDraftPrompt] = useState('');
  const activeIdRef = useRef<string | null>(null);
  activeIdRef.current = activeId;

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
    } catch {
      /* ignore */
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
      const snap = await api.getProject(target);
      if (activeIdRef.current === target && order > applied.current.project) {
        applied.current.project = order;
        toast.dismiss('stale-project');
        labelActivity(snap.activity);
        setProject(snap);
        if (document.activeElement?.id !== 'inline-title') {
          setTitleDraft(snap.meta.name);
        }
      }
    } catch {
      if (activeIdRef.current === target && order > applied.current.project) {
        toast.warning('Connection lost. Activity shows the last known state.', {
          id: 'stale-project', duration: Infinity, dismissible: false,
        });
      }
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
      toast.dismiss('stale-project');
      if (activeIdRef.current !== id) setProject(null);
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
    projectsList, activeId, setActiveId, activeIdRef, project, setProject, defaults, prefs, ready,
    screen, setScreen, lens, setLens, search, setSearch, filter, setFilter, inboxOpen, setInboxOpen,
    titleDraft, setTitleDraft, pauseExtra, setPauseExtra, inboxReplies, setInboxReplies,
    draftPrompt, setDraftPrompt, refreshList, refreshProject, refreshDefaults, openProject, updatePrefs,
  };
}
export type HarnessSession = ReturnType<typeof useHarness>;
