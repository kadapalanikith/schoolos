import { Badge, Button, LogoSymbol } from "@schoolos/ui";
import {
  ArrowRight,
  Award,
  CalendarCheck,
  ChevronDown,
  Layers,
  LockKeyhole,
  Megaphone,
  QrCode,
  ShieldCheck,
  Smartphone,
  Users,
  Wallet,
  WifiOff,
} from "lucide-react";
import Link from "next/link";
import { AttendanceDemo } from "@/components/attendance-demo";
import { PhonePreview } from "@/components/phone-preview";
import { RoleTabs } from "@/components/role-tabs";

type Status = "foundation" | "building" | "planned";
const statusBadge: Record<Status, { tone: "success" | "accent" | "neutral"; label: string }> = {
  foundation: { tone: "success", label: "Foundation built" },
  building: { tone: "accent", label: "Next up" },
  planned: { tone: "neutral", label: "Planned" },
};

const modules: Array<{ Icon: typeof Users; title: string; body: string; status: Status }> = [
  {
    Icon: CalendarCheck,
    title: "Attendance",
    body: "Manual registers and short-lived QR codes, with parents told the same morning.",
    status: "planned",
  },
  {
    Icon: Users,
    title: "Students, staff & guardians",
    body: "Admissions, profiles and guardian links — including parents with more than one child.",
    status: "planned",
  },
  {
    Icon: Layers,
    title: "Academic structure",
    body: "Academic years, classes, sections, subjects and timetables, set up once per year.",
    status: "planned",
  },
  {
    Icon: Award,
    title: "Exams & report cards",
    body: "Exam schedules, marks entry that works on a phone, and report cards parents can read.",
    status: "planned",
  },
  {
    Icon: Wallet,
    title: "Fees",
    body: "Fee structures, dues and receipts. Unpaid fees never block a child's attendance or results.",
    status: "planned",
  },
  {
    Icon: Megaphone,
    title: "Notices",
    body: "Messages to a class, a section or the whole school — with a record that stays in the school.",
    status: "planned",
  },
];

const roadmap: Array<{ phase: string; title: string; body: string; status: Status }> = [
  {
    phase: "P0",
    title: "Foundation",
    body: "Research, brand, design system, architecture and tenant-isolated database foundation.",
    status: "foundation",
  },
  {
    phase: "P1",
    title: "Accounts & schools",
    body: "Sign-in, school registration with platform approval, roles and user management.",
    status: "building",
  },
  {
    phase: "P2",
    title: "The school day",
    body: "Students, staff, guardians, academic structure, timetable and attendance (manual + QR).",
    status: "planned",
  },
  { phase: "P3", title: "Results & fees", body: "Exams, marks, report cards, fees, portals and notifications.", status: "planned" },
  {
    phase: "P4",
    title: "Ready for scale",
    body: "Reports, analytics, security hardening, end-to-end testing and production launch.",
    status: "planned",
  },
];

const faqs = [
  {
    q: "Can my school use SchoolOS today?",
    a: "Not yet for daily operations. SchoolOS is in active development. You can register your school now: every application is reviewed, and approved schools get early access to each module as it becomes ready.",
  },
  {
    q: "How does school registration work?",
    a: "Any school can register. Every registration is reviewed by the SchoolOS team before the school's workspace is activated, so that only genuine schools get access to student data tools.",
  },
  {
    q: "Is each school's data kept separate?",
    a: "Yes. Every record belongs to exactly one school, and isolation is enforced both in the application and inside the database itself using PostgreSQL row-level security.",
  },
  {
    q: "Will it work on basic Android phones and slow networks?",
    a: "That is a design requirement. The mobile app targets low-end Android devices, keeps screens light, and is being designed so teachers can mark attendance even when the connection drops.",
  },
  {
    q: "Which languages will be supported?",
    a: "English first, with Telugu planned early and the interface built for additional Indian languages.",
  },
  {
    q: "What will it cost?",
    a: "Pricing will be published before general availability. Our intent is simple per-student pricing per academic year, with no charge to parents or students for using the apps.",
  },
];

