import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

// Served under /advisory/ so the portal can host it next to the reverse-reversal copilot.
// API calls go to /advisory/api/... and are forwarded to the backend's /api/...
export default defineConfig({
  base: '/advisory/',
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/advisory/api': {
        target: process.env.RECONCILIATION_API ?? 'http://127.0.0.1:8000',
        rewrite: (path) => path.replace(/^\/advisory/, ''),
      },
    },
  },
});
