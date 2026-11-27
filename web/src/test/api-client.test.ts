import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiError, apiFetch, toQueryString } from "@/lib/api/client";

vi.mock("@/lib/supabase/client", () => ({
  getSupabaseBrowserClient: () => ({ auth: { getSession: async () => ({ data: { session: { access_token: "tok-123" } } }) } }),
}));

afterEach(() => vi.unstubAllGlobals());

describe("toQueryString", () => {
  it("drops empty values and encodes the rest", () => {
    expect(toQueryString({ edition: 94, risk_band: "High", supplier: undefined, q: "", flag: false })).toBe(
      "?edition=94&risk_band=High&flag=false");
    expect(toQueryString({})).toBe("");
  });
});

describe("apiFetch", () => {
  it("sends the Supabase access token as a bearer token to the same-origin API", async () => {
    const fetchMock = vi.fn(async () => new Response(JSON.stringify({ ok: true }), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);
    await apiFetch("/products", { query: { edition: 94 } });
    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("/api/v1/products?edition=94");
    expect((init.headers as Record<string, string>).Authorization).toBe("Bearer tok-123");
  });

  it("turns API error envelopes into ApiError with the request id", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({
      error: { code: "forbidden", message: "You do not have permission to perform this action.", request_id: "abc" },
    }), { status: 403 })));
    await expect(apiFetch("/admin/users")).rejects.toMatchObject({ status: 403, code: "forbidden", requestId: "abc" });
  });

  it("handles non-JSON failures", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("bad gateway", { status: 502 })));
    const error = (await apiFetch("/x").catch((e: unknown) => e)) as ApiError;
    expect(error).toBeInstanceOf(ApiError);
    expect(error.message).toContain("502");
  });
});
