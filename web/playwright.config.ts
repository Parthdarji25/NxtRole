import { randomBytes } from "node:crypto";

import { defineConfig, devices } from "@playwright/test";

import { allEmails, OTHER_BROWSERS } from "./e2e/accounts";

const isCI = Boolean(process.env.CI);
// Chromium runs everything. Firefox and WebKit run the journeys too when this is set
// (they need: pnpm exec playwright install firefox webkit).
const allBrowsers = Boolean(process.env.ALL_BROWSERS);
// Pictures, speed and tablet layout are measured in Chromium only.
const CHROMIUM_ONLY = ["**/visual/**", "**/performance.spec.ts", "**/accessibility.spec.ts"];
// Under test these two browsers are several times slower on a small computer.
const PATIENT = { timeout: 120_000, expect: { timeout: 20_000 } };
// The tests use their own ports, so development servers on 3000 and 8000 can keep running.
const WEB = "http://127.0.0.1:3100";
const API = "http://127.0.0.1:8100";
// WebKit only keeps the secure sign-in cookie over https (e2e/https-proxy.mjs).
const SECURE_WEB = "https://127.0.0.1:3101";

// A new password and recovery code for every run. The test processes inherit them.
process.env.E2E_PASSWORD ??= `pw ${randomBytes(18).toString("base64url")}`;
process.env.E2E_RECOVERY_CODE ??= Array.from(randomBytes(26), (byte) =>
  "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567".charAt(byte % 32),
).join("");

// Browser tests build the web app and start it with an API on a throw-away database
// (api/tests/e2e_server.py). The database and Redis containers must be running first.
export default defineConfig({
  testDir: "./e2e",
  fullyParallel: true,
  workers: isCI ? 2 : 3,
  forbidOnly: isCI,
  retries: isCI ? 1 : 0,
  reporter: isCI ? [["list"], ["html", { open: "never" }]] : "list",
  // Approved pictures live next to the visual tests.
  snapshotPathTemplate: "{testDir}/visual/pictures/{arg}-{platform}{ext}",
  use: {
    baseURL: WEB,
    trace: "on-first-retry",
  },
  projects: [
    { name: "chromium", use: { ...devices["Desktop Chrome"] } },
    ...(allBrowsers
      ? [
          {
            ...PATIENT,
            name: "firefox",
            use: { ...devices["Desktop Firefox"] },
            testIgnore: CHROMIUM_ONLY,
          },
          {
            ...PATIENT,
            name: "webkit",
            use: {
              ...devices["Desktop Safari"],
              baseURL: SECURE_WEB,
              ignoreHTTPSErrors: true,
              // With the service worker, WebKit under test never counts a page as finished.
              serviceWorkers: "block" as const,
            },
            testIgnore: CHROMIUM_ONLY,
          },
        ]
      : []),
  ],
  webServer: [
    {
      command: "uv run python -m tests.e2e_server",
      cwd: "../api",
      url: `${API}/health`,
      env: { E2E_EMAILS: JSON.stringify(allEmails(allBrowsers ? OTHER_BROWSERS : [])) },
      // Always a new one: it builds the database the tests expect.
      reuseExistingServer: false,
      timeout: 240_000,
    },
    {
      // The production build: what actually ships.
      command: "pnpm build && pnpm exec next start --hostname 127.0.0.1 --port 3100",
      url: WEB,
      env: { API_URL: API },
      reuseExistingServer: false,
      timeout: 300_000,
    },
    ...(allBrowsers
      ? [
          {
            command: "node e2e/https-proxy.mjs",
            url: SECURE_WEB,
            ignoreHTTPSErrors: true,
            reuseExistingServer: false,
            // Answers once the web app behind it does.
            timeout: 300_000,
          },
        ]
      : []),
  ],
});
