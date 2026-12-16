import { useEffect, useRef } from 'react';
import type { ProjectSummary } from './api';

/**
 * Desktop notifications, kept scarce: only the moments that need you or end a run,
 * and only while QED is not the window in front. Never one per message or per stage.
 */
export function notificationsSupported() {
  return typeof window !== 'undefined' && 'Notification' in window;
}

export function notificationPermission(): NotificationPermission | 'unsupported' {
  return notificationsSupported() ? Notification.permission : 'unsupported';
}

/** Ask the browser (must follow a click). True when notifications may be shown. */
export async function askNotificationPermission(): Promise<boolean> {
  if (!notificationsSupported()) return false;
  if (Notification.permission === 'granted') return true;
  if (Notification.permission === 'denied') return false;
  try {
    return (await Notification.requestPermission()) === 'granted';
  } catch {
    return false;
  }
}

interface Notice { title: string; body: string }

/** The notice for a status change, or null when it isn't worth interrupting for. */
export function noticeFor(project: ProjectSummary, from: string, to: string): Notice | null {
  if (from === to) return null;
  const name = project.name || 'A project';
  const sub = project.parent ? 'Subproject' : 'Project';
  if (project.group === 'proved' && !project.parent && (to === 'Proof verified' || to === 'Complete')) {
    return { title: 'Theorem proved', body: name };
  }
  if (to === 'Awaiting approval') return { title: `${sub} needs your approval`, body: name };
  if (to === 'Paused') return { title: `${sub} paused for you`, body: `${name}: its strategy budget is spent.` };
  if (from === 'Running' || from === 'Waiting' || from === 'Waiting for quota') {
    if (to === 'Failed') return { title: `${sub} failed`, body: name };
    if (to === 'Usage limit') return { title: `${sub} stopped at the usage limit`, body: name };
    if (to === 'No proof') return { title: `${sub} finished without a proof`, body: name };
  }
  return null;
}

/** Watches the project list and notifies on the changes `noticeFor` keeps. */
export function useRunNotices(projectsList: ProjectSummary[], enabled: boolean, open: (id: string) => void) {
  const statuses = useRef<Map<string, string> | null>(null);
  const openRef = useRef(open);
  openRef.current = open;

  useEffect(() => {
    const seen = statuses.current;
    if (projectsList.length) statuses.current = new Map(projectsList.map((p) => [p.id, p.status]));
    if (!seen || !enabled || notificationPermission() !== 'granted') return;
    // Only when QED is not in front: on screen, the page already shows it.
    if (!document.hidden && document.hasFocus()) return;
    for (const project of projectsList) {
      const from = seen.get(project.id);
      if (from === undefined) continue;
      const notice = noticeFor(project, from, project.status);
      if (!notice) continue;
      try {
        const n = new Notification(notice.title, { body: notice.body, tag: `qed:${project.id}` });
        n.onclick = () => {
          window.focus();
          openRef.current(project.id);
          n.close();
        };
      } catch {
        /* some embedded browsers have the API but refuse to show notifications */
      }
    }
  }, [projectsList, enabled]);
}
