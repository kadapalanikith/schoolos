import { Logo, ThemeToggle } from "@schoolos/ui";
import Link from "next/link";

/** Centered single-task layout for sign-in, invitations and recovery. */
export function AuthLayout({
  title,
  description,
  children,
  footer,
}: {
  title: string;
  description?: React.ReactNode;
  children: React.ReactNode;
  footer?: React.ReactNode;
}) {
  return (
    <div className="flex min-h-dvh flex-col bg-surface-sunken">
      <header className="flex items-center justify-between px-4 py-4 sm:px-8">
        <Link href="/" aria-label="SchoolOS home">
          <Logo />
        </Link>
        <ThemeToggle />
      </header>
      <main id="main" className="flex flex-1 items-start justify-center px-4 pb-16 pt-6 sm:pt-12">
        <div className="w-full max-w-md">
          <div className="rounded-xl border border-border bg-surface p-6 shadow-sm sm:p-8">
            <h1 className="font-display text-2xl font-semibold tracking-tight">{title}</h1>
            {description ? <div className="mt-1.5 text-sm text-muted-foreground">{description}</div> : null}
            <div className="mt-6">{children}</div>
          </div>
          {footer ? <div className="mt-5 text-center text-sm text-muted-foreground">{footer}</div> : null}
        </div>
      </main>
    </div>
  );
}
