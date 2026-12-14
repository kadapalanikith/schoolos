import { ApiError, errorMessage } from "@schoolos/api-client";
import type { AttendanceStatus, AttendanceSummary } from "@schoolos/types";
import { Pressable, StyleSheet, View } from "react-native";
import { Text } from "@/components/text";
import { radius, space, touchTarget, useTheme } from "@/theme";

const dayFormat = new Intl.DateTimeFormat("en-IN", { weekday: "short", day: "numeric", month: "short" });

/** School-local calendar dates (YYYY-MM-DD) are never shifted through UTC. */
export function formatDay(ymd: string | null | undefined): string {
  if (!ymd) return "—";
  const [y, m, d] = ymd.split("-").map(Number);
  return dayFormat.format(new Date(y ?? 1970, (m ?? 1) - 1, d ?? 1));
}

export const hhmm = (t: string) => t.slice(0, 5);

export const STATUS_LABEL: Record<AttendanceStatus, string> = { present: "Present", late: "Late", absent: "Absent", excused: "On leave" };

function useStatusColors() {
  const { colors } = useTheme();
  return {
    present: { bg: colors.successSoft, fg: colors.success },
    late: { bg: colors.warningSoft, fg: colors.warning },
    absent: { bg: colors.dangerSoft, fg: colors.danger },
    excused: { bg: colors.infoSoft, fg: colors.info },
  } as const;
}

/** Status as colour + text (never colour alone). */
export function StatusPill({ status }: { status: AttendanceStatus | null | undefined }) {
  const palette = useStatusColors();
  const { colors } = useTheme();
  const c = status ? palette[status] : { bg: colors.muted, fg: colors.mutedForeground };
  return (
    <View style={[styles.pill, { backgroundColor: c.bg }]}>
      <Text variant="label" style={{ color: c.fg, fontSize: 12 }}>
        {status ? STATUS_LABEL[status] : "Not marked"}
      </Text>
    </View>
  );
}

const PICK: { value: AttendanceStatus; short: string }[] = [
  { value: "present", short: "P" },
  { value: "late", short: "L" },
  { value: "absent", short: "A" },
  { value: "excused", short: "E" },
];

/** Four large tap targets (48dp) for marking one student. */
export function StatusPicker({
  value,
  onChange,
  name,
}: {
  value: AttendanceStatus | undefined;
  onChange: (s: AttendanceStatus) => void;
  name: string;
}) {
  const palette = useStatusColors();
  const { colors } = useTheme();
  return (
    <View style={styles.picker} accessibilityRole="radiogroup" accessibilityLabel={`Attendance for ${name}`}>
      {PICK.map((p) => {
        const on = value === p.value;
        return (
          <Pressable
            key={p.value}
            accessibilityRole="radio"
            accessibilityState={{ checked: on }}
            accessibilityLabel={STATUS_LABEL[p.value]}
            onPress={() => onChange(p.value)}
            style={[
              styles.pick,
              { backgroundColor: on ? palette[p.value].bg : colors.surface, borderColor: on ? palette[p.value].fg : colors.border },
            ]}
          >
            <Text variant="label" style={{ color: on ? palette[p.value].fg : colors.mutedForeground }}>
              {p.short}
            </Text>
          </Pressable>
        );
      })}
    </View>
  );
}

export function percentText(s: AttendanceSummary | null | undefined): string {
  return s?.percent === null || s?.percent === undefined ? "No classes yet" : `${s.percent.toFixed(1)}%`;
}

export function Stat({ label, value }: { label: string; value: string | number }) {
  const { colors } = useTheme();
  return (
    <View style={[styles.stat, { borderColor: colors.border, backgroundColor: colors.surface }]}>
      <Text variant="caption" muted>
        {label}
      </Text>
      <Text variant="heading">{String(value)}</Text>
    </View>
  );
}

export function Card({ children }: { children: React.ReactNode }) {
  const { colors } = useTheme();
  return <View style={[styles.card, { borderColor: colors.border, backgroundColor: colors.surface }]}>{children}</View>;
}

/** Wording for failures: a network failure must never read as "done". */
export function failureText(error: unknown): string {
  if (error instanceof ApiError && error.retryable)
    return `Not saved. ${errorMessage(error)} Nothing was recorded; try again when you're connected.`;
  return errorMessage(error);
}

const styles = StyleSheet.create({
  pill: { alignSelf: "flex-start", borderRadius: radius.full, paddingHorizontal: space[3], paddingVertical: 2 },
  picker: { flexDirection: "row", gap: space[2] },
  pick: {
    minWidth: touchTarget.mobile,
    minHeight: touchTarget.mobile,
    borderWidth: 1,
    borderRadius: radius.md,
    alignItems: "center",
    justifyContent: "center",
  },
  stat: { flex: 1, minWidth: 140, borderWidth: 1, borderRadius: radius.lg, padding: space[3], gap: 2 },
  card: { borderWidth: 1, borderRadius: radius.lg, padding: space[4], gap: space[3] },
});
