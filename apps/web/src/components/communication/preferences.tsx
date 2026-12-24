"use client";

import { CHANNEL_LABEL, type ChannelPreference } from "@schoolos/types";
import { Badge, Button, Callout, Card, CardContent, CardHeader, CardTitle, Field, Input } from "@schoolos/ui";
import { useState } from "react";
import { ActionError, useAction } from "@/components/academics/common";
import { LoadError, LoadingRows } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { useAsync } from "@/lib/use-async";

/** Where the school may write to this person, besides the app. Each choice is recorded with its date and wording. */
export function ContactPreferences() {
  const loaded = useAsync(() => api.communication.preferences(), []);
  const [changed, setChanged] = useState<ChannelPreference[] | null>(null);
  const list = changed ?? loaded.data;
  const { busy, error, run } = useAction();
  return (
    <Card>
      <CardHeader>
        <CardTitle>Messages from your school</CardTitle>
      </CardHeader>
      <CardContent className="grid gap-4 text-sm">
        <p className="text-muted-foreground">You always see everything in SchoolOS. These only tell you that something is waiting.</p>
        {loaded.error ? <LoadError error={loaded.error} onRetry={loaded.reload} /> : null}
        {!list && !loaded.error ? <LoadingRows rows={2} /> : null}
        <ActionError error={error} />
        {list?.map((c) => (
          <div key={c.channel} className="grid gap-2 border-t border-border pt-3">
            <label className="flex items-start gap-2">
              <input
                type="checkbox"
                className="mt-0.5 size-4"
                checked={c.allowed}
                disabled={!!busy || !c.address_hint || (!c.offered && !c.allowed)}
                onChange={(e) =>
                  void run(c.channel, () =>
                    api.communication.savePreference({ channel: c.channel, allowed: e.target.checked }).then(setChanged),
                  )
                }
              />
              <span>
                <span className="flex flex-wrap items-center gap-2 font-medium">
                  {CHANNEL_LABEL[c.channel]}{" "}
                  {c.address_hint ? <span className="font-normal text-muted-foreground">{c.address_hint}</span> : null}
                  {c.offered ? null : <Badge tone="neutral">Not used by your school</Badge>}
                  {c.blocked ? <Badge tone="danger">Messages bounced</Badge> : null}
                </span>
                <span className="text-muted-foreground">
                  {c.address_hint ? c.consent_text : "No address is recorded. Ask the school office to add it."}
                </span>
              </span>
            </label>
            {c.needs_confirmation && c.channel === "email" && c.address_hint ? <ConfirmEmail onDone={setChanged} /> : null}
          </div>
        ))}
      </CardContent>
    </Card>
  );
}

function ConfirmEmail({ onDone }: { onDone: (p: ChannelPreference[]) => void }) {
  const [sent, setSent] = useState(false);
  const [code, setCode] = useState("");
  const { busy, error, run } = useAction();
  return (
    <div className="grid gap-2 pl-6">
      <Callout tone="info">Confirm that this address is yours before the school writes to it.</Callout>
      {sent ? (
        <form
          className="flex flex-wrap items-end gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            void run("confirm", () => api.communication.confirmEmail(code.trim()).then(onDone));
          }}
        >
          <Field label="Code from the email">
            <Input
              inputMode="numeric"
              autoComplete="one-time-code"
              maxLength={6}
              className="w-32"
              value={code}
              onChange={(e) => setCode(e.target.value)}
            />
          </Field>
          <Button type="submit" loading={busy === "confirm"} disabled={!/^\d{6}$/.test(code.trim())}>
            Confirm
          </Button>
        </form>
      ) : (
        <Button
          size="sm"
          variant="secondary"
          className="justify-self-start"
          loading={busy === "send"}
          onClick={() => void run("send", () => api.communication.sendEmailCode().then(() => setSent(true)))}
        >
          Email me a code
        </Button>
      )}
      <ActionError error={error} />
    </div>
  );
}
