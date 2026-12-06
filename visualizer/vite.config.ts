import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  // The Three.js proxy forwards HMR paths and reserves other sockets for its bridge.
  server: { ws: { path: '/vite-hmr' } },
  devtools: false,
  plugins: [react()],
})
