import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { LoginForm, loginSchema, safeNext } from "@/features/auth/login-form";
import { scenarioSchema } from "@/features/product/what-if-panel";
import { decisionSchema, isOverride } from "@/features/reviews/schemas";

vi.mock("@/lib/supabase/client", () => ({ getSupabaseBrowserClient: () => ({ auth: {} }) }));

describe("login form", () => {
  it("validates before signing in", async () => {
    const onSignIn = vi.fn(async () => ({ error: null }));
    render(<LoginForm onSignIn={onSignIn} />);
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByText("Enter your email address")).toBeInTheDocument();
    expect(onSignIn).not.toHaveBeenCalled();
  });

  it("shows the authentication error", async () => {
    const onSignIn = vi.fn(async () => ({ error: "The email or password is incorrect." }));
    render(<LoginForm onSignIn={onSignIn} />);
    await userEvent.type(screen.getByLabelText("Work email"), "planner@retalix.local");
    await userEvent.type(screen.getByLabelText("Password"), "wrong-password");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("incorrect");
    expect(onSignIn).toHaveBeenCalledWith({ email: "planner@retalix.local", password: "wrong-password" });
  });

  it("rejects malformed email and short passwords", () => {
    expect(loginSchema.safeParse({ email: "nope", password: "12345678" }).success).toBe(false);
    expect(loginSchema.safeParse({ email: "a@b.co", password: "short" }).success).toBe(false);
  });

  it("only follows same-site relative redirects", () => {
    expect(safeNext("/risk?edition=94")).toBe("/risk?edition=94");
    expect(safeNext("//evil.example")).toBe("/dashboard");
    expect(safeNext("https://evil.example")).toBe("/dashboard");
    expect(safeNext(null)).toBe("/dashboard");
  });
});

describe("what-if scenario validation (input checks only; scoring happens on the server)", () => {
  const schema = scenarioSchema(12);
  const ok = { actuals: 10, forecast: 12, price: 5, actuals_4_weeks_earlier: null, forecast_4_weeks_earlier: 8,
    weeks_listed: 12, new_to_range: false };
  it("accepts valid figures", () => expect(schema.safeParse(ok).success).toBe(true));
  it("rejects negatives, NaN and too many weeks", () => {
    expect(schema.safeParse({ ...ok, actuals: -1 }).success).toBe(false);
    expect(schema.safeParse({ ...ok, forecast: Number.NaN }).success).toBe(false);
    expect(schema.safeParse({ ...ok, weeks_listed: 13 }).success).toBe(false);
    expect(schema.safeParse({ ...ok, weeks_listed: 2.5 }).success).toBe(false);
  });
});

describe("review decision rules", () => {
  it("identifies overrides of the model flag", () => {
    expect(isOverride("retain", true)).toBe(true);
    expect(isOverride("discontinue", false)).toBe(true);
    expect(isOverride("discontinue", true)).toBe(false);
    expect(isOverride("monitor", true)).toBe(false);
  });
  it("requires a reason for overrides and a decision for reviewed", () => {
    const flagged = decisionSchema(true);
    expect(flagged.safeParse({ status: "in_review", decision: "retain" }).success).toBe(false);
    expect(flagged.safeParse({ status: "in_review", decision: "retain", override_reason: "contract" }).success).toBe(true);
    expect(flagged.safeParse({ status: "reviewed", decision: null }).success).toBe(false);
  });
});
