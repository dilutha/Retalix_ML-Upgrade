import { z } from "zod";

/**
 * Public (browser-visible) configuration. Only the Supabase URL and the anon/publishable key belong here:
 * both are designed to be public, and Row Level Security protects the data. Never add secrets to NEXT_PUBLIC_*.
 */
const schema = z.object({
  NEXT_PUBLIC_SUPABASE_URL: z.string().url(),
  NEXT_PUBLIC_SUPABASE_ANON_KEY: z.string().min(20),
});

export const publicEnv = schema.parse({
  NEXT_PUBLIC_SUPABASE_URL: process.env.NEXT_PUBLIC_SUPABASE_URL,
  NEXT_PUBLIC_SUPABASE_ANON_KEY: process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY,
});
