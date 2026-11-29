"use client";

import { createBrowserClient } from "@supabase/ssr";

import { publicEnv } from "@/lib/env";
import { authCookieName } from "@/lib/supabase/config";

let client: ReturnType<typeof createBrowserClient> | undefined;

/** Browser Supabase client (session stored in cookies so the middleware can refresh it). */
export function getSupabaseBrowserClient() {
  client ??= createBrowserClient(publicEnv.NEXT_PUBLIC_SUPABASE_URL, publicEnv.NEXT_PUBLIC_SUPABASE_ANON_KEY, {
    cookieOptions: { name: authCookieName(publicEnv.NEXT_PUBLIC_SUPABASE_URL) },
  });
  return client;
}
