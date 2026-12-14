"use client";

import { NAVIGATION, type NavItem, ROLE_LABELS, type Role } from "@schoolos/types";
import { Avatar, Badge, Button, Logo, ThemeToggle, cn } from "@schoolos/ui";
import { Menu, X } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { NavIcon } from "@/lib/icons";

export interface AppShellProps {
  role: Role;
  /** Base path of this workspace, e.g. /preview/teacher. */
  basePath: string;
  userName: string;
  schoolName?: string;
  children: React.ReactNode;
}

function href(basePath: string, item: NavItem) {
  return item.path ? `${basePath}/${item.path}` : basePath;
}

function Sidebar({ role, basePath, onNavigate }: { role: Role; basePath: string; onNavigate?: () => void }) {
  const pathname = usePathname();
  return (
    <nav aria-label={`${ROLE_LABELS[role]} navigation`} className="grid gap-6">
      {NAVIGATION[role].map((group, gi) => (
        <div key={group.label ?? gi} className="grid gap-0.5">
          {group.label ? (
            <p className="px-3 pb-1 text-xs font-semibold uppercase tracking-wider text-muted-foreground">{group.label}</p>
          ) : null}
          {group.items.map((item) => {
            const to = href(basePath, item);
            const active = pathname === to;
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

/** Role-aware application frame: sidebar on desktop, drawer on small screens. */
export function AppShell({ role, basePath, userName, schoolName, children }: AppShellProps) {
  const [open, setOpen] = useState(false);
  const pathname = usePathname();
  useEffect(() => setOpen(false), [pathname]);

  return (
    <div className="min-h-dvh lg:grid lg:grid-cols-[260px_1fr]">
      <aside className="sticky top-0 hidden h-dvh flex-col gap-6 border-r border-border bg-surface px-3 py-5 lg:flex">
        <Link href="/" className="px-3">
          <Logo />
        </Link>
        {schoolName ? (
          <div className="mx-1 rounded-lg border border-border bg-surface-sunken px-3 py-2.5">
            <p className="text-xs text-muted-foreground">School</p>
            <p className="truncate text-sm font-semibold">{schoolName}</p>
          </div>
        ) : null}
        <div className="flex-1 overflow-y-auto">
          <Sidebar role={role} basePath={basePath} />
        </div>
        <ThemeToggle className="mx-1 self-start" />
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
            <div className="flex-1 overflow-y-auto">
              <Sidebar role={role} basePath={basePath} onNavigate={() => setOpen(false)} />
            </div>
            <ThemeToggle className="mx-1 self-start" />
          </div>
        </div>
      ) : null}

      <div className="flex min-w-0 flex-col">
        <header className="sticky top-0 z-30 flex h-16 items-center justify-between gap-3 border-b border-border bg-background/95 px-4 backdrop-blur sm:px-6">
          <div className="flex items-center gap-2">
            <Button variant="ghost" size="icon" className="lg:hidden" aria-label="Open navigation" onClick={() => setOpen(true)}>
              <Menu aria-hidden />
            </Button>
            <Badge tone="accent">{ROLE_LABELS[role]} workspace · preview</Badge>
          </div>
          <div className="flex items-center gap-3">
            <span className="hidden text-sm font-medium sm:inline">{userName}</span>
            <Avatar name={userName} size={34} />
          </div>
        </header>
        <main id="main" className="mx-auto w-full max-w-6xl flex-1 px-4 py-8 sm:px-6">
          {children}
        </main>
      </div>
    </div>
  );
}
