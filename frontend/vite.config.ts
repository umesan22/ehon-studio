import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  build: {
    // The licenses of the dependencies in the bundle. The desktop app puts this file in
    // Resources/licenses/ (desktop/electron-builder.yml, docs/licenses.md).
    license: { fileName: '.vite/frontend-licenses.txt' },
  },
  test: {
    environment: 'jsdom',
  },
})
