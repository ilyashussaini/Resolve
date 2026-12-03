import { defineConfig } from "@playwright/test";
import appConfig from "./playwright.config";

export default defineConfig({
  ...appConfig,
  testDir: "./demo-tests",
  use: { ...appConfig.use, baseURL: "http://127.0.0.1:4178" },
  webServer: {
    command: "node node_modules/vite/bin/vite.js preview --mode demo --outDir dist-demo --host 127.0.0.1 --port 4178 --strictPort",
    url: "http://127.0.0.1:4178",
  },
});
