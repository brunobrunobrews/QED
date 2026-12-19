import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';

export default defineConfig({
  // Tailwind only styles the vendored visualizer (src/vendor/agent-flow/agent-flow.css).
  plugins: [react(), tailwindcss()],
  resolve: { dedupe: ['react', 'react-dom', 'sonner', 'motion', 'katex', '@xyflow/react', 'd3-force'] },
  server: {
    fs: { allow: ['.', '../eva/web/src'] },
    port: 5173,
    proxy: {
      '/api': 'http://127.0.0.1:8501',
      '/ws': { target: 'ws://127.0.0.1:8501', ws: true },
    },
  },
  build: {
    outDir: 'dist',
    emptyOutDir: true,
  },
});
