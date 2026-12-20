import { Workspace } from './Workspace';
import { StrictMode, useInsertionEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import 'katex/dist/katex.min.css';
import './switch.css';
import App from './App';
import EvaApp from '../../eva/web/src/App';
import { useHarness } from './useHarness';
import { ThemeContext, DraftContext, useDraftState, type Theme } from './ThemeSwitch';
import classic from './app.css?inline';
import controls from './components.css?inline';
import tokens from '../../eva/web/src/lib/evangelion/styles/evangelion-tokens.css?inline';
import eva from '../../eva/web/src/app.css?inline';
import evaControls from '../../eva/web/src/components.css?inline';
import chrome from '../../eva/web/src/eva.css?inline';
import field from '../../eva/web/src/lib/eva/field.css?inline';
import atmosphere from '../../eva/web/src/lib/eva/atmosphere.css?inline';

const styles = {
  default: [classic, controls].join('\n'),
  eva: [tokens, eva, evaControls, chrome, field, atmosphere].join('\n'),
};
const key = 'qed.harness.theme';
function initialTheme(): Theme {
  const requested = new URLSearchParams(location.search).get('theme');
  if (requested === 'eva' || requested === 'default') return requested;
  const saved = localStorage.getItem(key);
  if (saved === 'eva' || saved === 'default') return saved;
  return document.documentElement.dataset.harness === 'eva' ? 'eva' : 'default';
}

function Harness() {
  const [theme, setTheme] = useState(initialTheme);
  const session = useHarness();
  const draft = useDraftState();

  // Install only the selected skin before the views measure text and graph nodes.
  useInsertionEffect(() => {
    const sheet = document.createElement('style');
    sheet.textContent = styles[theme];
    document.head.appendChild(sheet);
    document.documentElement.dataset.harness = theme;
    document.title = theme === 'eva' ? 'QED // MAGI-01' : 'QED';
    return () => sheet.remove();
  }, [theme]);

  function change(next: Theme) {
    if (next === theme) return;
    if (next === 'default' && session.lens === 'magi') session.setLens('overview');
    session.setInboxOpen(false);
    localStorage.setItem(key, next);
    const url = new URL(location.href);
    url.searchParams.delete('theme');
    history.replaceState(history.state, '', url);
    setTheme(next);
  }

  return (
    <ThemeContext.Provider value={{ theme, change }}>
      <DraftContext.Provider value={draft}>
        <Workspace key={session.project?.meta?.id ?? 'home'}>
          {theme === 'eva' ? <EvaApp session={session}/> : <App session={session}/>}
        </Workspace>
      </DraftContext.Provider>
    </ThemeContext.Provider>
  );
}

createRoot(document.getElementById('app')!).render(<StrictMode><Harness/></StrictMode>);
