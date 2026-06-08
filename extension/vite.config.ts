import { crx } from "@crxjs/vite-plugin";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

import manifest from "./src/manifest";

export default defineConfig({
  plugins: [react(), crx({ manifest })],
  resolve: { alias: { "@": "/src" } },
  server: { port: 5173, strictPort: true, hmr: { port: 5173 } },
  build: { target: "esnext", outDir: "dist" },
});
