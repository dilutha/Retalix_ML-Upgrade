import { expect, type Page } from "@playwright/test";

export const users = {
  admin: { email: process.env.E2E_ADMIN_EMAIL ?? "admin@retalix.local", password: process.env.E2E_ADMIN_PASSWORD ?? "RetalixDemo-admin-2026" },
  planner: { email: process.env.E2E_PLANNER_EMAIL ?? "planner@retalix.local", password: process.env.E2E_PLANNER_PASSWORD ?? "RetalixDemo-planner-2026" },
  analyst: { email: process.env.E2E_ANALYST_EMAIL ?? "analyst@retalix.local", password: process.env.E2E_ANALYST_PASSWORD ?? "RetalixDemo-analyst-2026" },
  viewer: { email: process.env.E2E_VIEWER_EMAIL ?? "viewer@retalix.local", password: process.env.E2E_VIEWER_PASSWORD ?? "RetalixDemo-viewer-2026" },
};

export async function login(page: Page, who: keyof typeof users, next = "/dashboard") {
  await page.goto(`/login?next=${encodeURIComponent(next)}`);
  await page.getByLabel("Work email").fill(users[who].email);
  await page.getByLabel("Password").fill(users[who].password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(new RegExp(next.replace(/[?]/g, "\\?")));
}
