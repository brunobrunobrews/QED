import { useEffect, useRef } from 'react';
import type { ProjectSummary } from './api';

/** Sounds for run milestones (files in public/sounds, from the Freesound community on Pixabay). */
const SOUNDS = {
  /** The harness moved one step along Survey → Map Routes → Plan → Prove → Verify → Proved. */
  stage: '/sounds/stage-chime.mp3',
  /** A main theorem (not a subproject's) was proved. */
  proved: '/sounds/proved.mp3',
} as const;

/** Seconds of full volume, then seconds of fade to silence (the wind chime rings for 12 s). */
const FADE: Partial<Record<keyof typeof SOUNDS, [number, number]>> = { stage: [2.5, 2] };

const cache = new Map<string, HTMLAudioElement>();
const fades = new Map<string, number>();

export function playSound(kind: keyof typeof SOUNDS, volume = 0.6) {
  let audio = cache.get(kind);
  if (!audio) {
    audio = new Audio(SOUNDS[kind]);
    audio.preload = 'auto';
    cache.set(kind, audio);
  }
  clearInterval(fades.get(kind));
  audio.volume = volume;
  audio.currentTime = 0;
  // Browsers refuse sound before the first click on the page; stay silent then.
  audio.play().catch(() => {});
  const fade = FADE[kind];
  if (!fade) return;
  const [hold, length] = fade;
  const started = performance.now();
  // A timer, not animation frames: those stop while the tab is in the background.
  const timer = window.setInterval(() => {
    const t = (performance.now() - started) / 1000 - hold;
    if (t >= length) {
      clearInterval(timer);
      audio!.pause();
      audio!.volume = volume;
      return;
    }
    // Ease out: fast at first, gentle at the tail.
    if (t > 0) audio!.volume = volume * (1 - t / length) ** 2;
  }, 50);
  fades.set(kind, timer);
}

const stagesDone = (project: any) =>
  (project?.stage_flow?.stages ?? []).filter((s: any) => s.done).length as number;

/**
 * Plays the chime when the open project advances a stage, and the success sound
 * when a main theorem becomes proved (any project, from the project list).
 * Only changes seen while the app is open count: loading or switching projects is silent.
 */
export function useRunSounds(projectsList: ProjectSummary[], project: any, enabled: boolean) {
  const groups = useRef<Map<string, string> | null>(null);
  const stage = useRef<{ id: string; done: number } | null>(null);

  useEffect(() => {
    const seen = groups.current;
    const next = new Map(projectsList.map((p) => [p.id, p.group]));
    if (seen && enabled) {
      const proved = projectsList.some((p) => !p.parent && p.group === 'proved' && seen.has(p.id) && seen.get(p.id) !== 'proved');
      if (proved) playSound('proved');
    }
    if (projectsList.length) groups.current = next;
  }, [projectsList, enabled]);

  useEffect(() => {
    const id: string | undefined = project?.meta?.id;
    if (!id || !project?.stage_flow) return;
    const done = stagesDone(project);
    const prev = stage.current;
    stage.current = { id, done };
    if (!enabled || !prev || prev.id !== id || done <= prev.done) return;
    // A main theorem's proof gets the success sound (from the list), not the chime.
    const main = !project.meta?.parent && !projectsList.find((p) => p.id === id)?.parent;
    if (project.stage_flow.proved && main) return;
    playSound('stage');
  }, [project, projectsList, enabled]);
}
