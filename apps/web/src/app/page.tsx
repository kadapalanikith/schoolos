import { NAVIGATION, ROLES, ROLE_LABELS } from "@schoolos/types";
import { Badge, Button, Callout, Card, CardDescription, CardHeader, CardTitle, Logo, ThemeToggle } from "@schoolos/ui";
import { ArrowRight, Palette } from "lucide-react";
import Link from "next/link";
import { ApiStatus } from "@/components/api-status";

export default function Home() {
  return (
    <div className="mx-auto grid max-w-4xl gap-10 px-5 py-12">
      <div className="flex items-center justify-between">
        <Logo className="text-lg" />
        <ThemeToggle />
      </div>
      <div className="grid gap-3">
        <Badge tone="accent" className="w-fit">
          P0 · Foundation
        </Badge>
        <h1 className="font-display text-4xl font-bold tracking-tight">SchoolOS workspace</h1>
        <p className="max-w-2xl text-muted-foreground">
          This is the authenticated application. Sign-in, school onboarding and role-based access arrive in P1. Until then you can review
          each role's navigation and the shared design system.
        </p>
      </div>
      <Callout tone="info" title="Nothing here uses real data">
        Workspace previews show structure and empty states only.
      </Callout>
      <section aria-labelledby="roles-heading" className="grid gap-4">
        <h2 id="roles-heading" className="text-lg font-semibold">
          Role workspaces
        </h2>
        <ul className="grid gap-3 sm:grid-cols-2">
          {ROLES.map((role) => {
            const count = NAVIGATION[role].reduce((n, g) => n + g.items.length, 0);
            return (
              <li key={role}>
                <Link href={`/preview/${role}`} className="group block rounded-lg focus-visible:outline-2">
                  <Card className="transition-shadow group-hover:shadow-md">
                    <CardHeader className="flex-row items-center justify-between pb-5">
                      <div>
                        <CardTitle>{ROLE_LABELS[role]}</CardTitle>
                        <CardDescription>{count} destinations</CardDescription>
                      </div>
                      <ArrowRight className="size-5 text-muted-foreground transition-transform group-hover:translate-x-0.5" aria-hidden />
                    </CardHeader>
                  </Card>
                </Link>
              </li>
            );
          })}
        </ul>
      </section>
      <div className="flex flex-wrap items-center gap-4">
        <Button asChild variant="secondary">
          <Link href="/design-system">
            <Palette aria-hidden /> Design system
          </Link>
        </Button>
        <ApiStatus />
      </div>
    </div>
  );
}
