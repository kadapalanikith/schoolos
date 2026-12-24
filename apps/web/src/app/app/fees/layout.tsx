"use client";

import { cn } from "@schoolos/ui";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useSession } from "@/lib/session";

const OFFICE = [
  ["Overview", "/app/fees", "fees.manage"],
  ["Students", "/app/fees/accounts", "fees.manage"],
  ["Invoices", "/app/fees/invoices", "fees.manage"],
  ["Payments", "/app/fees/payments", "fees.record_payments"],
  ["Approvals", "/app/fees/approvals", "fees.manage"],
  ["Daily close", "/app/fees/daily-close", "fees.record_payments"],
  ["Fee plans", "/app/fees/plans", "fees.manage"],
  ["Reports", "/app/fees/reports", "fees.reports.read"],
  ["Settings", "/app/fees/settings", "fees.approve"],
] as const;

/** The office moves between these pages all day, so they're one click apart; families have one page. */
export default function FeesLayout({ children }: { children: React.ReactNode }) {
  const { can } = useSession();
  const path = usePathname();
  if (!can("fees.manage")) return <>{children}</>;
  return (
    <>
      <nav aria-label="Fees" className="-mx-1 mb-6 overflow-x-auto print:hidden">
        <ul className="flex min-w-max gap-1 border-b border-border px-1">
          {OFFICE.filter(([, , p]) => can(p)).map(([label, href]) => {
            const active = href === "/app/fees" ? path === href : path.startsWith(href);
            return (
              <li key={href}>
                <Link
                  href={href}
                  aria-current={active ? "page" : undefined}
                  className={cn(
                    "-mb-px block border-b-2 px-3 py-2 text-sm font-medium focus-visible:outline-2 focus-visible:outline-ring",
                    active
                      ? "border-primary text-foreground"
                      : "border-transparent text-muted-foreground hover:border-border-strong hover:text-foreground",
                  )}
                >
                  {label}
                </Link>
              </li>
            );
          })}
        </ul>
      </nav>
      {children}
    </>
  );
}
