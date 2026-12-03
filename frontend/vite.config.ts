import { defineConfig } from "vite";

export default defineConfig(({ mode }) => ({
  envDir: mode === "demo" ? false : undefined,
  publicDir: mode === "demo" ? "demo-public" : "public",
  build: {
    outDir: mode === "demo" ? "dist-demo" : "dist",
    modulePreload: mode === "demo" ? { polyfill: false } : undefined,
  },
  esbuild: { jsx: "automatic" },
  server: { proxy: mode === "demo" ? undefined : { "/api": "http://127.0.0.1:8000" } },
}));
