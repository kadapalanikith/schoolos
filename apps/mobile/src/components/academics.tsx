import { ApiError } from "@schoolos/api-client";
import type { FileOut, FileUpload, MarksStatus, UploadLimits, WorkStatus } from "@schoolos/types";
import { type Href, useLocalSearchParams, useRouter } from "expo-router";
import { useState } from "react";
import { Alert, Pressable, StyleSheet, View } from "react-native";
import { AsyncView } from "@/components/async-view";
import { Button } from "@/components/button";
import { Notice } from "@/components/notice";
import { failureText } from "@/components/ops";
import { Text } from "@/components/text";
import { api } from "@/lib/api";
import { limitsText, openDocument, pickFile } from "@/lib/files";
import { useAsync } from "@/lib/use-async";
import { radius, space, touchTarget, useTheme } from "@/theme";

const numberFormat = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 2 });
export const num = (n: number | null | undefined) => (n === null || n === undefined ? "—" : numberFormat.format(n));
export const pct = (n: number | null | undefined) => (n === null || n === undefined ? "—" : `${num(n)}%`);

export function when(iso: string | null | undefined): string {
  if (!iso) return "—";
  return new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
}

// ---- status ----------------------------------------------------------------------------------------

type Tone = "neutral" | "success" | "warning" | "danger" | "info";

/** State as words on a tint; the colour only repeats what the words say. */
export function Pill({ label, tone = "neutral" }: { label: string; tone?: Tone }) {
  const { colors } = useTheme();
  const palette: Record<Tone, readonly [string, string]> = {
    neutral: [colors.muted, colors.mutedForeground],
    success: [colors.successSoft, colors.success],
    warning: [colors.warningSoft, colors.warning],
    danger: [colors.dangerSoft, colors.danger],
    info: [colors.infoSoft, colors.info],
  };
  const [bg, fg] = palette[tone];
  return (
    <View style={[styles.pill, { backgroundColor: bg }]}>
      <Text variant="label" style={{ color: fg, fontSize: 12 }}>
        {label}
      </Text>
    </View>
  );
}

const WORK: Record<WorkStatus, readonly [string, Tone]> = {
  not_started: ["Not started", "neutral"],
  draft: ["Draft, not handed in", "warning"],
  submitted: ["Handed in", "info"],
  returned: ["Changes asked for", "warning"],
  reviewed: ["Reviewed", "success"],
};
export function WorkPill({ status, late, overdue }: { status: WorkStatus; late?: boolean; overdue?: boolean }) {
  const [label, tone] = WORK[status];
  return overdue ? <Pill label={`${label} · overdue`} tone="danger" /> : <Pill label={late ? `${label} late` : label} tone={tone} />;
}

const MARKS: Record<MarksStatus, readonly [string, Tone]> = {
  draft: ["Draft", "neutral"],
  submitted: ["Submitted", "info"],
  under_review: ["Under review", "info"],
  approved: ["Approved", "success"],
  published: ["Published", "success"],
  reopened: ["Reopened", "warning"],
};
export function MarksPill({ status }: { status: MarksStatus }) {
  return <Pill label={MARKS[status][0]} tone={MARKS[status][1]} />;
}

// ---- controls --------------------------------------------------------------------------------------

/** Pick one of a few; wraps on narrow screens. */
export function Choice<T extends string>({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: T;
  options: readonly (readonly [T, string])[];
  onChange: (v: T) => void;
}) {
  const { colors } = useTheme();
  return (
    <View style={styles.wrap} accessibilityRole="radiogroup" accessibilityLabel={label}>
      {options.map(([v, text]) => {
        const on = v === value;
        return (
          <Pressable
            key={v}
            accessibilityRole="radio"
            accessibilityState={{ checked: on }}
            accessibilityLabel={text}
            onPress={() => onChange(v)}
            style={[
              styles.choice,
              { backgroundColor: on ? colors.primarySoft : colors.surface, borderColor: on ? colors.primary : colors.borderStrong },
            ]}
          >
            <Text variant="label" style={{ color: on ? colors.primarySoftForeground : colors.foreground }}>
              {text}
            </Text>
          </Pressable>
        );
      })}
    </View>
  );
}

export function Back({ label, to }: { label: string; to: string }) {
  const router = useRouter();
  return (
    <View style={styles.start}>
      <Button label={`‹ ${label}`} accessibilityLabel={`Back to ${label}`} variant="ghost" onPress={() => router.replace(to as Href)} />
    </View>
  );
}

/** One request at a time, with its failure in words. Resolves to whether it worked. */
export function useAction() {
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const run = async (name: string, work: () => Promise<unknown>): Promise<boolean> => {
    if (busy) return false;
    setBusy(name);
    setError(null);
    try {
      await work();
      return true;
    } catch (e) {
      // Our own checks (file too large, no connection for a document) already say what to do.
      setError(e instanceof Error && !(e instanceof ApiError) ? e.message : failureText(e));
      return false;
    } finally {
      setBusy(null);
    }
  };
  return { busy, error, run };
}

