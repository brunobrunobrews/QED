import { useCallback, useEffect, useRef, useState } from 'react';
import { api, connectWs, type ProjectSummary } from './lib/api';
import type { Prefs } from './lib/views/SettingsView';

type LensId = 'overview' | 'routes' | 'proof' | 'activity' | 'board' | 'magi';

// Owned above both themes so a theme change never reconnects the socket or reloads a run.
export function useHarness() {
  const [projectsList, setProjectsList] = useState<ProjectSummary[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [project, setProject] = useState<any>(null);
  const [defaults, setDefaults] = useState<any>(null);
  const [prefs, setPrefs] = useState<Prefs>({ ui_scale: 1, theme: 'dark', motion: 'on' });

  const [screen, setScreen] = useState<'workspace' | 'settings' | 'defaults'>('workspace');
  const [lens, setLens] = useState<LensId>('overview');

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

  return {
    projectsList, activeId, setActiveId, activeIdRef, project, setProject, defaults, prefs, ready,
    screen, setScreen, lens, setLens, search, setSearch, filter, setFilter, inboxOpen, setInboxOpen,
    titleDraft, setTitleDraft, pauseExtra, setPauseExtra, inboxReplies, setInboxReplies,
    draftPrompt, setDraftPrompt, refreshList, refreshProject, refreshDefaults, openProject, updatePrefs,
  };
}
export type HarnessSession = ReturnType<typeof useHarness>;
