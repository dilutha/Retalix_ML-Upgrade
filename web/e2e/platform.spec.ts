import { expect, test } from "@playwright/test";

import { login, users } from "./helpers";

test.describe("authentication", () => {
  test("signed-out users are sent to the login page", async ({ page }) => {
    await page.goto("/risk");
    await expect(page).toHaveURL(/\/login\?next=%2Frisk/);
  });

  test("wrong password shows an error, correct password signs in", async ({ page }) => {
    await page.goto("/login");
    await page.getByLabel("Work email").fill(users.planner.email);
    await page.getByLabel("Password").fill("not-the-password");
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page.getByRole("alert").filter({ hasText: "incorrect" })).toBeVisible();
    await page.getByLabel("Password").fill(users.planner.password);
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page).toHaveURL(/\/dashboard/);
    await expect(page.getByRole("button", { name: "Account menu" })).toContainText("Planner");
  });

  test("form validation runs before calling Supabase", async ({ page }) => {
    await page.goto("/login");
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page.getByText("Enter your email address")).toBeVisible();
  });
});

test("dashboard shows figures from the API", async ({ page }) => {
  const responses: Promise<unknown>[] = [];
  page.on("response", (r) => { if (r.url().includes("/api/v1/dashboard/overview")) responses.push(r.json()); });
  await login(page, "viewer");
  await expect(page.getByRole("heading", { name: "Executive dashboard" })).toBeVisible();
  await expect(page.getByText("is the live catalogue")).toBeVisible();
  await expect.poll(() => responses.length).toBeGreaterThan(0);
  const body = (await responses[0]) as { risk: { high: number } };
  await expect(page.getByText(body.risk.high.toLocaleString("en-GB"), { exact: true }).first()).toBeVisible();
  await expect(page.getByText("Model health", { exact: true })).toBeVisible();
});

test("viewer navigation hides monitoring and administration", async ({ page }) => {
  await login(page, "viewer");
  const nav = page.getByRole("navigation", { name: "Main" });
  await expect(nav.getByRole("link", { name: "Product risk" })).toBeVisible();
  await expect(nav.getByRole("link", { name: "MLOps monitoring" })).toHaveCount(0);
  await expect(nav.getByRole("link", { name: "Administration" })).toHaveCount(0);
});

test("catalogue explorer filters by edition and outcome", async ({ page }) => {
  await login(page, "analyst", "/catalogue");
  await page.goto("/catalogue?edition=93&discontinued=discontinued");
  const rows = page.locator("tbody tr");
  await expect(rows.first()).toBeVisible();
  await expect(rows.first()).toContainText("Discontinued");
  await expect(page.getByText(/of [\d,]+$/)).toBeVisible();
  await page.goto("/catalogue?edition=94");
  await expect(page.locator("tbody tr").first()).toContainText("Unknown (live)");
});

test("risk explorer → product detail → SHAP explanation → what-if", async ({ page }) => {
  await login(page, "analyst", "/risk");
  await page.goto("/risk?edition=94");
  const first = page.locator("tbody tr").first();
  await expect(first).toContainText("High");
  const productLink = first.getByRole("link");
  const productKey = (await productLink.textContent())?.trim();
  await productLink.click();
  await expect(page).toHaveURL(new RegExp(`/products/${productKey}\\?edition=94`));
  await expect(page.getByRole("heading", { name: `Product ${productKey}` })).toBeVisible();
  await expect(page.getByText("Flagged for discontinuation review").first()).toBeVisible();
  await expect(page.getByText("Why was this product flagged?")).toBeVisible();
  await expect(page.getByText("Raising the risk").first()).toBeVisible({ timeout: 45_000 });
  await expect(page.getByText(/shap\.PermutationExplainer/)).toBeVisible();

  await page.getByLabel("Avg weekly sales").fill("0");
  const scenario = page.waitForResponse((r) => r.url().includes("/api/v1/what-if") && r.request().method() === "POST");
  await page.getByRole("button", { name: "Run scenario" }).click();
  const response = await scenario;
  expect(response.status()).toBe(201);
  const result = await response.json();
  await expect(page.getByText(`${Math.round(result.probability * 100)}%`).first()).toBeVisible();
  await expect(page.getByText(/not a forecast/)).toBeVisible();
});

