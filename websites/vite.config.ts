import react from '@vitejs/plugin-react';
import {defineConfig, type Plugin} from 'vite';

const siteId = process.env.VITE_RYBBIT_SITE_ID;

// Rybbit finds its server from this URL, so the file name must stay script.js.
const rybbit: Plugin = {
  name: 'rybbit',
  apply: 'build',
  transformIndexHtml: () => siteId ? [{
    tag: 'script',
    attrs: {defer: true, src: `https://heartbeat.anshuman115.in/beat/script.js?siteId=${siteId}`},
    injectTo: 'head',
  }] : [],
};

export default defineConfig({
  plugins: [react(), rybbit],
  build: {assetsInlineLimit: 0},
});
