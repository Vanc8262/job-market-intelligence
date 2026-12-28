import { defineConfig, devices } from "@playwright/test";

/** A port of its own, so a server already running for development is never picked up. */
const ORIGIN = "http://127.0.0.1:4887";

const chromium = (width: number, height: number) => ({
  ...devices["Desktop Chrome"],
  viewport: { width, height },
});

/** Browser tests of the built site (`npm run e2e` builds first), served with the full fixture. */
export default defineConfig({
  testDir: "./e2e",
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  reporter: "list",
  use: { baseURL: ORIGIN, trace: "off", video: "off", screenshot: "off" },
  projects: [
    { name: "desktop-1440", use: chromium(1440, 900) },
    { name: "phone-390", use: chromium(390, 844) },
  ],
  webServer: {
    command: "npm run preview -- --host 127.0.0.1 --port 4887 --strictPort",
    url: ORIGIN,
    reuseExistingServer: false,
  },
});
