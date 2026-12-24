"use client";

import {
  CHANNEL_LABEL,
  type Channel,
  type CommunicationSettingsOut,
  DELIVERY_STATUS,
  type DeliveryStatus,
  type ReminderKind,
  type ReminderRuleOut,
} from "@schoolos/types";
import { Badge, Button, Callout, Card, CardContent, CardHeader, CardTitle, EmptyState, Field, Input, Segmented } from "@schoolos/ui";
import { Send } from "lucide-react";
import { useState } from "react";
import { ActionError, Cell, Row, Table, useAction } from "@/components/academics/common";
import { StateBadge } from "@/components/fees/common";
import { Select, hhmm } from "@/components/ops/common";
import { Pager } from "@/components/workspace/audit-table";
import { PageHeader } from "@/components/workspace/page-header";
import { LoadError, LoadingRows, RequirePermission } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { useAsync } from "@/lib/use-async";

const RULE: Record<ReminderKind, [string, string]> = {
  fee_upcoming: ["An invoice is due soon", "days before the due date"],
  fee_overdue: ["An invoice is overdue", "days after the due date"],
  installment_upcoming: ["An installment will be billed soon", "days before its invoice date"],
  exam_upcoming: ["An exam is coming up", "days before the exam"],
  assignment_due: ["An assignment is due soon", "days before the deadline"],
  announcement_expiring: ["An announcement still needs confirming", "days before it ends"],
};
const CHANNELS = Object.keys(CHANNEL_LABEL) as Channel[];

export default function CommunicationPage() {
  const [tab, setTab] = useState<"setup" | "history" | "templates">("setup");
  return (
    <RequirePermission permission="communication.manage">
      <PageHeader
        title="Channels & reminders"
        description="Everything is always shown in the app. Email, SMS and WhatsApp are extra, and only say that something is waiting."
      />
      <Segmented
        aria-label="Section"
        className="mb-6"
        value={tab}
        onValueChange={setTab}
        options={[
          { value: "setup", label: "Setup" },
          { value: "history", label: "Delivery history" },
          { value: "templates", label: "Message texts" },
        ]}
      />
      {tab === "setup" ? <Setup /> : tab === "history" ? <History /> : <Templates />}
    </RequirePermission>
  );
}

function Setup() {
  const loaded = useAsync(() => api.communication.settings(), []);
  const [changed, setChanged] = useState<CommunicationSettingsOut | null>(null);
  const s = changed ?? loaded.data;
  if (loaded.error) return <LoadError error={loaded.error} onRetry={loaded.reload} />;
  if (!s) return <LoadingRows />;
  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <Channels key={JSON.stringify(s.channels)} s={s} onSaved={setChanged} />
      <Card>
        <CardHeader>
          <CardTitle>Automatic reminders</CardTitle>
        </CardHeader>
        <CardContent className="grid gap-5">
          <p className="text-sm text-muted-foreground">
            Sent on the exact day, once each, after 8 in the morning. A day on which the server was off is not caught up.
          </p>
          {s.rules.map((r) => (
            <Rule key={r.kind} r={r} onSaved={setChanged} />
          ))}
        </CardContent>
      </Card>
    </div>
  );
}

