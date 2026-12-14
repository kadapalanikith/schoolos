export const site = {
  name: "SchoolOS",
  url: process.env.NEXT_PUBLIC_SITE_URL ?? "http://localhost:3100",
  // Placeholder until a production domain exists — see docs/HANDOFF.md (Known issues).
  contactEmail: process.env.NEXT_PUBLIC_CONTACT_EMAIL ?? "hello@schoolos.example",
  description:
    "SchoolOS brings attendance, academics, exams, fees and parent communication into one calm, mobile-first platform for schools.",
};
