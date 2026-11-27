import type { Me } from "@/lib/api/types";

/** UI-only permission check (shows/hides controls). The API and RLS enforce the real rules. */
export function can(me: Me | undefined, permission: string): boolean {
  return !!me?.permissions.includes(permission);
}