/** Guardians choose which verified child the screen is about. The choice lives in the address. */
export function ForChild({ children }: { children: (c: { student_id: string; full_name: string }) => React.ReactNode }) {
  const { student } = useLocalSearchParams<{ student?: string }>();
  const router = useRouter();
  const state = useAsync(() => api.me.children(), []);
  return (
    <AsyncView state={state}>
      {(list) => {
        const chosen = list.find((c) => c.student_id === student) ?? list[0];
        if (!chosen) {
          return <Notice title="No verified children yet">Once the school verifies you as a guardian, your child appears here.</Notice>;
        }
        return (
          <>
            {list.length > 1 ? (
              <Choice
                label="Child"
                value={chosen.student_id}
                options={list.map((c) => [c.student_id, c.full_name] as const)}
                onChange={(id) => router.setParams({ student: id })}
              />
            ) : (
              <Text variant="label">{chosen.full_name}</Text>
            )}
            <View key={chosen.student_id} style={styles.stack}>
              {children(chosen)}
            </View>
          </>
        );
      }}
    </AsyncView>
  );
}

// ---- documents -------------------------------------------------------------------------------------

/** A protected document, opened through the phone's own share sheet. */
export function DocumentButton({ label, url, fileName, mime }: { label: string; url: string; fileName: string; mime: string }) {
  const { busy, error, run } = useAction();
  return (
    <View style={styles.gap}>
      <Button
        label={label}
        variant="secondary"
        loading={!!busy}
        onPress={() => void run("open", () => openDocument(url, fileName, mime))}
      />
      {error ? <Notice tone="danger">{error}</Notice> : null}
    </View>
  );
}

const size = (bytes: number) => (bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${num(bytes / 1024 / 1024)} MB`);

export function FileList({ files, onRemove }: { files: FileOut[]; onRemove?: (f: FileOut) => void }) {
  return files.map((f) => (
    <View key={f.id} style={styles.gap}>
      <DocumentButton
        label={`${f.file_name} · ${size(f.byte_size)}`}
        url={api.homework.fileUrl(f.id)}
        fileName={f.file_name}
        mime={f.content_type}
      />
      {onRemove ? (
        <Button
          label={`Remove ${f.file_name}`}
          variant="ghost"
          onPress={() =>
            Alert.alert("Remove this file?", f.file_name, [
              { text: "Keep", style: "cancel" },
              { text: "Remove", style: "destructive", onPress: () => onRemove(f) },
            ])
          }
        />
      ) : null}
    </View>
  ));
}

export function AttachButton({ onUpload }: { onUpload: (f: FileUpload) => Promise<unknown> }) {
  const limits = useAsync<UploadLimits>(() => api.homework.limits(), []);
  const { busy, error, run } = useAction();
  const l = limits.data;
  if (!l) return <AsyncView state={limits}>{() => null}</AsyncView>;
  return (
    <View style={styles.gap}>
      <Button
        label="Attach a file"
        variant="secondary"
        loading={!!busy}
        onPress={() =>
          void run("attach", async () => {
            const file = await pickFile(l);
            if (file) await onUpload(file);
          })
        }
      />
      <Text variant="caption" muted>
        {limitsText(l)}
      </Text>
      {error ? <Notice tone="danger">{error}</Notice> : null}
    </View>
  );
}

// ---- figures ---------------------------------------------------------------------------------------

/** A labelled percentage with a bar from zero to 100. Says so when there is no figure. */
export function Meter({ label, detail, value }: { label: string; detail?: string; value: number | null }) {
  const { colors } = useTheme();
  const share = value === null ? 0 : Math.min(100, Math.max(0, value));
  const text = pct(value);
  return (
    <View style={styles.gap} accessible accessibilityLabel={`${label}: ${text}${detail ? `, ${detail}` : ""}`}>
      <View style={styles.between}>
        <Text style={styles.flex}>{label}</Text>
        <Text variant="label">{text}</Text>
      </View>
      <View style={[styles.track, { backgroundColor: colors.muted }]}>
        <View style={[styles.fill, { width: `${share}%`, backgroundColor: colors.primary }]} />
      </View>
      {detail ? (
        <Text variant="caption" muted>
          {detail}
        </Text>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  pill: { alignSelf: "flex-start", borderRadius: radius.full, paddingHorizontal: space[3], paddingVertical: 2 },
  wrap: { flexDirection: "row", flexWrap: "wrap", gap: space[2] },
  choice: {
    minHeight: touchTarget.mobile,
    justifyContent: "center",
    borderWidth: 1,
    borderRadius: radius.md,
    paddingHorizontal: space[4],
  },
  start: { alignItems: "flex-start" },
  stack: { gap: space[5] },
  gap: { gap: space[2] },
  between: { flexDirection: "row", justifyContent: "space-between", gap: space[3] },
  flex: { flex: 1 },
  track: { height: 8, borderRadius: radius.full, overflow: "hidden" },
  fill: { height: 8, borderRadius: radius.full },
});
