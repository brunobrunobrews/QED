import { createContext, useContext, useState } from 'react';

export type Theme = 'default' | 'eva';
export const ThemeContext = createContext<{theme: Theme; change: (theme: Theme) => void} | null>(null);

export function ThemeSwitch() {
  const context = useContext(ThemeContext);
  if (!context) return null;
  return (
    <div className="harness-switch" role="group" aria-label="Harness theme">
      <span>Theme</span>
      {(['default', 'eva'] as const).map(id => (
        <button key={id} type="button" aria-pressed={context.theme === id}
          onClick={() => context.change(id)}>
          {id === 'eva' ? 'EVA' : 'Default'}
        </button>
      ))}
    </div>
  );
}

export function useDraftState() {
  const [newTheorem, setNewTheorem] = useState('');
  const [newBrief, setNewBrief] = useState('');
  const [showBriefBox, setShowBriefBox] = useState(false);
  const [filesByDraft, setFilesByDraft] = useState<Record<string, File[]>>({});
  return {filesByDraft, setFilesByDraft, newTheorem, setNewTheorem, newBrief, setNewBrief, showBriefBox, setShowBriefBox};
}

export const DraftContext = createContext<ReturnType<typeof useDraftState> | null>(null);
export function useNewDraft() {
  const draft = useContext(DraftContext);
  if (!draft) throw new Error('Composer requires a harness session');
  return draft;
}
