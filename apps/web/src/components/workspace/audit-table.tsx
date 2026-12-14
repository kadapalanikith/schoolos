"use client";

import type { AuditEntry } from "@schoolos/types";
import { Badge } from "@schoolos/ui";
import { formatDateTime, roleLabel } from "@/lib/format";

const tone = { success: "success", denied: "warning", failure: "danger" } as const;

export function AuditTable({ items, showSchool = false }: { items: AuditEntry[]; showSchool?: boolean }) {
  if (items.length === 0) return <p className="text-sm text-muted-foreground">No events yet.</p>;
  return (
    <div className="overflow-x-auto rounded-lg border border-border">
      <table className="w-full min-w-[640px] text-left text-sm">
        <caption className="sr-only">Audit events, newest first</caption>
        <thead className="bg-surface-sunken text-xs uppercase tracking-wide text-muted-foreground">
          <tr>
            <th scope="col" className="px-3 py-2 font-semibold">
              When
            </th>
            <th scope="col" className="px-3 py-2 font-semibold">
              Action
            </th>
            <th scope="col" className="px-3 py-2 font-semibold">
              Outcome
            </th>
            <th scope="col" className="px-3 py-2 font-semibold">
              Actor
            </th>
            <th scope="col" className="px-3 py-2 font-semibold">
              Target
            </th>
            {showSchool ? (
              <th scope="col" className="px-3 py-2 font-semibold">
                School
              </th>
            ) : null}
          </tr>
        </thead>
        <tbody>
          {items.map((e) => (
            <tr key={e.id} className="border-t border-border">
              <td className="whitespace-nowrap px-3 py-2 text-muted-foreground">{formatDateTime(e.created_at)}</td>
              <td className="px-3 py-2 font-mono text-xs">{e.action}</td>
              <td className="px-3 py-2">
                <Badge tone={tone[e.outcome]}>{e.outcome}</Badge>
              </td>
              <td className="px-3 py-2 text-xs text-muted-foreground">
                {e.actor_role ? roleLabel(e.actor_role) : e.actor_user_id ? "User" : "System / anonymous"}
                {e.actor_user_id ? <span className="block font-mono">{e.actor_user_id.slice(0, 8)}</span> : null}
              </td>
              <td className="px-3 py-2 text-xs text-muted-foreground">
                {e.entity_type}
                {e.entity_id ? <span className="block font-mono">{e.entity_id.slice(0, 8)}</span> : null}
              </td>
              {showSchool ? <td className="px-3 py-2 font-mono text-xs text-muted-foreground">{e.school_id?.slice(0, 8) ?? "—"}</td> : null}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function Pager({ page, pageSize, total, onPage }: { page: number; pageSize: number; total: number; onPage: (p: number) => void }) {
  const pages = Math.max(1, Math.ceil(total / pageSize));
  if (pages <= 1) return null;
  return (
    <nav aria-label="Pagination" className="mt-4 flex items-center justify-between text-sm">
      <span className="text-muted-foreground">
        Page {page} of {pages} · {total} total
      </span>
      <span className="flex gap-2">
        <button
          type="button"
          className="rounded-md border border-border px-3 py-1.5 disabled:opacity-50"
          disabled={page <= 1}
          onClick={() => onPage(page - 1)}
        >
          Previous
        </button>
        <button
          type="button"
          className="rounded-md border border-border px-3 py-1.5 disabled:opacity-50"
          disabled={page >= pages}
          onClick={() => onPage(page + 1)}
        >
          Next
        </button>
      </span>
    </nav>
  );
}
