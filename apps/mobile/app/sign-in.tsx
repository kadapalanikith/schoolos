import { errorMessage } from "@schoolos/api-client";
import type { AuthResult, MfaEnrollment } from "@schoolos/types";
import { Redirect, useRouter } from "expo-router";
import { useEffect, useState } from "react";
import { KeyboardAvoidingView, Platform, Pressable, StyleSheet, View } from "react-native";
import { Button } from "@/components/button";
import { LogoSymbol } from "@/components/logo";
import { Notice } from "@/components/notice";
import { Screen } from "@/components/screen";
import { Text } from "@/components/text";
import { TextField } from "@/components/text-field";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth/auth-context";
import { radius, space, touchTarget, useTheme } from "@/theme";

type Mode = "parent" | "password";
type Step =
  | { kind: "start" }
  | { kind: "otp"; phone: string; retryAfter: number }
  | { kind: "mfa"; token: string }
  | { kind: "enroll"; token: string; enrollment: MfaEnrollment | null };

function Tabs({ mode, onChange }: { mode: Mode; onChange: (m: Mode) => void }) {
  const { colors } = useTheme();
  const items: [Mode, string][] = [
    ["parent", "Parent"],
    ["password", "Staff & students"],
  ];
  return (
    <View accessibilityRole="tablist" style={[styles.tabs, { backgroundColor: colors.muted }]}>
      {items.map(([m, label]) => (
        <Pressable
          key={m}
          accessibilityRole="tab"
          accessibilityState={{ selected: mode === m }}
          onPress={() => onChange(m)}
          style={[styles.tab, mode === m && { backgroundColor: colors.surface }]}
        >
          <Text variant="label" style={{ color: mode === m ? colors.foreground : colors.mutedForeground }}>
            {label}
          </Text>
        </Pressable>
      ))}
    </View>
  );
}

