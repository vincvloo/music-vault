import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// Dev: `npm run dev` proxies /api to the Python backend (`start-dev.cmd`, port 8766).
export default defineConfig({
  plugins: [react()],
  server: {
    host: true,
    // xfwd passes the real client IP, so a phone using the dev server still needs the PIN.
    proxy: { '/api': { target: 'http://localhost:8766', xfwd: true } },
  },
})
