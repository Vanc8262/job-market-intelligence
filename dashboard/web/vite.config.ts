import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";
import { snapshotFixture } from "./vite.snapshot-fixture.ts";

export default defineConfig({
  base: "./",
  plugins: [react(), snapshotFixture()],
  // Fonts and images stay separate files: the site's security policy blocks data: URIs.
  build: { assetsInlineLimit: 0 },
  test: {
    // Browser tests in e2e/ belong to Playwright.
    include: ["src/**/*.test.{ts,tsx}"],
    environment: "jsdom",
    setupFiles: ["./src/testing/setup.ts"],
  },
});
