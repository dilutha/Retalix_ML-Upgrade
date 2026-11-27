import { getSupabaseBrowserClient } from "@/lib/supabase/client";

/** Base path of the REST API. Same-origin: Next.js rewrites it locally, the load balancer routes it in AWS. */
export const API_BASE = "/api/v1";

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public requestId?: string | null,
    public details?: unknown,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

type Query = Record<string, string | number | boolean | null | undefined>;

export function toQueryString(params?: Query): string {
  if (!params) return "";
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== "") search.set(key, String(value));
  }
  const text = search.toString();
  return text ? `?${text}` : "";
}

async function accessToken(): Promise<string | null> {
  const { data } = await getSupabaseBrowserClient().auth.getSession();
  return data.session?.access_token ?? null;
}

export async function apiFetch<T>(
  path: string,
  options: { method?: "GET" | "POST" | "PATCH"; query?: Query; body?: unknown; token?: string | null } = {},
): Promise<T> {
  const token = options.token !== undefined ? options.token : await accessToken();
  const response = await fetch(`${API_BASE}${path}${toQueryString(options.query)}`, {
    method: options.method ?? "GET",
    headers: {
      Accept: "application/json",
      ...(options.body !== undefined ? { "Content-Type": "application/json" } : {}),
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
    cache: "no-store",
  });
  if (!response.ok) {
    let payload: { error?: { code?: string; message?: string; request_id?: string; details?: unknown } } = {};
    try {
      payload = await response.json();
    } catch {
      // non-JSON error (e.g. gateway): fall through to a generic message
    }
    throw new ApiError(
      response.status,
      payload.error?.code ?? "http_error",
      payload.error?.message ?? `Request failed (${response.status})`,
      payload.error?.request_id,
      payload.error?.details,
    );
  }
  return (await response.json()) as T;
}