function Channels({ s, onSaved }: { s: CommunicationSettingsOut; onSaved: (s: CommunicationSettingsOut) => void }) {
  const [f, setF] = useState({
    parent_messages: s.parent_messages,
    teacher_messages: s.teacher_messages,
    email_enabled: s.email_enabled,
    sms_enabled: s.sms_enabled,
    whatsapp_enabled: s.whatsapp_enabled,
    quiet_from: hhmm(s.quiet_from),
    quiet_until: hhmm(s.quiet_until),
  });
  const [saved, setSaved] = useState(false);
  const { busy, error, run } = useAction();
  const set = (next: Partial<typeof f>) => {
    setSaved(false);
    setF({ ...f, ...next });
  };
  return (
    <Card className="self-start">
      <CardHeader>
        <CardTitle>Channels and conversations</CardTitle>
      </CardHeader>
      <CardContent>
        <form
          className="grid gap-4"
          onSubmit={(e) => {
            e.preventDefault();
            void run("save", () =>
              api.communication.saveSettings(f).then((next) => {
                onSaved(next);
                setSaved(true);
              }),
            );
          }}
        >
          {s.channels.map((c) => (
            <label key={c.channel} className="flex items-start gap-2 text-sm">
              <input
                type="checkbox"
                className="mt-0.5 size-4"
                checked={f[`${c.channel}_enabled`]}
                onChange={(e) => set({ [`${c.channel}_enabled`]: e.target.checked })}
              />
              <span>
                <span className="flex flex-wrap items-center gap-2 font-medium">
                  {CHANNEL_LABEL[c.channel]}
                  {c.configured ? (
                    c.sends_for_real ? (
                      <Badge tone="success">Connected</Badge>
                    ) : (
                      <Badge tone="warning">Test: nothing is sent</Badge>
                    )
                  ) : (
                    <Badge tone="neutral">Not connected on this server</Badge>
                  )}
                </span>
                <span className="text-muted-foreground">{c.note}</span>
              </span>
            </label>
          ))}
          <div className="grid grid-cols-2 gap-4">
            <Field label="Quiet from" hint="Messages wait until the morning.">
              <Input type="time" value={f.quiet_from} onChange={(e) => set({ quiet_from: e.target.value })} />
            </Field>
            <Field label="Until">
              <Input type="time" value={f.quiet_until} onChange={(e) => set({ quiet_until: e.target.value })} />
            </Field>
          </div>
          <label className="flex items-start gap-2 text-sm">
            <input
              type="checkbox"
              className="mt-0.5 size-4"
              checked={f.parent_messages}
              onChange={(e) => set({ parent_messages: e.target.checked })}
            />
            <span>
              <span className="font-medium">Parents may write to the school</span>
              <span className="block text-muted-foreground">
                Only verified parents, about their own child. Students can never take part.
              </span>
            </span>
          </label>
          <label className="flex items-start gap-2 text-sm">
            <input
              type="checkbox"
              className="mt-0.5 size-4"
              checked={f.teacher_messages}
              onChange={(e) => set({ teacher_messages: e.target.checked })}
            />
            <span>
              <span className="font-medium">Parents and teachers may write to each other</span>
              <span className="block text-muted-foreground">
                Only teachers who teach the child now. Otherwise parents write to the office.
              </span>
            </span>
          </label>
          <ActionError error={error} />
          {saved ? <Callout tone="success">Saved.</Callout> : null}
          <Button type="submit" className="justify-self-end" loading={!!busy}>
            Save
          </Button>
        </form>
      </CardContent>
    </Card>
  );
}

function Rule({ r, onSaved }: { r: ReminderRuleOut; onSaved: (s: CommunicationSettingsOut) => void }) {
  const [label, unit] = RULE[r.kind];
  const [days, setDays] = useState(r.offsets.join(", "));
  const [channels, setChannels] = useState<Channel[]>(r.channels);
  const { busy, error, run } = useAction();
  const offsets = days
    .split(",")
    .map((d) => d.trim())
    .filter(Boolean)
    .map(Number);
  const bad = offsets.some((n) => !Number.isInteger(n) || n < 0 || n > 90);
  const same = days === r.offsets.join(", ") && channels.join() === r.channels.join();
  const save = (enabled: boolean) =>
    void run("save", () => api.communication.saveRule({ kind: r.kind, enabled, offsets, channels }).then(onSaved));
  return (
    <fieldset className="grid gap-2 border-t border-border pt-4">
      <legend className="sr-only">{label}</legend>
      <label className="flex items-center gap-2 text-sm font-medium">
        <input
          type="checkbox"
          className="size-4"
          checked={r.enabled}
          disabled={!!busy || bad || (!r.enabled && !offsets.length)}
          onChange={(e) => save(e.target.checked)}
        />
        {label}
      </label>
      <div className="flex flex-wrap items-end gap-3 pl-6 text-sm">
        <Field label={unit.charAt(0).toUpperCase() + unit.slice(1)} error={bad ? "Whole days, separated by commas." : undefined}>
          <Input className="w-28" placeholder="3, 1" value={days} onChange={(e) => setDays(e.target.value)} />
        </Field>
        {CHANNELS.map((c) => (
          <label key={c} className="flex items-center gap-2 pb-2.5">
            <input
              type="checkbox"
              className="size-4"
              aria-label={`${label}: ${CHANNEL_LABEL[c]}`}
              checked={channels.includes(c)}
              onChange={(e) => setChannels(e.target.checked ? [...channels, c] : channels.filter((x) => x !== c))}
            />
            {CHANNEL_LABEL[c]}
          </label>
        ))}
        {same ? null : (
          <Button
            size="sm"
            variant="secondary"
            className="mb-0.5"
            loading={!!busy}
            disabled={bad || !offsets.length}
            onClick={() => save(r.enabled)}
          >
            Save
          </Button>
        )}
      </div>
      <ActionError error={error} />
    </fieldset>
  );
}

