/**
 * Where server-side code reaches Supabase, and the auth cookie name shared by browser and server.
 *
 * The browser always uses NEXT_PUBLIC_SUPABASE_URL. Server code (middleware, Server Components) may need a
 * different address for the same Supabase project, e.g. http://host.docker.internal:54321 from inside a
 * container. SUPABASE_URL_INTERNAL is that server-only address (not a secret, but not needed by browsers).
 *
 * @supabase/ssr derives the cookie name from the URL's hostname, so the two addresses would otherwise look
 * for different cookies. Pinning the name to the public URL keeps one session for both.
 */
export function serverSupabaseUrl(): string {
  return process.env.SUPABASE_URL_INTERNAL || process.env.NEXT_PUBLIC_SUPABASE_URL!;
}

export function authCookieName(publicUrl: string = process.env.NEXT_PUBLIC_SUPABASE_URL!): string {
  return `sb-${new URL(publicUrl).hostname.split(".")[0]}-auth-token`;
}
