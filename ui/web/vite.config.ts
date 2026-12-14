import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig({
  plugins: [react()],
  resolve: { dedupe: ['react', 'react-dom', 'sonner', 'motion', 'katex', '@xyflow/react'] },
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
