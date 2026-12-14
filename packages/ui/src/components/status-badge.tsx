import { CalendarOff, Check, Clock3, X } from "lucide-react";
import { Badge } from "./badge";

export type AttendanceStatus = "present" | "absent" | "late" | "leave";

const config = {
  present: { tone: "success", label: "Present", Icon: Check },
  absent: { tone: "danger", label: "Absent", Icon: X },
  late: { tone: "warning", label: "Late", Icon: Clock3 },
  leave: { tone: "info", label: "On leave", Icon: CalendarOff },
} as const;

/** Attendance status: colour + icon + text, never colour alone (WCAG 1.4.1). */
export function StatusBadge({ status }: { status: AttendanceStatus }) {
  const { tone, label, Icon } = config[status];
  return (
    <Badge tone={tone}>
      <Icon aria-hidden strokeWidth={2.5} />
      {label}
    </Badge>
  );
}
