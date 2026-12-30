// ------ [VITE CONFIGURATION] ------
// Development server with a proxy to the API. Fonts are never inlined because the security policy only allows
// files.
import { defineConfig } from 'vite';
import { svelte } from '@sveltejs/vite-plugin-svelte';

const api = process.env.MYCLOUD_API || 'http://localhost:8001';

export default defineConfig({
  plugins: [svelte()],
  base: './',
  build: { assetsInlineLimit: 0 },
  server: {
    proxy: { '/api': { target: api, ws: true } }
  }
});
