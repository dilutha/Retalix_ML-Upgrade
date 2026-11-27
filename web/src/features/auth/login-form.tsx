"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { Loader2 } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { getSupabaseBrowserClient } from "@/lib/supabase/client";

export const loginSchema = z.object({
  email: z.string().trim().min(1, "Enter your email address").email("Enter a valid email address"),
  password: z.string().min(8, "Passwords have at least 8 characters"),
});
export type LoginValues = z.infer<typeof loginSchema>;

/** Only allow same-site relative redirects after sign-in (prevents open redirects). */
export function safeNext(next: string | null): string {
  return next && next.startsWith("/") && !next.startsWith("//") ? next : "/dashboard";
}

export function LoginForm({ onSignIn }: { onSignIn?: (values: LoginValues) => Promise<{ error: string | null }> }) {
  const params = useSearchParams();
  const [error, setError] = useState<string | null>(null);
  const form = useForm<LoginValues>({ resolver: zodResolver(loginSchema), defaultValues: { email: "", password: "" } });

  async function submit(values: LoginValues) {
    setError(null);
    const result = onSignIn
      ? await onSignIn(values)
      : await getSupabaseBrowserClient().auth.signInWithPassword(values).then((response: { error: unknown }) => ({
          error: response.error ? "The email or password is incorrect." : null,
        }));
    if (result.error) {
      setError(result.error);
      return;
    }
    // Full navigation so the request carries the freshly written session cookie to the middleware.
    window.location.assign(safeNext(params.get("next")));
  }

  const { errors, isSubmitting } = form.formState;
  return (
    <form onSubmit={form.handleSubmit(submit)} className="space-y-4" noValidate>
      <div className="space-y-1.5">
        <Label htmlFor="email">Work email</Label>
        <Input id="email" type="email" autoComplete="email" aria-invalid={!!errors.email}
          aria-describedby={errors.email ? "email-error" : undefined} {...form.register("email")} />
        {errors.email && <p id="email-error" className="text-xs text-destructive">{errors.email.message}</p>}
      </div>
      <div className="space-y-1.5">
        <Label htmlFor="password">Password</Label>
        <Input id="password" type="password" autoComplete="current-password" aria-invalid={!!errors.password}
          aria-describedby={errors.password ? "password-error" : undefined} {...form.register("password")} />
        {errors.password && <p id="password-error" className="text-xs text-destructive">{errors.password.message}</p>}
      </div>
      {error && <p role="alert" className="rounded-md bg-destructive/10 px-3 py-2 text-sm text-destructive">{error}</p>}
      <Button type="submit" className="h-9 w-full" disabled={isSubmitting}>
        {isSubmitting && <Loader2 className="size-4 animate-spin" />}
        Sign in
      </Button>
    </form>
  );
}
