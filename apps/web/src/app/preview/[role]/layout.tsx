import { ROLES, type Role } from "@schoolos/types";
import { notFound } from "next/navigation";
import { AppShell } from "@/components/app-shell";

const SAMPLE_USER: Record<Role, string> = {
  platform_super_admin: "Platform Admin",
  school_admin: "School Admin",
  accountant: "Accountant",
  teacher: "Class Teacher",
  student: "Student",
  parent: "Parent",
};

export function generateStaticParams() {
  return ROLES.map((role) => ({ role }));
}

export default async function RolePreviewLayout({ children, params }: { children: React.ReactNode; params: Promise<{ role: string }> }) {
  const { role } = await params;
  if (!ROLES.includes(role as Role)) notFound();
  const r = role as Role;
  return (
    <AppShell
      role={r}
      basePath={`/preview/${r}`}
      userName={SAMPLE_USER[r]}
      schoolName={r === "platform_super_admin" ? undefined : "Your school"}
    >
      {children}
    </AppShell>
  );
}
