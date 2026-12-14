"use client";

import type { PeriodOut, SlotOut, TimetableView } from "@schoolos/types";
import { cn } from "@schoolos/ui";
import { WEEKDAYS_SHORT, hhmm } from "./common";

/**
 * Weekly grid: periods down, working days across. Cells show subject / section / teacher
 * depending on whose timetable it is. On small screens it scrolls horizontally.
 */
export function TimetableGrid({
  view,
  show,
  today,
  onEmpty,
  onSlot,
}: {
  view: Pick<TimetableView, "periods" | "working_days" | "slots">;
  /** Which secondary line to show in each cell. */
  show: "section" | "teacher" | "both";
  today?: number;
  onEmpty?: (weekday: number, period: PeriodOut) => void;
  onSlot?: (slot: SlotOut) => void;
}) {
  const days = [...view.working_days].sort();
  const at = new Map<string, SlotOut[]>();
  for (const s of view.slots) at.set(`${s.weekday}:${s.period_id}`, [...(at.get(`${s.weekday}:${s.period_id}`) ?? []), s]);
  if (view.periods.length === 0) {
    return (
      <p className="rounded-lg border border-dashed border-border p-6 text-center text-sm text-muted-foreground">
        No bell schedule (periods) set for this year yet.
      </p>
    );
  }
  return (
    <div className="overflow-x-auto rounded-lg border border-border">
      <table className="w-full min-w-[720px] table-fixed border-collapse text-sm">
        <thead>
          <tr className="bg-surface-sunken">
            <th className="w-28 px-2 py-2 text-left font-medium text-muted-foreground">Period</th>
            {days.map((d) => (
              <th key={d} className={cn("px-2 py-2 text-left font-medium", d === today ? "text-primary" : "text-muted-foreground")}>
                {WEEKDAYS_SHORT[d]}
                {d === today ? " · today" : ""}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {view.periods.map((p) => (
            <tr key={p.id} className="border-t border-border">
              <th scope="row" className="px-2 py-2 text-left align-top font-normal">
                <span className="block font-medium">{p.name}</span>
                <span className="text-xs tabular-nums text-muted-foreground">
                  {hhmm(p.starts_at)}–{hhmm(p.ends_at)}
                </span>
              </th>
              {days.map((d) =>
                p.kind !== "lesson" ? (
                  <td key={d} className="bg-surface-sunken px-2 py-2 align-top text-xs capitalize text-muted-foreground">
                    {p.kind}
                  </td>
                ) : (
                  <td key={d} className={cn("px-1 py-1 align-top", d === today && "bg-primary-soft/40")}>
                    {(at.get(`${d}:${p.id}`) ?? []).map((s) => (
                      <button
                        key={s.id}
                        type="button"
                        disabled={!onSlot}
                        onClick={() => onSlot?.(s)}
                        className="mb-1 grid w-full rounded-md border border-border bg-surface px-2 py-1.5 text-left enabled:hover:border-primary disabled:cursor-default"
                      >
                        <span className="truncate font-medium">{s.subject_name}</span>
                        <span className="truncate text-xs text-muted-foreground">
                          {show !== "teacher" ? s.section_label : null}
                          {show === "both" ? " · " : null}
                          {show !== "section" ? s.teacher_name : null}
                          {s.room_name ? ` · ${s.room_name}` : ""}
                        </span>
                      </button>
                    ))}
                    {onEmpty && !(at.get(`${d}:${p.id}`) ?? []).length ? (
                      <button
                        type="button"
                        onClick={() => onEmpty(d, p)}
                        aria-label={`Add a lesson on ${WEEKDAYS_SHORT[d]}, ${p.name}`}
                        className="h-10 w-full rounded-md border border-dashed border-transparent text-xs text-muted-foreground hover:border-border-strong hover:text-foreground"
                      >
                        +
                      </button>
                    ) : null}
                  </td>
                ),
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
