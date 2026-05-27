import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const backend = "http://127.0.0.1:8000";

const proxyOpts = {
  target: backend,
  changeOrigin: true,
  timeout: 0,
  proxyTimeout: 0,
};

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    strictPort: true,
    proxy: {
      "/api": proxyOpts,
      "/health": proxyOpts,
      "/ws": { ...proxyOpts, ws: true },
    },
  },
});
