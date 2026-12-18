import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// Dev: `npm run dev` proxies /api to the Python backend (`vault serve`).
export default defineConfig({
  plugins: [react()],
  server: {
    host: true,
    // xfwd passes the real client IP, so a phone using the dev server still needs the PIN.
    proxy: { '/api': { target: 'http://localhost:8765', xfwd: true } },
  },
})
