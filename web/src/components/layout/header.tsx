"use client";

import { Bell, LogOut, Menu, Moon, Sun, UserRound } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useTheme } from "next-themes";
import { useState } from "react";

import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import {
  Breadcrumb, BreadcrumbItem, BreadcrumbLink, BreadcrumbList, BreadcrumbPage, BreadcrumbSeparator,
} from "@/components/ui/breadcrumb";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuGroup, DropdownMenuItem, DropdownMenuLabel, DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Sheet, SheetContent, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { useMarkNotificationsRead, useMe, useNotifications } from "@/lib/api/hooks";
import { fmtRelative, titleCase } from "@/lib/format";
import { getSupabaseBrowserClient } from "@/lib/supabase/client";

import { TITLES } from "./nav";
import { Brand, SidebarNav } from "./sidebar";

function Crumbs() {
  const parts = usePathname().split("/").filter(Boolean);
  const crumbs = parts.map((part, i) => {
    const href = `/${parts.slice(0, i + 1).join("/")}`;
    let label = TITLES[part] ?? titleCase(part);
    if (parts[0] === "products" && i === 0) label = "Products";
    if (parts[0] === "products" && i === 1) label = `Product ${part}`;
    return { href: parts[0] === "products" && i === 0 ? "/risk" : href, label };
  });
  return (
    <Breadcrumb className="hidden min-w-0 sm:block">
      <BreadcrumbList>
        <BreadcrumbItem>
          <BreadcrumbLink render={<Link href="/dashboard" />}>Retalix</BreadcrumbLink>
        </BreadcrumbItem>
        {crumbs.map((c, i) => (
          <span key={c.href} className="contents">
            <BreadcrumbSeparator />
            <BreadcrumbItem>
              {i === crumbs.length - 1 ? <BreadcrumbPage>{c.label}</BreadcrumbPage>
                : <BreadcrumbLink render={<Link href={c.href} />}>{c.label}</BreadcrumbLink>}
            </BreadcrumbItem>
          </span>
        ))}
      </BreadcrumbList>
    </Breadcrumb>
  );
}

function Notifications() {
  const { data } = useNotifications();
  const markRead = useMarkNotificationsRead();
  const router = useRouter();
  const unread = data?.filter((n) => !n.read_at).length ?? 0;
  return (
    <DropdownMenu>
      <DropdownMenuTrigger render={<Button variant="ghost" size="icon" aria-label={`Notifications (${unread} unread)`} className="relative" />}>
        <Bell className="size-4" />
        {unread > 0 && (
          <span className="absolute -top-0.5 -right-0.5 grid min-w-4 place-items-center rounded-full bg-destructive px-1 text-[10px] font-semibold text-white">
            {unread}
          </span>
        )}
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-80">
        <DropdownMenuGroup>
          <DropdownMenuLabel className="flex items-center justify-between">
            Notifications
            {unread > 0 && (
              <button className="text-xs font-normal text-primary hover:underline" onClick={() => markRead.mutate(undefined)}>
                Mark all read
              </button>
            )}
          </DropdownMenuLabel>
        </DropdownMenuGroup>
        <DropdownMenuSeparator />
        {!data?.length && <p className="px-2 py-6 text-center text-sm text-muted-foreground">You are all caught up.</p>}
        {data?.slice(0, 8).map((n) => (
          <DropdownMenuItem key={n.id} className="flex flex-col items-start gap-0.5"
            onClick={() => { if (!n.read_at) markRead.mutate(n.id); if (n.link) router.push(n.link); }}>
            <span className="flex w-full items-center gap-2 text-sm font-medium">
              {!n.read_at && <span className="size-1.5 rounded-full bg-primary" aria-label="unread" />}
              <span className="truncate">{n.title}</span>
            </span>
            <span className="text-xs text-muted-foreground">{fmtRelative(n.created_at)}</span>
          </DropdownMenuItem>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

function ThemeToggle() {
  const { resolvedTheme, setTheme } = useTheme();
  const dark = resolvedTheme === "dark";
  return (
    <Button variant="ghost" size="icon" aria-label={dark ? "Switch to light theme" : "Switch to dark theme"}
      onClick={() => setTheme(dark ? "light" : "dark")}>
      {dark ? <Sun className="size-4" /> : <Moon className="size-4" />}
    </Button>
  );
}

function UserMenu() {
  const { data: me } = useMe();
  const router = useRouter();
  const initials = (me?.full_name ?? me?.email ?? "?").split(/[\s@.]/).filter(Boolean).slice(0, 2)
    .map((s) => s[0]?.toUpperCase()).join("");
  async function signOut() {
    await getSupabaseBrowserClient().auth.signOut();
    router.replace("/login");
    router.refresh();
  }
  return (
    <DropdownMenu>
      <DropdownMenuTrigger render={<Button variant="ghost" className="gap-2 px-1.5" aria-label="Account menu" />}>
        <Avatar className="size-7">
          <AvatarFallback className="text-xs">{initials}</AvatarFallback>
        </Avatar>
        <span className="hidden text-left leading-tight md:block">
          <span className="block text-xs font-medium">{me?.full_name ?? me?.email}</span>
          <span className="block text-[11px] text-muted-foreground">{me ? titleCase(me.role) : ""}</span>
        </span>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-56">
        <DropdownMenuGroup>
          <DropdownMenuLabel>
            <span className="block truncate text-sm">{me?.email}</span>
            <span className="block text-xs font-normal text-muted-foreground">Role: {me ? titleCase(me.role) : "—"}</span>
          </DropdownMenuLabel>
        </DropdownMenuGroup>
        <DropdownMenuSeparator />
        <DropdownMenuItem disabled>
          <UserRound className="size-4" /> Signed in with Supabase Auth
        </DropdownMenuItem>
        <DropdownMenuItem onClick={signOut}>
          <LogOut className="size-4" /> Sign out
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

export function Header() {
  const [open, setOpen] = useState(false);
  return (
    <header className="sticky top-0 z-30 flex h-14 items-center gap-3 border-b bg-background/85 px-4 backdrop-blur sm:px-6">
      <Button variant="ghost" size="icon" className="lg:hidden" aria-label="Open navigation" onClick={() => setOpen(true)}>
        <Menu className="size-5" />
      </Button>
      <Sheet open={open} onOpenChange={setOpen}>
        <SheetContent side="left" className="w-72 gap-6 p-4">
          <SheetHeader className="p-0">
            <SheetTitle className="sr-only">Navigation</SheetTitle>
            <Brand />
          </SheetHeader>
          <SidebarNav onNavigate={() => setOpen(false)} />
        </SheetContent>
      </Sheet>
      <Crumbs />
      <div className="ml-auto flex items-center gap-1">
        <Notifications />
        <ThemeToggle />
        <UserMenu />
      </div>
    </header>
  );
}
