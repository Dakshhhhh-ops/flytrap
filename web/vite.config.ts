import { defineConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'

// FLYTRAP_API overrides where the dev server proxies API and clip requests
const api = process.env.FLYTRAP_API ?? 'http://localhost:8000'

// `--mode demo` builds the server-free page for GitHub Pages, with the drawn events from demo/
export default defineConfig(({ mode }) => ({
  plugins: [react()],
  ...(mode === 'demo' && { base: '/flytrap/', publicDir: '../demo' }),
  build: { outDir: mode === 'demo' ? 'dist' : '../api/static', emptyOutDir: true },
  server: {
    proxy: {
      '/api': api,
      '/clips': api,
    },
  },
}))