export default function SignIn() {
  const { state, completeSignIn } = useAuth();
  const router = useRouter();
  const [mode, setMode] = useState<Mode>("parent");
  const [step, setStep] = useState<Step>({ kind: "start" });
  const [phone, setPhone] = useState("");
  const [identifier, setIdentifier] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [cooldown, setCooldown] = useState(0);

  useEffect(() => {
    if (cooldown <= 0) return;
    const t = setTimeout(() => setCooldown((c) => c - 1), 1000);
    return () => clearTimeout(t);
  }, [cooldown]);

  if (state.status === "signed_in") return <Redirect href="/" />;

  async function run(fn: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await fn();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  async function handle(result: AuthResult) {
    setCode("");
    if (result.status === "authenticated") {
      await completeSignIn(result);
      router.replace("/");
    } else if (result.status === "mfa_required" && result.mfa_token) {
      setStep({ kind: "mfa", token: result.mfa_token });
    } else if (result.status === "mfa_enrollment_required" && result.mfa_token) {
      setStep({ kind: "enroll", token: result.mfa_token, enrollment: null });
    }
  }

  const requestOtp = () =>
    run(async () => {
      const r = await api.auth.otpRequest(phone);
      setStep({ kind: "otp", phone, retryAfter: r.retry_after });
      setCooldown(r.retry_after);
    });

  let body: React.ReactNode;
  if (step.kind === "otp") {
    body = (
      <>
        <Text muted>If {step.phone} is registered with a school, we've sent a 6-digit code. It expires in 5 minutes.</Text>
        <TextField
          label="One-time code"
          value={code}
          onChangeText={(v) => setCode(v.replace(/\D/g, "").slice(0, 6))}
          keyboardType="number-pad"
          textContentType="oneTimeCode"
          autoComplete="sms-otp"
          maxLength={6}
        />
        <Button
          label="Verify and sign in"
          loading={busy}
          disabled={code.length !== 6}
          onPress={() => void run(async () => handle(await api.auth.otpVerify(step.phone, code, "mobile")))}
        />
        <Button
          label={cooldown > 0 ? `Resend code in ${cooldown}s` : "Resend code"}
          variant="ghost"
          disabled={cooldown > 0 || busy}
          onPress={() => void requestOtp()}
        />
        <Button label="Use a different number" variant="ghost" onPress={() => setStep({ kind: "start" })} />
      </>
    );
  } else if (step.kind === "mfa") {
    body = (
      <>
        <Text muted>Enter the 6-digit code from your authenticator app.</Text>
        <TextField
          label="Authenticator code"
          value={code}
          onChangeText={(v) => setCode(v.replace(/\D/g, "").slice(0, 6))}
          keyboardType="number-pad"
          textContentType="oneTimeCode"
          maxLength={6}
        />
        <Button
          label="Verify"
          loading={busy}
          disabled={code.length !== 6}
          onPress={() => void run(async () => handle(await api.auth.mfaVerify(step.token, code)))}
        />
      </>
    );
  } else if (step.kind === "enroll") {
    body = step.enrollment ? (
      <>
        <Text muted>
          Add this key to an authenticator app (Google Authenticator, Microsoft Authenticator, 2FAS…) as a time-based key, then enter the
          code it shows.
        </Text>
        <Text selectable style={styles.secret} accessibilityLabel={`Setup key ${step.enrollment.secret.split("").join(" ")}`}>
          {step.enrollment.secret.replace(/(.{4})/g, "$1 ").trim()}
        </Text>
        <TextField
          label="Code from the app"
          value={code}
          onChangeText={(v) => setCode(v.replace(/\D/g, "").slice(0, 6))}
          keyboardType="number-pad"
          maxLength={6}
        />
        <Button
          label="Turn on two-step verification"
          loading={busy}
          disabled={code.length !== 6}
          onPress={() => void run(async () => handle(await api.auth.mfaEnrollConfirm(step.token, code)))}
        />
      </>
    ) : (
      <>
        <Notice title="Set up two-step verification">
          Administrator accounts must use an authenticator app in addition to a password.
        </Notice>
        <Button
          label="Start setup"
          loading={busy}
          onPress={() => void run(async () => setStep({ ...step, enrollment: await api.auth.mfaEnrollStart(step.token) }))}
        />
      </>
    );
  } else if (mode === "parent") {
    body = (
      <>
        <Text muted>Parents sign in with a one-time code sent to the mobile number your school has on record.</Text>
        <TextField
          label="Mobile number"
          value={phone}
          onChangeText={setPhone}
          keyboardType="phone-pad"
          textContentType="telephoneNumber"
          autoComplete="tel"
          maxLength={16}
          hint="10-digit Indian mobile number"
        />
        <Button label="Send code" loading={busy} disabled={phone.replace(/\D/g, "").length < 10} onPress={() => void requestOtp()} />
      </>
    );
  } else {
    body = (
      <>
        <TextField
          label="Email or student login ID"
          value={identifier}
          onChangeText={setIdentifier}
          autoCapitalize="none"
          autoCorrect={false}
          keyboardType="email-address"
          textContentType="username"
          autoComplete="username"
        />
        <TextField
          label="Password"
          value={password}
          onChangeText={setPassword}
          secureTextEntry
          textContentType="password"
          autoComplete="password"
        />
        <Button
          label="Sign in"
          loading={busy}
          disabled={!identifier || !password}
          onPress={() =>
            void run(async () => {
              const r = await api.auth.login(identifier.trim(), password, "mobile");
              setPassword("");
              await handle(r);
            })
          }
        />
        <Text variant="caption" muted>
          Forgot your password? Reset it from the SchoolOS website, or ask your school administrator.
        </Text>
      </>
    );
  }

  return (
    <KeyboardAvoidingView style={styles.flex} behavior={Platform.OS === "ios" ? "padding" : undefined}>
      <Screen>
        <View style={styles.header}>
          <LogoSymbol size={40} />
          <Text variant="title" accessibilityRole="header">
            Sign in
          </Text>
        </View>
        {step.kind === "start" ? (
          <Tabs
            mode={mode}
            onChange={(m) => {
              setMode(m);
              setError(null);
            }}
          />
        ) : null}
        {body}
        {error ? <Notice tone="danger">{error}</Notice> : null}
      </Screen>
    </KeyboardAvoidingView>
  );
}

const styles = StyleSheet.create({
  flex: { flex: 1 },
  header: { flexDirection: "row", alignItems: "center", gap: space[3], marginTop: space[4] },
  tabs: { flexDirection: "row", borderRadius: radius.md, padding: 4 },
  tab: { flex: 1, minHeight: touchTarget.mobile - 4, alignItems: "center", justifyContent: "center", borderRadius: radius.sm },
  secret: {
    fontFamily: Platform.select({ ios: "Menlo", default: "monospace" }),
    fontSize: 18,
    letterSpacing: 1,
    textAlign: "center",
    padding: space[3],
  },
});
