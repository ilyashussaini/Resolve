import { defineConfig, devices } from "@playwright/test";

export default defineConfig({
  testDir: "./tests",
  forbidOnly: !!process.env.CI,
  reporter: "list",
  use: {
    ...devices["Desktop Chrome"],
    viewport: { width: 1440, height: 960 },
    baseURL: process.env.RESOLVE_URL ?? "http://127.0.0.1:8000",
    channel: process.env.PLAYWRIGHT_CHANNEL || undefined,
    // Review dialogs and request headers can contain credentials.
    trace: "off",
    screenshot: "off",
  },
});
