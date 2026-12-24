"use client";

import { workspaceNavigation } from "@schoolos/types";
import { Avatar, Badge, Button, Logo, ThemeToggle, cn } from "@schoolos/ui";
import { ArrowLeftRight, Bell, LogOut, Menu, X } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { NavIcon } from "@/lib/icons";
import { roleLabel } from "@/lib/format";
import { useUnread } from "@/lib/notices";
import { useSession } from "@/lib/session";

const ROOT = "/app";

function Nav({ onNavigate }: { onNavigate?: () => void }) {
  const pathname = usePathname();
  const { session } = useSession();
  const groups = workspaceNavigation(session.permissions);
  return (
    <nav aria-label="Workspace" className="grid gap-6">
      {groups.map((group, gi) => (
        <div key={group.label ?? `g${gi}`} className="grid gap-0.5">
          {group.label ? (
            <p className="px-3 pb-1 text-xs font-semibold uppercase tracking-wider text-muted-foreground">{group.label}</p>
          ) : null}
          {group.items.map((item) => {
            const to = item.href ? `${ROOT}/${item.href}` : ROOT;
            const active = item.href ? pathname === to || pathname.startsWith(`${to}/`) : pathname === ROOT;
            return (
              <Link
                key={item.id}
                href={to}
                onClick={onNavigate}
                aria-current={active ? "page" : undefined}
                className={cn(
                  "flex h-10 items-center gap-3 rounded-md px-3 text-sm font-medium transition-colors",
                  active ? "bg-primary-soft text-primary-soft-foreground" : "text-muted-foreground hover:bg-muted hover:text-foreground",
                )}
              >
                <NavIcon name={item.icon} className="size-[18px] shrink-0" />
                {item.label}
              </Link>
            );
          })}
        </div>
      ))}
    </nav>
  );
}

function SidebarFooter() {
  const { session, signOut } = useSession();
  const switchable = session.contexts.filter((c) => c.available).length > 1;
  return (
    <div className="grid gap-1 border-t border-border pt-3">
      {switchable ? (
        <Button asChild variant="ghost" className="justify-start">
          <Link href="/select-workspace">
            <ArrowLeftRight aria-hidden /> Switch workspace
          </Link>
        </Button>
      ) : null}
      <Button variant="ghost" className="justify-start" onClick={() => void signOut()}>
        <LogOut aria-hidden /> Sign out
      </Button>
      <ThemeToggle className="mx-1 mt-1 self-start" />
    </div>
  );
}

/** Authenticated workspace frame. Navigation is derived from server-granted permissions. */
export function WorkspaceShell({ children }: { children: React.ReactNode }) {
  const { session, can } = useSession();
  const [open, setOpen] = useState(false);
  const pathname = usePathname();
  useEffect(() => setOpen(false), [pathname]);
  const ctx = session.context;
  const notices = ctx?.kind !== "platform" && can("notices.read");
  const unread = useUnread(notices, pathname);
  const place = ctx?.kind === "platform" ? "SchoolOS platform" : (ctx?.school_name ?? "");

  return (
    <div className="min-h-dvh lg:grid lg:grid-cols-[260px_1fr]">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-4 focus:z-[60] focus:rounded-md focus:bg-surface focus:px-3 focus:py-2"
      >
        Skip to content
      </a>
      <aside className="sticky top-0 hidden h-dvh print:!hidden flex-col gap-6 border-r border-border bg-surface px-3 py-5 lg:flex">
        <Link href={ROOT} className="px-3">
          <Logo />
        </Link>
        <div className="mx-1 rounded-lg border border-border bg-surface-sunken px-3 py-2.5">
          <p className="text-xs text-muted-foreground">{ctx?.kind === "platform" ? "Workspace" : "School"}</p>
          <p className="truncate text-sm font-semibold">{place}</p>
        </div>
        <div className="flex-1 overflow-y-auto">
          <Nav />
        </div>
        <SidebarFooter />
      </aside>

      {open ? (
        <div className="fixed inset-0 z-50 lg:hidden" role="dialog" aria-modal="true" aria-label="Navigation">
          <button
            type="button"
            aria-label="Close navigation"
            className="absolute inset-0 animate-fade-in bg-black/40"
            onClick={() => setOpen(false)}
          />
          <div className="absolute inset-y-0 left-0 flex w-72 animate-pop-in flex-col gap-6 bg-surface px-3 py-5 shadow-lg">
            <div className="flex items-center justify-between px-3">
              <Logo />
              <Button variant="ghost" size="icon" aria-label="Close navigation" onClick={() => setOpen(false)}>
                <X aria-hidden />
              </Button>
            </div>
            <p className="truncate px-3 text-sm font-semibold">{place}</p>
            <div className="flex-1 overflow-y-auto">
              <Nav onNavigate={() => setOpen(false)} />
            </div>
            <SidebarFooter />
          </div>
        </div>
      ) : null}

      <div className="flex min-w-0 flex-col">
        <header className="sticky top-0 z-30 flex h-16 print:hidden items-center justify-between gap-3 border-b border-border bg-background/95 px-4 backdrop-blur sm:px-6">
          <div className="flex min-w-0 items-center gap-2">
            <Button variant="ghost" size="icon" className="lg:hidden" aria-label="Open navigation" onClick={() => setOpen(true)}>
              <Menu aria-hidden />
            </Button>
            {ctx ? <Badge tone="primary">{roleLabel(ctx.role)}</Badge> : null}
            {ctx?.school_status === "approved" ? <Badge tone="warning">Setup pending</Badge> : null}
          </div>
          <div className="flex min-w-0 items-center gap-3">
            {notices ? (
              <Button asChild variant="ghost" size="icon" className="relative">
                <Link href={`${ROOT}/notices`} aria-label={unread ? `Notifications, ${unread} unread` : "Notifications"}>
                  <Bell aria-hidden />
                  {unread ? (
                    <span
                      aria-hidden
                      className="absolute right-0 top-0 grid h-5 min-w-5 place-items-center rounded-full bg-primary px-1 text-xs font-semibold text-primary-foreground"
                    >
                      {unread > 99 ? "99+" : unread}
                    </span>
                  ) : null}
                </Link>
              </Button>
            ) : null}
            <span className="hidden truncate text-sm font-medium sm:inline">{session.user.full_name}</span>
            <Avatar name={session.user.full_name} size={34} />
          </div>
        </header>
        <main id="main" className="mx-auto w-full max-w-6xl flex-1 px-4 py-8 sm:px-6 print:max-w-none print:p-0">
          {children}
        </main>
      </div>
    </div>
  );
}