test("what-if validation errors are shown inline", async ({ page }) => {
  await login(page, "analyst", "/risk");
  await page.goto("/risk?edition=94");
  await page.locator("tbody tr").first().getByRole("link").click();
  await page.getByLabel("Weeks listed so far").fill("40");
  await page.getByRole("button", { name: "Run scenario" }).click();
  await expect(page.getByText(/At most \d+ weeks/)).toBeVisible();
});

test("planner review workflow with an override", async ({ page }) => {
  await login(page, "planner", "/risk");
  await page.goto("/risk?edition=94&risk_band=High&review_status=none");
  const link = page.locator("tbody tr").first().getByRole("link");
  const productKey = (await link.textContent())?.trim();
  await link.click();
  await page.getByRole("button", { name: "Send to review" }).click();
  await page.getByLabel("Comment (optional)").fill("E2E: check supplier exit plans");
  await page.getByRole("button", { name: "Create review" }).click();
  await expect(page.getByText(`Product ${productKey} sent to review`)).toBeVisible();
  await page.getByRole("link", { name: "Open review" }).click();

  await expect(page.getByText("Model prediction (read-only)")).toBeVisible();
  await page.getByRole("combobox", { name: "Decision" }).click();
  await page.getByRole("option", { name: "Retain in range" }).click();
  await expect(page.getByText(/overrides the model/)).toBeVisible();
  await page.getByRole("button", { name: "Save decision" }).click();
  await expect(page.getByText("explain the override")).toBeVisible();
  await page.getByLabel("Override reason (required)").fill("New supplier contract signed for next season");
  await page.getByRole("combobox", { name: "Status" }).click();
  await page.getByRole("option", { name: "Reviewed" }).click();
  await page.getByRole("button", { name: "Save decision" }).click();
  await expect(page.getByText("Review updated")).toBeVisible();
  await expect(page.getByText(/recorded decision “Retain in range” \(override\)/)).toBeVisible();
  await expect(page.getByText("E2E: check supplier exit plans")).toBeVisible();
});

test("monitoring centre separates live drift from labelled performance", async ({ page }) => {
  await login(page, "analyst", "/monitoring");
  await expect(page.getByRole("heading", { name: "MLOps monitoring centre" })).toBeVisible();
  await expect(page.getByText(/outcomes are not known yet/).first()).toBeVisible();
  await expect(page.getByText("Feature drift (PSI)", { exact: false })).toBeVisible();
  await expect(page.getByText("Live (drift only)").first()).toBeVisible();
  await expect(page.getByText(/Data Drift · warning/i).first()).toBeVisible();
});

test("model intelligence shows verified metrics and registry", async ({ page }) => {
  await login(page, "analyst", "/models");
  await expect(page.getByText(/^Production model/).first()).toBeVisible();
  await expect(page.getByText("0.846").first()).toBeVisible();
  await expect(page.getByText("0.952").first()).toBeVisible();
  await expect(page.getByText(/serving exactly this registered version/)).toBeVisible();
});

test("administrator sees users and the audit trail", async ({ page }) => {
  await login(page, "admin", "/admin");
  await expect(page.getByText("Users and roles")).toBeVisible();
  await expect(page.getByText(users.viewer.email, { exact: true })).toBeVisible();
  await expect(page.getByText("Audit trail")).toBeVisible();
});

test("non-admin opening /admin sees an access message", async ({ page }) => {
  await login(page, "viewer", "/dashboard");
  await page.goto("/admin");
  await expect(page.getByText("You do not have access to this information").first()).toBeVisible();
});
