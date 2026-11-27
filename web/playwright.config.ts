import { defineConfig, devices } from "@playwright/test";

/**
 * End-to-end tests against a running stack (Supabase Auth + FastAPI + PostgreSQL + Next.js).
 * Start it with `make dev` (or docker compose) and seed demo users, then: `npm run test:e2e`.
 * Credentials come from E2E_* environment variables; the defaults match `make seed-users` for local only.
 */
export default defineConfig({
  testDir: "./e2e",
  timeout: 60_000,
  expect: { timeout: 20_000 },
  fullyParallel: false,
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  reporter: [["list"], ["html", { open: "never", outputFolder: "playwright-report" }]],
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://localhost:3000",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
});
