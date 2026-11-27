import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { ChartCard } from "@/components/charts/chart-kit";
import { OutcomeBadge, ReviewStatusBadge, RiskBadge } from "@/components/common/badges";
import { EmptyState, ErrorState, Pagination } from "@/components/common/states";
import { summariseChange } from "@/features/admin/admin-view";
import { ApiError } from "@/lib/api/client";
import { fmtMoney, fmtPct } from "@/lib/format";
import { can } from "@/lib/permissions";

describe("status components never rely on colour alone", () => {
  it("risk badge shows the band name", () => {
    render(<RiskBadge band="High" />);
    expect(screen.getByText("High")).toBeInTheDocument();
  });
  it("unknown outcome is explicit for the live edition", () => {
    render(<OutcomeBadge discontinued={null} />);
    expect(screen.getByText("Unknown (live)")).toBeInTheDocument();
  });
  it("review status label", () => {
    render(<ReviewStatusBadge status="escalated" />);
    expect(screen.getByText("Escalated")).toBeInTheDocument();
  });
});

describe("page states", () => {
  it("permission errors get an access message, not a stack trace", () => {
    render(<ErrorState error={new ApiError(403, "forbidden", "x")} />);
    expect(screen.getByText("You do not have access to this information")).toBeInTheDocument();
  });
  it("other errors show the message, request id and retry", async () => {
    const retry = vi.fn();
    render(<ErrorState error={new ApiError(500, "internal_error", "An unexpected error occurred.", "req-1")} onRetry={retry} />);
    expect(screen.getByText("Reference: req-1")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(retry).toHaveBeenCalled();
  });
  it("empty state", () => {
    render(<EmptyState title="No products match these filters" />);
    expect(screen.getByText("No products match these filters")).toBeInTheDocument();
  });
  it("pagination bounds", async () => {
    const onPage = vi.fn();
    render(<Pagination page={1} pageSize={25} total={60} onPage={onPage} />);
    expect(screen.getByText("1–25 of 60")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Previous" })).toBeDisabled();
    await userEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(onPage).toHaveBeenCalledWith(2);
  });
});

it("chart cards offer an accessible table view", async () => {
  render(<ChartCard title="Trend" table={{ columns: ["Edition", "Rate"], rows: [[93, "37%"]] }}><div>chart</div></ChartCard>);
  await userEvent.click(screen.getByRole("button", { name: "Show Trend as table" }));
  expect(screen.getByRole("columnheader", { name: "Edition" })).toBeInTheDocument();
  expect(screen.getByText("37%")).toBeInTheDocument();
});

it("formatting and permission helpers", () => {
  expect(fmtPct(0.2826, 1)).toBe("28.3%");
  expect(fmtMoney(0)).toBe("Not recorded");
  expect(can({ id: "1", email: "a", full_name: null, role: "viewer", permissions: ["catalogue:read"] }, "reviews:write")).toBe(false);
  expect(summariseChange({ role: "viewer" }, { role: "analyst" })).toBe('role: "viewer" → "analyst"');
});
