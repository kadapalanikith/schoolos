import { Badge } from "@schoolos/ui";
import { Award, CalendarCheck, Check, House, Megaphone, Wallet } from "lucide-react";

/** Static interface preview of the parent home screen (design, not live data). */
export function PhonePreview() {
  return (
    <figure className="relative mx-auto w-[280px]" aria-label="Interface preview of the SchoolOS parent app">
      <div className="rounded-[2.4rem] border-[10px] border-[#1d1c1a] bg-background shadow-lg">
        <div className="mx-auto mt-2 h-5 w-24 rounded-full bg-[#1d1c1a]" />
        <div className="grid gap-3 p-4">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-xs text-muted-foreground">Good morning</p>
              <p className="font-display text-lg font-semibold">Divya · Class 7B</p>
            </div>
            <span className="size-9 rounded-full bg-accent-soft" aria-hidden />
          </div>
          <div className="rounded-xl bg-success-soft p-3">
            <div className="flex items-center gap-2 text-success">
              <Check className="size-4" aria-hidden strokeWidth={3} />
              <span className="text-sm font-semibold">Present today</span>
            </div>
            <p className="mt-1 text-xs text-muted-foreground">Marked at 9:04 by the class teacher</p>
          </div>
          <div className="grid grid-cols-2 gap-2">
            <div className="rounded-xl border border-border bg-surface p-3">
              <p className="text-xs text-muted-foreground">This month</p>
              <p className="font-display text-xl font-semibold tabular">19/20</p>
              <p className="text-xs text-muted-foreground">days present</p>
            </div>
            <div className="rounded-xl border border-border bg-surface p-3">
              <p className="text-xs text-muted-foreground">Unit test 2</p>
              <p className="font-display text-xl font-semibold tabular">A</p>
              <p className="text-xs text-muted-foreground">Mathematics</p>
            </div>
          </div>
          <div className="rounded-xl border border-border bg-surface p-3">
            <div className="flex items-center justify-between">
              <p className="text-sm font-semibold">Sports day on Friday</p>
              <Badge tone="accent">New</Badge>
            </div>
            <p className="mt-1 text-xs text-muted-foreground">Students should wear house colours.</p>
          </div>
          <nav aria-hidden className="mt-1 grid grid-cols-4 border-t border-border pt-2 text-[10px] text-muted-foreground">
            {[
              [House, "Home"],
              [CalendarCheck, "Attendance"],
              [Award, "Results"],
              [Wallet, "Fees"],
            ].map(([Icon, l], i) => {
              const I = Icon as typeof House;
              return (
                <span key={l as string} className={`flex flex-col items-center gap-0.5 ${i === 0 ? "text-primary" : ""}`}>
                  <I className="size-4" />
                  {l as string}
                </span>
              );
            })}
          </nav>
        </div>
      </div>
      <figcaption className="mt-3 text-center text-xs text-muted-foreground">
        Interface preview — <Megaphone className="inline size-3" aria-hidden /> design in progress, sample data
      </figcaption>
    </figure>
  );
}
