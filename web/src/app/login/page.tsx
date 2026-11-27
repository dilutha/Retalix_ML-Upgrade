import type { Metadata } from "next";
import { Suspense } from "react";

import { LoginForm } from "@/features/auth/login-form";

export const metadata: Metadata = { title: "Sign in" };

export default function LoginPage() {
  return (
    <div className="grid min-h-dvh lg:grid-cols-[1.1fr_1fr]">
      <section className="relative hidden flex-col justify-between overflow-hidden bg-primary p-10 text-primary-foreground lg:flex">
        <div className="flex items-center gap-2.5">
          <span className="grid size-9 place-items-center rounded-lg bg-primary-foreground/15 font-bold">R</span>
          <span className="text-sm font-semibold tracking-tight">Retalix Intelligence</span>
        </div>
        <div className="max-w-md space-y-4">
          <h1 className="text-3xl font-semibold leading-tight tracking-tight">
            Catalogue decisions, backed by calibrated evidence.
          </h1>
          <p className="text-sm leading-relaxed text-primary-foreground/80">
            Explore the range, see which products are likely to be discontinued at the next refresh, understand
            why, and record planner decisions alongside the model — with every prediction traceable to a validated
            model version.
          </p>
        </div>
        <p className="text-xs text-primary-foreground/60">Decision support only. Planners make the final call.</p>
      </section>
      <section className="flex items-center justify-center px-6 py-12">
        <div className="w-full max-w-sm space-y-6">
          <div className="space-y-1">
            <h2 className="text-xl font-semibold tracking-tight">Sign in</h2>
            <p className="text-sm text-muted-foreground">Use the account your administrator created for you.</p>
          </div>
          <Suspense>
            <LoginForm />
          </Suspense>
        </div>
      </section>
    </div>
  );
}
