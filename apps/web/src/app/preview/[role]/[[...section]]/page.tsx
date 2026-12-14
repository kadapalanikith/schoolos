import { NAVIGATION, ROLE_LABELS, type Role, findNavItem } from "@schoolos/types";
import { Badge, Button, Callout, EmptyState } from "@schoolos/ui";
import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { NavIcon } from "@/lib/icons";

type Params = Promise<{ role: Role; section?: string[] }>;

export function generateStaticParams() {
  return Object.entries(NAVIGATION).flatMap(([role, groups]) =>
    groups.flatMap((g) => g.items.map((i) => ({ role, section: i.path ? [i.path] : [] }))),
  );
}

export async function generateMetadata({ params }: { params: Params }): Promise<Metadata> {
  const { role, section } = await params;
  const item = findNavItem(role, section?.join("/") ?? "");
  return { title: `${item?.label ?? "Preview"} — ${ROLE_LABELS[role] ?? ""}` };
}

/**
 * Workspace preview: real navigation and information architecture with honest
 * empty states. No feature here is functional in P0 — each states its phase.
 */
export default async function PreviewSection({ params }: { params: Params }) {
  const { role, section } = await params;
  const path = section?.join("/") ?? "";
  const item = findNavItem(role, path);
  if (!item) notFound();

  return (
    <div className="grid gap-8">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-sm text-muted-foreground">{ROLE_LABELS[role]}</p>
          <h1 className="font-display text-3xl font-semibold tracking-tight">{item.label}</h1>
        </div>
        <Badge tone="neutral" className="self-start sm:self-auto">
          Available in {item.availableIn}
        </Badge>
      </div>
      <Callout tone="info" title="Workspace preview">
        This shows the navigation and structure designed for the {ROLE_LABELS[role].toLowerCase()} role. Sign-in arrives in P1; this area
        becomes functional in {item.availableIn}.
      </Callout>
      <EmptyState
        icon={<NavIcon name={item.icon} />}
        title={`${item.label} will appear here`}
        description={item.description}
        action={
          <Button asChild variant="secondary">
            <Link href="/design-system">View the design system</Link>
          </Button>
        }
      />
    </div>
  );
}