export default function HomePage() {
  return (
    <>
      {/* Hero */}
      <section className="relative overflow-hidden">
        <div
          aria-hidden
          className="bg-register absolute inset-0 opacity-70 [mask-image:linear-gradient(to_bottom,black,transparent_85%)]"
        />
        <div className="relative mx-auto grid max-w-6xl items-center gap-12 px-5 pb-20 pt-14 sm:pt-20 lg:grid-cols-[1.15fr_1fr]">
          <div className="reveal min-w-0">
            <Badge tone="accent" className="mb-6">
              <span aria-hidden className="size-1.5 rounded-full bg-accent-soft-foreground" />
              In development · registering schools for early access
            </Badge>
            <h1 className="font-display text-[2.6rem] font-bold leading-[1.02] tracking-[-0.035em] sm:text-6xl">
              The whole school day, <span className="text-primary sm:whitespace-nowrap">in one calm place.</span>
            </h1>
            <p className="mt-6 max-w-xl text-lg text-muted-foreground">
              SchoolOS brings attendance, academics, exams, fees and parent communication together — on the web and on the phone everyone
              already carries. Designed for teachers with forty students and forty minutes.
            </p>
            <div className="mt-8 flex flex-col gap-3 sm:flex-row">
              <Button asChild size="lg">
                <Link href="/register">
                  Register your school <ArrowRight aria-hidden />
                </Link>
              </Button>
              <Button asChild size="lg" variant="secondary">
                <Link href="#attendance">See attendance in action</Link>
              </Button>
            </div>
            <p className="mt-6 text-sm text-muted-foreground">
              For schools of every size · Web, Android and iOS · English, with Telugu planned
            </p>
          </div>
          <div className="reveal min-w-0 [animation-delay:120ms]">
            <PhonePreview />
          </div>
        </div>
      </section>

      {/* Principles */}
      <section id="product" aria-labelledby="principles-title" className="border-y border-border bg-surface">
        <div className="mx-auto max-w-6xl px-5 py-20">
          <h2 id="principles-title" className="max-w-2xl font-display text-3xl font-semibold tracking-tight sm:text-4xl">
            School software that respects everyone's time.
          </h2>
          <div className="mt-10 grid gap-px overflow-hidden rounded-xl border border-border bg-border md:grid-cols-3">
            {[
              {
                n: "01",
                t: "Teachers teach, not type",
                b: "The most common tasks take the fewest taps. Attendance starts with everyone present; you only touch the exceptions.",
              },
              {
                n: "02",
                t: "Parents understand at a glance",
                b: "Today's attendance, the latest marks and new notices — on the first screen, in plain language, without menus.",
              },
              {
                n: "03",
                t: "Every school's data stays its own",
                b: "Built multi-tenant from the first line of code, with isolation enforced in the database and an audit trail for sensitive actions.",
              },
            ].map((p) => (
              <div key={p.n} className="bg-surface p-7">
                <span className="font-mono text-xs font-semibold text-accent-soft-foreground">{p.n}</span>
                <h3 className="mt-3 text-lg font-semibold">{p.t}</h3>
                <p className="mt-2 text-sm text-muted-foreground">{p.b}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Modules */}
      <section aria-labelledby="modules-title" className="mx-auto max-w-6xl px-5 py-20">
        <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
          <div>
            <p className="text-sm font-semibold text-primary">One platform</p>
            <h2 id="modules-title" className="mt-2 font-display text-3xl font-semibold tracking-tight sm:text-4xl">
              Everything a school runs on.
            </h2>
          </div>
          <p className="max-w-sm text-sm text-muted-foreground">
            Each module shows its honest status. We will not call something available until it is.
          </p>
        </div>
        <ul className="mt-10 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {modules.map(({ Icon, title, body, status }) => (
            <li key={title} className="group rounded-xl border border-border bg-surface p-6 transition-shadow hover:shadow-md">
              <div className="flex items-start justify-between">
                <span className="flex size-11 items-center justify-center rounded-lg bg-primary-soft text-primary-soft-foreground">
                  <Icon className="size-5" aria-hidden />
                </span>
                <Badge tone={statusBadge[status].tone}>{statusBadge[status].label}</Badge>
              </div>
              <h3 className="mt-5 text-base font-semibold">{title}</h3>
              <p className="mt-1.5 text-sm text-muted-foreground">{body}</p>
            </li>
          ))}
        </ul>
      </section>

      {/* Roles */}
      <section id="roles" aria-labelledby="roles-title" className="border-y border-border bg-surface-sunken">
        <div className="mx-auto max-w-6xl px-5 py-20">
          <p className="text-sm font-semibold text-primary">Five roles, five experiences</p>
          <h2 id="roles-title" className="mt-2 max-w-2xl font-display text-3xl font-semibold tracking-tight sm:text-4xl">
            Everyone sees what they need — and nothing they don't.
          </h2>
          <div className="mt-10">
            <RoleTabs />
          </div>
        </div>
      </section>

      {/* Attendance */}
      <section id="attendance" aria-labelledby="attendance-title" className="mx-auto max-w-6xl px-5 py-20">
        <div className="grid items-start gap-12 lg:grid-cols-[1fr_1.2fr]">
          <div className="min-w-0 lg:sticky lg:top-24">
            <p className="text-sm font-semibold text-primary">Attendance, rethought</p>
            <h2 id="attendance-title" className="mt-2 font-display text-3xl font-semibold tracking-tight sm:text-4xl">
              Mark a class in the time it takes to say good morning.
            </h2>
            <ol className="mt-8 grid gap-5">
              {[
                ["Open your period", "Today's classes are waiting on the first screen."],
                ["Everyone starts present", "Most students are in class. You never tap them."],
                ["Tap the exceptions", "Absent, late or on leave — one tap each, with clear labels and icons."],
                ["Submit once", "Parents of absent students hear about it the same morning."],
              ].map(([t, b], i) => (
                <li key={t} className="flex gap-4">
                  <span className="flex size-8 shrink-0 items-center justify-center rounded-full bg-accent font-display text-sm font-bold text-accent-foreground">
                    {i + 1}
                  </span>
                  <div>
                    <p className="font-semibold">{t}</p>
                    <p className="text-sm text-muted-foreground">{b}</p>
                  </div>
                </li>
              ))}
            </ol>
            <div className="mt-8 flex gap-4 rounded-xl border border-border bg-surface p-5">
              <QrCode className="size-6 shrink-0 text-primary" aria-hidden />
              <div>
                <p className="font-semibold">QR attendance, done safely</p>
                <p className="mt-1 text-sm text-muted-foreground">
                  QR codes will be short-lived and signed, validated on the server, protected against replay and duplicates, and recorded in
                  the audit log. No face recognition, no biometrics.
                </p>
              </div>
            </div>
          </div>
          <div className="min-w-0">
            <AttendanceDemo />
            <p className="mt-3 text-center text-xs text-muted-foreground">
              A working demonstration of the interaction pattern with fictional names. Nothing you tap is saved or sent.
            </p>
          </div>
        </div>
      </section>

      {/* Mobile */}
      <section id="mobile" aria-labelledby="mobile-title" className="bg-chalkboard">
        <div className="mx-auto grid max-w-6xl gap-10 px-5 py-20 md:grid-cols-2 md:items-center">
          <div>
            <p className="text-sm font-semibold text-[#FBBD4D]">Android &amp; iOS</p>
            <h2 id="mobile-title" className="mt-2 font-display text-3xl font-semibold tracking-tight sm:text-4xl">
              Made for the phone in every teacher's pocket.
            </h2>
            <p className="mt-4 text-[#c9d1cc]">
              One app for teachers, parents and students, with the same calm design as the web. Built to run well on affordable Android
              phones and patchy networks.
            </p>
          </div>
          <ul className="grid gap-3 sm:grid-cols-2">
            {[
              { Icon: Smartphone, t: "Low-end Android first", b: "Light screens and small downloads." },
              { Icon: WifiOff, t: "Designed for weak signal", b: "Attendance that survives a dropped connection." },
              { Icon: Users, t: "One login, many children", b: "Parents switch between children in a tap." },
              { Icon: LockKeyhole, t: "Private by default", b: "No ads, no tracking, nothing sold." },
            ].map(({ Icon, t, b }) => (
              <li key={t} className="rounded-xl border border-white/10 bg-white/[0.04] p-5">
                <Icon className="size-5 text-[#FBBD4D]" aria-hidden />
                <p className="mt-3 font-semibold">{t}</p>
                <p className="mt-1 text-sm text-[#c9d1cc]">{b}</p>
              </li>
            ))}
          </ul>
        </div>
      </section>

      {/* Trust */}
      <section aria-labelledby="trust-title" className="mx-auto max-w-6xl px-5 py-20">
        <div className="grid gap-10 md:grid-cols-[1fr_1.3fr]">
          <div>
            <ShieldCheck className="size-8 text-primary" aria-hidden />
            <h2 id="trust-title" className="mt-4 font-display text-3xl font-semibold tracking-tight">
              Children's data deserves more care, not less.
            </h2>
          </div>
          <ul className="grid gap-4 sm:grid-cols-2">
            {[
              ["Isolated by design", "Every record belongs to one school; the database itself refuses cross-school access."],
              ["Collect only what's needed", "Data minimisation is a requirement, not a setting. Sensitive identifiers stay optional."],
              ["Parental consent", "Consent and retention are being designed around India's Digital Personal Data Protection Act."],
              ["Every sensitive action recorded", "An append-only audit trail shows who changed what, and when."],
            ].map(([t, b]) => (
              <li key={t} className="border-l-2 border-accent pl-4">
                <p className="font-semibold">{t}</p>
                <p className="mt-1 text-sm text-muted-foreground">{b}</p>
              </li>
            ))}
          </ul>
        </div>
      </section>

      {/* Pricing */}
      <section id="pricing" aria-labelledby="pricing-title" className="border-y border-border bg-surface">
        <div className="mx-auto max-w-6xl px-5 py-20">
          <p className="text-sm font-semibold text-primary">Pricing</p>
          <h2 id="pricing-title" className="mt-2 font-display text-3xl font-semibold tracking-tight sm:text-4xl">
            Simple, per-student, per-year.
          </h2>
          <p className="mt-3 max-w-2xl text-muted-foreground">
            Prices will be published before general availability. This is how pricing is structured, so schools can plan.
          </p>
          <div className="mt-10 grid gap-4 lg:grid-cols-3">
            {[
              {
                name: "Early access",
                who: "Pilot schools helping shape SchoolOS",
                points: ["Core modules as each phase ships", "Direct line to the product team", "Help moving your existing records"],
                cta: "Register your school",
                featured: false,
              },
              {
                name: "School",
                who: "A single school, any size",
                points: ["Every module and every role", "Web, Android and iOS apps", "Parents and students never pay to use the apps"],
                cta: "Register your school",
                featured: true,
              },
              {
                name: "Group",
                who: "Trusts and chains with several schools",
                points: ["Everything in School, per campus", "Group-level reporting (planned)", "Consolidated billing"],
                cta: "Talk to us",
                featured: false,
              },
            ].map((t) => (
              <div
                key={t.name}
                className={`flex flex-col rounded-xl border p-6 ${t.featured ? "border-primary shadow-md ring-1 ring-primary" : "border-border"}`}
              >
                <div className="flex items-center justify-between">
                  <h3 className="font-display text-xl font-semibold">{t.name}</h3>
                  {t.featured ? <Badge tone="primary">Most schools</Badge> : null}
                </div>
                <p className="mt-1 text-sm text-muted-foreground">{t.who}</p>
                <p className="mt-6 font-display text-2xl font-semibold">Announced before launch</p>
                <ul className="mt-6 grid flex-1 gap-2.5 text-sm">
                  {t.points.map((p) => (
                    <li key={p} className="flex gap-2.5">
                      <span aria-hidden className="mt-1.5 size-1.5 shrink-0 rounded-full bg-primary" />
                      {p}
                    </li>
                  ))}
                </ul>
                <Button asChild variant={t.featured ? "primary" : "secondary"} className="mt-8">
                  <Link href={t.cta === "Talk to us" ? "/contact" : "/register"}>{t.cta}</Link>
                </Button>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Roadmap */}
      <section id="roadmap" aria-labelledby="roadmap-title" className="mx-auto max-w-6xl px-5 py-20">
        <p className="text-sm font-semibold text-primary">Built in the open</p>
        <h2 id="roadmap-title" className="mt-2 font-display text-3xl font-semibold tracking-tight sm:text-4xl">
          Where SchoolOS is today.
        </h2>
        <ol className="mt-10 grid gap-4 md:grid-cols-5">
          {roadmap.map((r) => (
            <li key={r.phase} className="rounded-xl border border-border bg-surface p-5">
              <div className="flex items-center justify-between gap-2">
                <span className="font-mono text-sm font-semibold">{r.phase}</span>
                <Badge tone={statusBadge[r.status].tone}>{statusBadge[r.status].label}</Badge>
              </div>
              <p className="mt-4 font-semibold">{r.title}</p>
              <p className="mt-1 text-sm text-muted-foreground">{r.body}</p>
            </li>
          ))}
        </ol>
      </section>

      {/* FAQ */}
      <section id="faq" aria-labelledby="faq-title" className="border-t border-border bg-surface-sunken">
        <div className="mx-auto max-w-3xl px-5 py-20">
          <h2 id="faq-title" className="font-display text-3xl font-semibold tracking-tight sm:text-4xl">
            Questions schools ask
          </h2>
          <div className="mt-8 divide-y divide-border rounded-xl border border-border bg-surface">
            {faqs.map((f) => (
              <details key={f.q} className="group px-5">
                <summary className="flex min-h-14 cursor-pointer list-none items-center justify-between gap-4 py-4 font-semibold [&::-webkit-details-marker]:hidden">
                  {f.q}
                  <ChevronDown className="size-5 shrink-0 text-muted-foreground transition-transform group-open:rotate-180" aria-hidden />
                </summary>
                <p className="pb-5 text-muted-foreground">{f.a}</p>
              </details>
            ))}
          </div>
        </div>
      </section>

      {/* Final CTA */}
      <section aria-labelledby="cta-title" className="bg-chalkboard">
        <div className="mx-auto flex max-w-6xl flex-col items-start gap-6 px-5 py-16 md:flex-row md:items-center md:justify-between">
          <div className="flex items-center gap-5">
            <LogoSymbol className="size-14 shrink-0 [--logo-cell:#71BFAD]" title={null} />
            <div>
              <h2 id="cta-title" className="font-display text-2xl font-semibold sm:text-3xl">
                Bring your school to SchoolOS.
              </h2>
              <p className="mt-1 text-[#c9d1cc]">Register now. Every school is reviewed before activation.</p>
            </div>
          </div>
          <Button asChild size="lg" variant="accent">
            <Link href="/register">
              Register your school <ArrowRight aria-hidden />
            </Link>
          </Button>
        </div>
      </section>
    </>
  );
}
