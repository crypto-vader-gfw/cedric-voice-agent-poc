import { defineConfig } from "vite";

// In local dev, /api/start goes to the Pipecat dev runner (`uv run bot.py -t daily`).
export default defineConfig({
  server: {
    port: 5173,
    proxy: {
      "/api/start": { target: "http://localhost:7860", changeOrigin: true, rewrite: () => "/start" },
    },
  },
});
