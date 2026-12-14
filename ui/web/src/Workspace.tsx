import { createContext, useContext, useState, type ReactNode } from 'react';

// Keep local edits to unrelated fields when a live effort change refreshes the snapshot.
export function mergeSettings(previous: any, draft: any, incoming: any): any {
  if (JSON.stringify(previous) === JSON.stringify(draft)) return incoming;
  if (![previous, draft, incoming].every(x => x && typeof x === 'object' && !Array.isArray(x))) return draft;
  const result = { ...incoming };
  for (const key of Object.keys(draft)) {
    if (JSON.stringify(previous[key]) !== JSON.stringify(draft[key])) {
      result[key] = mergeSettings(previous[key], draft[key], incoming[key]);
    }
  }
  return result;
}

function useBoardState() {
  const [channel, setChannel] = useState<string>('all');
  const [target, setTarget] = useState<string>('strategist');
  const [showEvents, setShowEvents] = useState<boolean>(false);
  const [draft, setDraft] = useState<string>('');
  const [replyTo, setReplyTo] = useState<{ id: number; from: string } | null>(null);
  const [sending, setSending] = useState<'none' | 'ask' | 'queue'>('none');


  return {channel, setChannel, target, setTarget, showEvents, setShowEvents,
    draft, setDraft, replyTo, setReplyTo, sending, setSending};
}

function useSettingsState() {
  const [query, setQuery] = useState('');
  const [brief, setBrief] = useState('');
  const [proveG, setProveG] = useState('');
  const [verifyG, setVerifyG] = useState('');
  const [cfg, setCfg] = useState<any>({});

  const [source, setSource] = useState<string | null>(null);
  return {query, setQuery, brief, setBrief, proveG, setProveG, verifyG, setVerifyG,
    cfg, setCfg, source, setSource};
}

const Board = createContext<ReturnType<typeof useBoardState> | null>(null);
const Settings = createContext<ReturnType<typeof useSettingsState> | null>(null);
export const useBoard = () => useContext(Board)!;
export const useSettings = () => useContext(Settings)!;

// Project-scoped edits survive a skin change, but never move between projects.
export function Workspace({children}: {children: ReactNode}) {
  const board = useBoardState();
  const settings = useSettingsState();
  return <Board.Provider value={board}><Settings.Provider value={settings}>{children}</Settings.Provider></Board.Provider>;
}
