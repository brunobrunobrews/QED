import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import 'katex/dist/katex.min.css';
import './lib/evangelion/styles/evangelion-tokens.css';
import './app.css';
import './components.css';
import './eva.css';
import { EvaThemeProvider } from './lib/evangelion/theme';
import App from './App';

createRoot(document.getElementById('app')!).render(
  <StrictMode>
    <EvaThemeProvider value="original">
      <App />
    </EvaThemeProvider>
  </StrictMode>,
);
