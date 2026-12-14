import { resolve } from "node:path"
import tailwindcss from "@tailwindcss/vite"
import react from "@vitejs/plugin-react"
import { defineConfig } from "vite"

// The API runs on port 8080 (`make api`). The app calls it under /api, which the
// dev server forwards here and FastAPI strips in production.
const API = process.env.NIYAM_API_URL ?? "http://127.0.0.1:8080"

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: {
      "@": resolve(import.meta.dirname, "./src"),
    },
  },
  // React, Base UI, the router and motion make up most of the main chunk.
  build: { chunkSizeWarningLimit: 900 },
  server: {
    port: 5180,
    proxy: {
      "/api": { target: API, changeOrigin: true },
      "/openapi.json": { target: API, changeOrigin: true },
    },
  },
  preview: {
    port: 5180,
    proxy: {
      "/api": { target: API, changeOrigin: true },
    },
  },
})