function History() {
  const [f, setF] = useState({ channel: "" as Channel | "", status: "" as DeliveryStatus | "", page: 1 });
  const { data, error, reload } = useAsync(
    () => api.communication.deliveries({ page: f.page, channel: f.channel || undefined, status: f.status || undefined }),
    [f],
  );
  const { busy, error: failed, run } = useAction();
  return (
    <div className="grid gap-4">
      <div className="flex flex-wrap items-end gap-3">
        <Field label="Channel" className="min-w-36">
          <Select value={f.channel} onChange={(v) => setF({ ...f, channel: v as Channel | "", page: 1 })}>
            <option value="">All</option>
            {CHANNELS.map((c) => (
              <option key={c} value={c}>
                {CHANNEL_LABEL[c]}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Result" className="min-w-44">
          <Select value={f.status} onChange={(v) => setF({ ...f, status: v as DeliveryStatus | "", page: 1 })}>
            <option value="">All</option>
            {Object.entries(DELIVERY_STATUS).map(([k, [label]]) => (
              <option key={k} value={k}>
                {label}
              </option>
            ))}
          </Select>
        </Field>
        <p className="pb-2 text-sm text-muted-foreground">
          What happened to messages outside the app. They never change the record they are about: a payment stays paid if its message fails.
        </p>
      </div>
      <ActionError error={failed} />
      {error ? <LoadError error={error} onRetry={reload} /> : null}
      {!data && !error ? <LoadingRows /> : null}
      {data?.counts.length ? (
        <p className="flex flex-wrap gap-2">
          {data.counts.map((c) => (
            <Badge key={`${c.channel}${c.status}`} tone={DELIVERY_STATUS[c.status][1]}>
              {CHANNEL_LABEL[c.channel]}: {c.count} {DELIVERY_STATUS[c.status][0].toLowerCase()}
            </Badge>
          ))}
        </p>
      ) : null}
      {data?.items.length === 0 ? (
        <EmptyState icon={<Send />} title="Nothing sent yet" description="Messages outside the app are listed here." />
      ) : null}
      {data?.items.length ? (
        <Table caption="Delivery history" head={["When", "To", "About", "Channel", "Result", "Tries", ""]}>
          {data.items.map((d) => (
            <Row key={d.id}>
              <Cell className="whitespace-nowrap">{formatDateTime(d.created_at)}</Cell>
              <Cell>{d.recipient_name}</Cell>
              <Cell>{d.kind.replace(/[._]/g, " ")}</Cell>
              <Cell>
                {CHANNEL_LABEL[d.channel]}
                {d.provider === "development" ? <span className="block text-xs text-muted-foreground">test, not sent</span> : null}
              </Cell>
              <Cell>
                <StateBadge state={DELIVERY_STATUS[d.status]} />
                {d.reason ? <span className="block text-xs text-muted-foreground">{d.reason.replace(/_/g, " ")}</span> : null}
              </Cell>
              <Cell>{d.attempts}</Cell>
              <Cell>
                {d.status === "failed" || d.status === "skipped" ? (
                  <Button
                    size="sm"
                    variant="secondary"
                    aria-label={`Try again: ${d.recipient_name}`}
                    loading={busy === d.id}
                    onClick={() => void run(d.id, () => api.communication.retry(d.id).then(reload))}
                  >
                    Try again
                  </Button>
                ) : null}
              </Cell>
            </Row>
          ))}
        </Table>
      ) : null}
      {data ? <Pager page={data.page} pageSize={data.page_size} total={data.total} onPage={(page) => setF({ ...f, page })} /> : null}
    </div>
  );
}

function Templates() {
  const { data, error, reload } = useAsync(() => api.communication.templates(), []);
  if (error) return <LoadError error={error} onRetry={reload} />;
  if (!data) return <LoadingRows />;
  return (
    <div className="grid gap-4">
      <p className="max-w-prose text-sm text-muted-foreground">
        These texts are fixed. They hold no names of students, marks or amounts, because messages outside the app can be read by others. In
        India, SMS texts must be approved under DLT rules and WhatsApp texts by Meta before they can be sent; whoever runs your server maps
        the approved ones.
      </p>
      {data.map((t) => (
        <Card key={t.key}>
          <CardHeader>
            <CardTitle className="flex flex-wrap items-center gap-2">
              {t.purpose} <Badge tone="outline">Version {t.version}</Badge>
            </CardTitle>
          </CardHeader>
          <CardContent className="grid gap-2 text-sm">
            <p className="rounded-lg bg-surface-sunken p-3">{t.text}</p>
            <p className="flex flex-wrap gap-2">
              <Badge tone={t.sms_mapped ? "success" : "neutral"}>{t.sms_mapped ? "SMS text mapped" : "No approved SMS text"}</Badge>
              <Badge tone={t.whatsapp_mapped ? "success" : "neutral"}>
                {t.whatsapp_mapped ? "WhatsApp text mapped" : "No approved WhatsApp text"}
              </Badge>
            </p>
          </CardContent>
        </Card>
      ))}
    </div>
  );
}
