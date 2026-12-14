import { cn } from "../lib/cn";

/**
 * The SchoolOS "Day Grid" symbol: three timetable cells and one marigold circle —
 * the system in service of the individual learner. Geometry mirrors
 * assets/branding/logo/schoolos-symbol.svg (64-unit grid).
 */
export function LogoSymbol({ className, title = "SchoolOS" }: { className?: string; title?: string | null }) {
  return (
    <svg
      viewBox="0 0 64 64"
      className={cn("size-8", className)}
      role={title ? "img" : undefined}
      aria-label={title ?? undefined}
      aria-hidden={title ? undefined : true}
    >
      <rect x="6" y="6" width="24" height="24" rx="7" fill="var(--logo-cell, var(--primary))" />
      <rect x="6" y="34" width="24" height="24" rx="7" fill="var(--logo-cell, var(--primary))" />
      <rect x="34" y="34" width="24" height="24" rx="7" fill="var(--logo-cell, var(--primary))" />
      <circle cx="46" cy="18" r="12" fill="var(--logo-dot, #F5A524)" />
    </svg>
  );
}

export function Logo({ className, symbolClassName }: { className?: string; symbolClassName?: string }) {
  return (
    <span className={cn("inline-flex items-center gap-2.5", className)}>
      <LogoSymbol className={symbolClassName} title={null} />
      <span className="font-display text-[1.2em] font-bold tracking-[-0.02em] text-foreground">
        School<span className="text-primary">OS</span>
      </span>
      <span className="sr-only">SchoolOS</span>
    </span>
  );
}
