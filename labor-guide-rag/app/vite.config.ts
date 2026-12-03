import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig({
  plugins: [react()],
  // Relative assets support localhost and a future nested Pages directory.
  base: './',
  worker: { format: 'es' },
  server: { port: 5173, strictPort: true },
});
