import { build } from 'vite';
import react from '@vitejs/plugin-react';

await build({
  configFile: false,
  base: process.env.VITE_BASE_PATH || '/',
  plugins: [react()],
  build: {
    outDir: 'dist',
    sourcemap: false,
  },
});
