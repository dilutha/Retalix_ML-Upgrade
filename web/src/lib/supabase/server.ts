import { createServerClient } from "@supabase/ssr";
import { cookies } from "next/headers";

import { publicEnv } from "@/lib/env";
import { authCookieName, serverSupabaseUrl } from "@/lib/supabase/config";

/** Server-side Supabase client for Server Components and Route Handlers. */
export async function getSupabaseServerClient() {
  const cookieStore = await cookies();
  return createServerClient(serverSupabaseUrl(), publicEnv.NEXT_PUBLIC_SUPABASE_ANON_KEY, {
    cookieOptions: { name: authCookieName(publicEnv.NEXT_PUBLIC_SUPABASE_URL) },
    cookies: {
      getAll: () => cookieStore.getAll(),
      setAll: (toSet) => {
        try {
          toSet.forEach(({ name, value, options }) => cookieStore.set(name, value, options));
        } catch {
          // Called from a Server Component: the middleware refreshes the session cookies instead.
        }
      },
    },
  });
}
