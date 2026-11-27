"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import { useMe } from "@/lib/api/hooks";
import { can } from "@/lib/permissions";
import { cn } from "@/lib/utils";

import { NAV } from "./nav";

export function Brand() {
  return (
    <Link href="/dashboard" className="flex items-center gap-2.5 px-2">
      <span className="grid size-8 place-items-center rounded-lg bg-primary text-sm font-bold text-primary-foreground">R</span>
      <span className="leading-tight">
        <span className="block text-sm font-semibold tracking-tight">Retalix Intelligence</span>
        <span className="block text-[11px] text-muted-foreground">Catalogue decision intelligence</span>
      </span>
    </Link>
  );
}

export function SidebarNav({ onNavigate }: { onNavigate?: () => void }) {
  const pathname = usePathname();
  const { data: me } = useMe();
  const items = NAV.filter((n) => !n.permission || can(me, n.permission));
  const groups = [...new Set(items.map((i) => i.group))];
  return (
    <nav className="flex flex-col gap-5" aria-label="Main">
      {groups.map((group) => (
        <div key={group}>
          <p className="px-3 pb-1.5 text-[11px] font-medium uppercase tracking-wider text-muted-foreground">{group}</p>
          <ul className="space-y-0.5">
            {items.filter((i) => i.group === group).map((item) => {
              const active = pathname === item.href || pathname.startsWith(`${item.href}/`)
                || (item.href === "/risk" && pathname.startsWith("/products/"));
              const Icon = item.icon;
              return (
                <li key={item.href}>
                  <Link href={item.href} onClick={onNavigate} aria-current={active ? "page" : undefined}
                    className={cn("flex items-center gap-2.5 rounded-md px-3 py-2 text-sm transition-colors",
                      active ? "bg-sidebar-accent font-medium text-sidebar-accent-foreground"
                        : "text-sidebar-foreground/80 hover:bg-sidebar-accent/60 hover:text-sidebar-foreground")}>
                    <Icon className="size-4" aria-hidden />
                    {item.label}
                  </Link>
                </li>
              );
            })}
          </ul>
        </div>
      ))}
    </nav>
  );
}

export function Sidebar() {
  return (
    <aside className="sticky top-0 hidden h-dvh w-64 shrink-0 flex-col gap-6 border-r bg-sidebar px-3 py-5 lg:flex">
      <Brand />
      <SidebarNav />
      <p className="mt-auto px-3 text-[11px] leading-relaxed text-muted-foreground">
        Predictions are decision support for planners, computed by the validated Python model service.
      </p>
    </aside>
  );
}
