import { defineConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'

// FLYTRAP_API overrides where the dev server proxies API and clip requests
const api = process.env.FLYTRAP_API ?? 'http://localhost:8000'

export default defineConfig({
  plugins: [react()],
  build: { outDir: '../api/static', emptyOutDir: true },
  server: {
    proxy: {
      '/api': api,
      '/clips': api,
    },
  },
})
