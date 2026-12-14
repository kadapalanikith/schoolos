import { palette, theme } from "@schoolos/tokens";
import {
  Avatar,
  Badge,
  Button,
  Callout,
  Card,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
  EmptyState,
  Field,
  Input,
  Logo,
  LogoSymbol,
  Skeleton,
  Spinner,
  StatusBadge,
  Textarea,
  ThemeToggle,
} from "@schoolos/ui";
import { ArrowLeft, Plus, Users } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";
import { DialogDemo, LoadingButtonDemo, SegmentedDemo } from "@/components/ds-interactive";
import { NavIcon, iconNames } from "@/lib/icons";

export const metadata: Metadata = { title: "Design system" };

function Section({ id, title, children, note }: { id: string; title: string; note?: string; children: React.ReactNode }) {
  return (
    <section aria-labelledby={id} className="grid gap-5 border-t border-border pt-10">
      <div>
        <h2 id={id} className="font-display text-2xl font-semibold tracking-tight">
          {title}
        </h2>
        {note ? <p className="mt-1 max-w-2xl text-sm text-muted-foreground">{note}</p> : null}
      </div>
      {children}
    </section>
  );
}

const roles = Object.keys(theme.light) as Array<keyof typeof theme.light>;

export default function DesignSystemPage() {
  return (
    <div className="mx-auto grid max-w-6xl gap-12 px-5 py-10">
      <header className="flex flex-wrap items-center justify-between gap-4">
        <div className="grid gap-2">
          <Link href="/" className="inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground">
            <ArrowLeft className="size-4" aria-hidden /> Workspace
          </Link>
          <h1 className="font-display text-4xl font-bold tracking-tight">Design system</h1>
          <p className="max-w-2xl text-muted-foreground">
            Living reference for @schoolos/tokens and @schoolos/ui. Toggle the theme to review both modes.
          </p>
        </div>
        <ThemeToggle />
      </header>

      <Section id="brand" title="Brand">
        <div className="flex flex-wrap items-center gap-8">
          <Logo className="text-2xl" symbolClassName="size-11" />
          <LogoSymbol className="size-16" />
          <LogoSymbol className="size-6" />
          <LogoSymbol className="size-4" />
        </div>
      </Section>

      <Section
        id="color"
        title="Colour"
        note="Chalkboard teal-green, marigold accent, warm paper/ink neutrals. Semantic roles below are what components use."
      >
        <div className="grid gap-3">
          {(["chalk", "marigold", "ink"] as const).map((name) => (
            <div key={name} className="grid gap-1.5">
              <p className="text-sm font-semibold capitalize">{name}</p>
              <div className="flex overflow-hidden rounded-lg border border-border">
                {Object.entries(palette[name]).map(([step, hex]) => (
                  <div key={step} className="h-14 flex-1" style={{ background: hex }} title={`${name}-${step} ${hex}`}>
                    <span className="sr-only">{`${name} ${step}: ${hex}`}</span>
                  </div>
                ))}
              </div>
            </div>
          ))}
        </div>
        <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
          {roles.map((r) => (
            <li key={r} className="flex items-center gap-3 rounded-lg border border-border bg-surface p-2.5">
              <span
                className="size-8 shrink-0 rounded-md border border-border"
                style={{ background: `var(--${r.replace(/[A-Z]/g, (m) => `-${m.toLowerCase()}`)})` }}
              />
              <span className="truncate font-mono text-xs">{r}</span>
            </li>
          ))}
        </ul>
      </Section>

      <Section
        id="type"
        title="Typography"
        note="Bricolage Grotesque for display, Figtree for interface text (16px body everywhere), JetBrains Mono for identifiers."
      >
        <div className="grid gap-4">
          <p className="font-display text-5xl font-bold tracking-[-0.03em]">The school day, organised</p>
          <p className="font-display text-3xl font-semibold tracking-tight">Class 7 · Section B</p>
          <p className="text-lg">Attendance for period 1 has not been submitted yet.</p>
          <p className="text-base">Body text is 16px with a 24px line height for comfortable reading on phones.</p>
          <p className="text-sm text-muted-foreground">Secondary text uses muted foreground, still meeting 4.5:1 contrast.</p>
          <p className="font-mono text-sm">ADM-2026-00142</p>
        </div>
      </Section>

      <Section id="buttons" title="Buttons" note="One primary action per view. Loading buttons block repeat submission.">
        <div className="flex flex-wrap items-center gap-3">
          <Button>Primary</Button>
          <Button variant="accent">Accent</Button>
          <Button variant="secondary">Secondary</Button>
          <Button variant="soft">Soft</Button>
          <Button variant="ghost">Ghost</Button>
          <Button variant="danger">Danger</Button>
          <Button variant="link">Link</Button>
          <Button disabled>Disabled</Button>
          <LoadingButtonDemo />
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <Button size="sm">Small</Button>
          <Button>Medium</Button>
          <Button size="lg">
            <Plus aria-hidden /> Large
          </Button>
          <Button size="icon" variant="secondary" aria-label="Add">
            <Plus aria-hidden />
          </Button>
        </div>
      </Section>

      <Section id="forms" title="Form fields" note="Visible labels, hints before errors, errors announced to screen readers.">
        <div className="grid max-w-2xl gap-5 sm:grid-cols-2">
          <Field label="Student name" hint="As it appears on the admission form" required>
            <Input placeholder="e.g. Divya Sri" />
          </Field>
          <Field label="Admission number" error="This admission number is already in use.">
            <Input defaultValue="ADM-2026-00142" className="font-mono" />
          </Field>
          <Field label="Notes" className="sm:col-span-2">
            <Textarea placeholder="Optional" />
          </Field>
        </div>
      </Section>

      <Section id="status" title="Status & feedback" note="Colour is never the only signal: every status pairs an icon and a label.">
        <div className="flex flex-wrap gap-2">
          <StatusBadge status="present" />
          <StatusBadge status="absent" />
          <StatusBadge status="late" />
          <StatusBadge status="leave" />
          <Badge tone="primary">Primary</Badge>
          <Badge tone="accent">New</Badge>
          <Badge tone="outline">Outline</Badge>
        </div>
        <SegmentedDemo />
        <div className="grid gap-3 lg:grid-cols-2">
          <Callout tone="info" title="Attendance closes at 10:30">
            You can still edit today's register until then.
          </Callout>
          <Callout tone="success" title="Attendance submitted">
            Parents of 3 absent students have been notified.
          </Callout>
          <Callout tone="warning" title="2 classes haven't taken attendance">
            Class 6A and Class 9C, period 1.
          </Callout>
          <Callout tone="danger" title="Couldn't save">
            You appear to be offline. Your changes are kept on this device and will be sent when you reconnect.
          </Callout>
        </div>
      </Section>

      <Section id="surfaces" title="Cards, dialogs, avatars">
        <div className="grid gap-4 lg:grid-cols-[1fr_1fr]">
          <Card>
            <CardHeader>
              <CardTitle>Class 7 · Section B</CardTitle>
              <CardDescription>Mathematics · Period 1 · 38 students</CardDescription>
            </CardHeader>
            <CardContent className="flex -space-x-2">
              {["Aarav Reddy", "Bhavya Naidu", "Charan Kumar", "Divya Sri", "Farhan Shaik"].map((n) => (
                <Avatar key={n} name={n} className="ring-2 ring-surface" />
              ))}
            </CardContent>
            <CardFooter className="justify-between">
              <span className="text-sm text-muted-foreground">Not yet marked</span>
              <Button size="sm">Take attendance</Button>
            </CardFooter>
          </Card>
          <div className="flex items-center gap-3">
            <DialogDemo />
          </div>
        </div>
      </Section>

      <Section
        id="states"
        title="Loading & empty states"
        note="Skeletons mirror the content they replace; empty states always offer the next step."
      >
        <div className="grid gap-4 lg:grid-cols-2">
          <div className="grid gap-3 rounded-lg border border-border bg-surface p-5" aria-busy="true" aria-label="Loading students">
            {[0, 1, 2].map((i) => (
              <div key={i} className="flex items-center gap-3">
                <Skeleton className="size-9 rounded-full" />
                <div className="grid flex-1 gap-1.5">
                  <Skeleton className="h-3.5 w-1/2" />
                  <Skeleton className="h-3 w-1/3" />
                </div>
              </div>
            ))}
            <div className="flex items-center gap-2 pt-2 text-sm text-muted-foreground">
              <Spinner className="size-4" /> Loading students…
            </div>
          </div>
          <EmptyState
            icon={<Users aria-hidden />}
            title="No students in this section yet"
            description="Add students one by one, or import them from a spreadsheet."
            action={
              <Button>
                <Plus aria-hidden /> Add students
              </Button>
            }
          />
        </div>
      </Section>

      <Section id="icons" title="Icons" note="Lucide, 1.5–2px stroke, always paired with a text label in navigation.">
        <ul className="grid grid-cols-3 gap-2 sm:grid-cols-6 lg:grid-cols-9">
          {iconNames.map((n) => (
            <li key={n} className="flex flex-col items-center gap-2 rounded-lg border border-border bg-surface p-3">
              <NavIcon name={n} className="size-5" />
              <span className="truncate text-[11px] text-muted-foreground">{n}</span>
            </li>
          ))}
        </ul>
      </Section>
    </div>
  );
}
