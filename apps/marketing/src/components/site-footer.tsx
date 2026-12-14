import { Logo } from "@schoolos/ui";
import Link from "next/link";
import { site } from "@/lib/site";

const columns = [
  {
    title: "Product",
    links: [
      { href: "/#product", label: "Features" },
      { href: "/#attendance", label: "Attendance" },
      { href: "/#mobile", label: "Mobile app" },
      { href: "/#roadmap", label: "Roadmap" },
    ],
  },
  {
    title: "Schools",
    links: [
      { href: "/register", label: "Register your school" },
      { href: "/#pricing", label: "Pricing" },
      { href: "/#faq", label: "FAQ" },
    ],
  },
  {
    title: "Company",
    links: [
      { href: "/contact", label: "Contact" },
      { href: "/privacy", label: "Privacy commitments" },
    ],
  },
];

export function SiteFooter() {
  return (
    <footer className="border-t border-border bg-surface-sunken">
      <div className="mx-auto grid max-w-6xl gap-10 px-5 py-14 md:grid-cols-[1.4fr_repeat(3,1fr)]">
        <div className="grid content-start gap-3">
          <Logo className="text-lg" />
          <p className="max-w-xs text-sm text-muted-foreground">
            School management for teachers, parents, students and administrators — built carefully, in the open.
          </p>
        </div>
        {columns.map((c) => (
          <div key={c.title}>
            <h2 className="text-sm font-semibold">{c.title}</h2>
            <ul className="mt-3 grid gap-2">
              {c.links.map((l) => (
                <li key={l.href}>
                  <Link href={l.href} className="text-sm text-muted-foreground hover:text-foreground">
                    {l.label}
                  </Link>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>
      <div className="border-t border-border">
        <div className="mx-auto flex max-w-6xl flex-col gap-2 px-5 py-6 text-sm text-muted-foreground sm:flex-row sm:justify-between">
          <p>© {new Date().getFullYear()} SchoolOS. In active development.</p>
          <a href={`mailto:${site.contactEmail}`} className="hover:text-foreground">
            {site.contactEmail}
          </a>
        </div>
      </div>
    </footer>
  );
}
