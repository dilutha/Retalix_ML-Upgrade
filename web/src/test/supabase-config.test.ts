import { afterEach, describe, expect, it, vi } from "vitest";

import { authCookieName, serverSupabaseUrl } from "@/lib/supabase/config";

afterEach(() => vi.unstubAllEnvs());

describe("Supabase server config", () => {
  it("names the auth cookie after the public project URL, as @supabase/ssr does by default", () => {
    expect(authCookieName("http://127.0.0.1:54321")).toBe("sb-127-auth-token");
    expect(authCookieName("https://abcdefghijklmnop.supabase.co")).toBe("sb-abcdefghijklmnop-auth-token");
  });

  it("uses the server-only internal URL when set, otherwise the public URL", () => {
    vi.stubEnv("NEXT_PUBLIC_SUPABASE_URL", "http://127.0.0.1:54321");
    vi.stubEnv("SUPABASE_URL_INTERNAL", "");
    expect(serverSupabaseUrl()).toBe("http://127.0.0.1:54321");
    vi.stubEnv("SUPABASE_URL_INTERNAL", "http://host.docker.internal:54321");
    expect(serverSupabaseUrl()).toBe("http://host.docker.internal:54321");
  });
});
