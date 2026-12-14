// P1 end-to-end: marketing registration -> super admin approval -> school admin onboarding
// -> parent + student + guardian link -> parent OTP sign-in -> children visible only after verification
// -> revoke, suspend, sign-out. Runs against the real API (development mode, dev SMS/email outboxes),
// the web app and the marketing site, in system Chrome. See docs/TESTING_REPORT.md for how to run it.
/* eslint-disable no-console -- a CLI test runner reports progress on stdout */
import { execFileSync } from "node:child_process";
import { mkdirSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright-core";
import otplib from "otplib";

const { authenticator } = otplib;
const API = process.env.E2E_API_URL ?? "http://127.0.0.1:8000";
const WEB = process.env.E2E_WEB_URL ?? "http://localhost:3200";
const MKT = process.env.E2E_MARKETING_URL ?? "http://localhost:3100";
const API_DIR = fileURLToPath(new URL("../../apps/api", import.meta.url));
const SHOTS = process.env.E2E_SHOTS_DIR ?? join(tmpdir(), "schoolos-e2e-shots");
mkdirSync(SHOTS, { recursive: true });

const run = Date.now().toString(36);
const PASSWORD = "Correct-Horse-Battery-42";
const superEmail = `e2e-super-${run}@example.com`;
const adminEmail = `e2e-admin-${run}@example.com`;
const schoolName = `E2E Vidya Mandir ${run}`;
const parentPhone = `9${String(Date.now()).slice(-9)}`;
const admission = `ADM-${run}`.toUpperCase();

const L = (t) => new RegExp(`^${t.replace(/[.*+?^${}()|[\]\\/]/g, "\\$&")}\\s*\\*?$`);
const results = [];
function step(name) {
  console.log(`\n▶ ${name}`);
  results.push({ name, ok: false });
}
function pass() {
  results.at(-1).ok = true;
  console.log("  ✓");
}
function assert(cond, msg) {
  if (!cond) throw new Error(`Assertion failed: ${msg}`);
}

async function json(path) {
  const r = await fetch(`${API}${path}`);
  assert(r.ok, `${path} -> ${r.status}`);
  return r.json();
}

async function latestEmailLink(email, pattern) {
  for (let i = 0; i < 20; i++) {
    const box = await json(`/api/v1/dev/outbox/email?email=${encodeURIComponent(email)}`);
    for (const m of box) {
      const hit = String(m.body).match(pattern);
      if (hit) return hit[0];
    }
    await new Promise((r) => setTimeout(r, 300));
  }
  throw new Error(`no email matching ${pattern} for ${email}`);
}

async function latestOtp(phone) {
  for (let i = 0; i < 20; i++) {
    const box = await json(`/api/v1/dev/outbox/sms?phone=${phone}`);
    if (box[0]?.variables?.otp) return box[0].variables.otp;
    await new Promise((r) => setTimeout(r, 300));
  }
  throw new Error("no OTP in dev outbox");
}

const lastStep = new Map();
const stepNow = () => Math.floor(Date.now() / 30000);
/** TOTP codes are single-use per 30 s step (server replay protection): wait for a fresh step. */
async function freshTotp(secret) {
  while (stepNow() <= (lastStep.get(secret) ?? -1)) await new Promise((r) => setTimeout(r, 500));
  lastStep.set(secret, stepNow());
  return authenticator.generate(secret);
}

async function signInWithPassword(page, identifier, secret) {
  await page.goto(`${WEB}/login`);
  await page.getByLabel(L("Email or login ID")).fill(identifier);
  await page.getByLabel(L("Password")).fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  if (secret) {
    await page.getByLabel(L("Authenticator code")).fill(await freshTotp(secret));
    await page.getByRole("button", { name: "Verify and sign in" }).click();
  }
}

/** First sign-in for an admin: enrol TOTP and return the secret. */
async function enrolMfa(page) {
  await page.getByRole("button", { name: "Show my setup code" }).click();
  const keyText = await page
    .locator("code, .font-mono")
    .filter({ hasText: /^[A-Z2-7 ]{16,}$/ })
    .first()
    .innerText();
  const secret = keyText.replace(/\s/g, "");
  await page.getByLabel(L("Code from the app")).fill(await freshTotp(secret));
  await page.getByRole("button", { name: "Turn on and sign in" }).click();
  return secret;
}

async function signOut(page) {
  await page
    .getByRole("button", { name: /sign out/i })
    .first()
    .click();
  await page.waitForURL(/\/login/);
}

if (!process.env.SCHOOLOS_SECRET_KEY)
  throw new Error("Set SCHOOLOS_SECRET_KEY to the same value the API server uses (the CLI derives token hashes from it).");
const browser = await chromium.launch({ channel: process.env.E2E_BROWSER_CHANNEL ?? "chrome", headless: !process.env.E2E_HEADED });
const admin = await browser.newContext({ viewport: { width: 1280, height: 900 } });
const page = await admin.newPage();
const consoleErrors = [];
page.on("pageerror", (e) => consoleErrors.push(String(e)));

try {
  // ── C1: public registration on the marketing site ─────────────────────────
  step("Marketing: register a school (real API, validation, reference code)");
  await page.goto(`${MKT}/register`);
  await page.getByRole("button", { name: "Submit for review" }).click();
  await page.getByText(/Please fix \d+ fields/).waitFor();
  await page.getByLabel(L("School name")).fill(schoolName);
  await page.getByLabel(L("Address")).fill("12 Temple Street");
  await page.getByLabel(L("City / town")).fill("Madurai");
  await page.getByLabel(L("State / UT")).selectOption("Tamil Nadu");
  await page.getByLabel(L("PIN code")).fill("625001");
  await page.getByLabel(L("Board")).selectOption("CBSE");
  await page.getByLabel(L("Your name")).fill("Lakshmi Raman");
  await page.getByLabel(L("Your role")).fill("Principal");
  await page.getByLabel(L("Email")).fill(adminEmail);
  await page.getByLabel(L("Mobile number")).fill("9876501234");
  await page.getByRole("checkbox").check();
  await page.getByRole("button", { name: "Submit for review" }).click();
  await page.getByText("Application received").waitFor();
  const reference = (await page.locator("p.font-mono").innerText()).trim();
  assert(/^SOS-/.test(reference), `reference ${reference}`);
  await page.screenshot({ path: `${SHOTS}01-registered.png` });
  pass();

  step("Marketing: duplicate registration is refused");
  await page.goto(`${MKT}/register`);
  await page.getByLabel(L("School name")).fill(schoolName);
  await page.getByLabel(L("Address")).fill("12 Temple Street");
  await page.getByLabel(L("City / town")).fill("Madurai");
  await page.getByLabel(L("State / UT")).selectOption("Tamil Nadu");
  await page.getByLabel(L("PIN code")).fill("625001");
  await page.getByLabel(L("Your name")).fill("Lakshmi Raman");
  await page.getByLabel(L("Your role")).fill("Principal");
  await page.getByLabel(L("Email")).fill(adminEmail);
  await page.getByLabel(L("Mobile number")).fill("9876501234");
  await page.getByRole("checkbox").check();
  await page.getByRole("button", { name: "Submit for review" }).click();
  await page
    .getByText(/already/i)
    .first()
    .waitFor();
  pass();

  step("Marketing: status check shows pending");
  await page.goto(`${MKT}/register/status`);
  await page.getByLabel(L("Reference code")).fill(reference);
  await page.getByLabel(L("Contact email")).fill(adminEmail);
  await page.getByRole("button", { name: "Check status" }).click();
  await page.getByText("Status: pending").waitFor();
  pass();

  step("Registration grants no access: the contact cannot sign in");
  await page.goto(`${WEB}/login`);
  await page.getByLabel(L("Email or login ID")).fill(adminEmail);
  await page.getByLabel(L("Password")).fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await page
    .getByText(/sign-in didn.t work/i)
    .first()
    .waitFor();
  pass();

  // ── Super admin: provisioned by the operator CLI, activates, enrols MFA ──
  step("Operator CLI provisions a super admin; activation + MFA enrolment");
  const cliOut = execFileSync(
    "uv",
    ["run", "--no-sync", "python", "-m", "app.cli", "create-platform-admin", "--email", superEmail, "--name", "E2E Super Admin"],
    {
      cwd: API_DIR,
      env: {
        ...process.env,
        DISABLE_SQLALCHEMY_CEXT_RUNTIME: "1",
        SCHOOLOS_WEB_APP_URL: WEB,
        SCHOOLOS_SECRET_KEY: process.env.SCHOOLOS_SECRET_KEY,
      },
      encoding: "utf8",
    },
  );
  const activation = cliOut.match(/https?:\/\/\S+\/activate#token=\S+/)?.[0];
  assert(activation, `no activation link in CLI output`);
  await page.goto(activation);
  await page.getByLabel(L("New password")).fill(PASSWORD);
  await page.getByLabel(L("Confirm password")).fill(PASSWORD);
  await page.getByRole("button", { name: "Activate account" }).click();
  await page.getByText("Password saved").waitFor();
  await signInWithPassword(page, superEmail, null);
  const superSecret = await enrolMfa(page);
  await page.waitForURL(/\/app(\/|$)/);
  pass();

  step("Super admin reviews and approves the application");
  await page.goto(`${WEB}/app/platform/applications?status=pending`);
  await page.getByPlaceholder(/Search name/).fill(reference);
  await page.getByRole("link", { name: new RegExp(schoolName) }).click();
  await page.getByRole("heading", { name: schoolName }).waitFor();
  await page.screenshot({ path: `${SHOTS}02-application.png` });
  await page.getByRole("button", { name: "Approve school…" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Approve", exact: true }).click();
  await page.getByText("School approved").waitFor();
  pass();

  step("Platform audit records the approval");
  await page.goto(`${WEB}/app/platform/audit`);
  await page
    .getByText(/application\.approved|school\.approved/)
    .first()
    .waitFor();
  await page.screenshot({ path: `${SHOTS}03-platform-audit.png` });
  await signOut(page);
  pass();

  // ── School admin onboarding ───────────────────────────────────────────────
  step("School admin accepts the emailed invitation and enrols MFA");
  const invite = await latestEmailLink(adminEmail, /https?:\/\/\S+\/invite#token=[\w-]+/);
  await page.goto(invite);
  await page.getByLabel(L("Create a password")).fill(PASSWORD);
  await page.getByLabel(L("Confirm password")).fill(PASSWORD);
  await page.getByRole("button", { name: /accept|join|create/i }).click();
  await page.getByText("Invitation accepted").waitFor();
  await signInWithPassword(page, adminEmail, null);
  await enrolMfa(page);
  await page.waitForURL(/\/app/);
  pass();

  step("Approved (not active) school: only setup is reachable");
  await page.goto(`${WEB}/app/school/people`);
  await page.getByText("Not available in this workspace").first().waitFor();
  pass();

  step("School admin completes setup -> school becomes active");
  await page.goto(`${WEB}/app/school/setup`);
  await page.getByRole("button", { name: "Complete setup and activate" }).waitFor();
  await page.getByLabel(L("School email")).fill(`office-${run}@example.com`);
  await page.getByLabel(L("School phone")).fill("9443012345");
  await page.getByRole("button", { name: "Complete setup and activate" }).click();
  await page.getByText("Your school is active").waitFor();
  await page.reload();
  await page.getByRole("link", { name: "Accounts & invites" }).first().waitFor();
  await page.screenshot({ path: `${SHOTS}04-active.png` });
  pass();

  step("School admin adds a parent, a student and a pending guardian link");
  await page.goto(`${WEB}/app/school/people`);
  await page.getByLabel(L("Role")).selectOption("parent");
  await page.getByLabel(L("Full name")).fill("Ravi Kumar");
  await page.getByLabel(L("Mobile number")).fill(parentPhone);
  await page.getByRole("button", { name: "Add parent" }).click();
  await page.getByText(/Ravi Kumar was added/).waitFor();
  await page.goto(`${WEB}/app/school/students`);
  await page.getByRole("button", { name: "Admit student" }).click();
  await page.getByRole("dialog").getByLabel(L("Full name")).fill("Anika Kumar");
  await page.getByRole("dialog").getByLabel(L("Admission number")).fill(admission);
  await page.getByRole("dialog").getByRole("button", { name: "Admit student" }).click();
  await page.getByText("Anika Kumar admitted").waitFor();
  await page.getByRole("dialog").getByRole("button", { name: "Close" }).click();
  await page.getByText(admission).waitFor();
  await page.goto(`${WEB}/app/school/guardians`);
  await page.getByLabel(L("Find student")).fill(admission);
  await page.getByLabel(L("Student")).selectOption({ label: `Anika Kumar (${admission})` });
  await page.getByLabel(L("Parent")).selectOption({ index: 1 });
  await page.getByLabel(L("Relationship")).selectOption("father");
  await page.getByRole("button", { name: "Create pending link" }).click();
  await page.getByText("Anika Kumar").first().waitFor();
  pass();

  // ── Parent (second browser) ───────────────────────────────────────────────
  const parentCtx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true });
  const parent = await parentCtx.newPage();
  parent.on("pageerror", (e) => consoleErrors.push(String(e)));

  step("Parent signs in with OTP from the dev SMS outbox");
  await parent.goto(`${WEB}/login`);
  await parent
    .getByRole("radio", { name: "Parents" })
    .or(parent.getByRole("tab", { name: "Parents" }))
    .or(parent.getByRole("button", { name: "Parents" }))
    .first()
    .click();
  await parent.getByLabel(L("Mobile number")).fill(parentPhone);
  await parent.getByRole("button", { name: "Send code" }).click();
  await parent.getByLabel(L("One-time code")).waitFor();
  const wrong = (await latestOtp(parentPhone)) === "000000" ? "111111" : "000000";
  await parent.getByLabel(L("One-time code")).fill(wrong);
  await parent.getByRole("button", { name: "Sign in", exact: true }).click();
  await parent
    .getByText(/incorrect|expired|didn.t match/i)
    .first()
    .waitFor();
  await parent.getByLabel(L("One-time code")).fill(await latestOtp(parentPhone));
  await parent.getByRole("button", { name: "Sign in", exact: true }).click();
  await parent.waitForURL(/\/app/);
  pass();

  step("Pending link: the parent sees no student data");
  await parent.goto(`${WEB}/app/children`);
  await parent.getByText("No children linked yet").waitFor();
  assert(!(await parent.getByText("Anika Kumar").count()), "student visible before verification");
  const direct = await parent.evaluate(async () => (await fetch("/api/v1/me/children")).json());
  assert(Array.isArray(direct) && direct.length === 0, "API returned children before verification");
  pass();

  step("Parent cannot reach school admin APIs");
  const forbidden = await parent.evaluate(async () => (await fetch("/api/v1/school/members")).status);
  assert(forbidden === 403, `school members -> ${forbidden}`);
  pass();

  step("School admin verifies the link -> the parent now sees the child");
  await page.goto(`${WEB}/app/school/guardians`);
  await page.getByRole("button", { name: "Verify relationship" }).first().click();
  await page.getByRole("button", { name: "Verify relationship" }).waitFor({ state: "detached" });
  await parent.reload();
  await parent.getByText("Anika Kumar").waitFor();
  await parent.screenshot({ path: `${SHOTS}05-parent-children.png` });
  pass();

  step("Revoking the link removes access immediately");
  await page
    .getByRole("radio", { name: "Verified" })
    .or(page.getByRole("tab", { name: "Verified" }))
    .or(page.getByRole("button", { name: "Verified" }))
    .first()
    .click();
  await page.getByRole("button", { name: "Revoke" }).first().click();
  await page.getByLabel(L("Reason")).fill("E2E revoke check");
  await page.getByRole("button", { name: "Confirm revoke" }).click();
  await page.getByRole("button", { name: "Confirm revoke" }).waitFor({ state: "detached" });
  await parent.reload();
  await parent.getByText("No children linked yet").waitFor();
  pass();

  step("School audit shows the guardian lifecycle");
  await page.goto(`${WEB}/app/school/audit`);
  await page
    .getByText(/guardian_link\.verified/)
    .first()
    .waitFor();
  await page
    .getByText(/guardian_link\.revoked/)
    .first()
    .waitFor();
  pass();

  step("Super admin suspends the school -> members are locked out");
  await signOut(page);
  await signInWithPassword(page, superEmail, superSecret);
  await page.waitForURL(/\/app/);
  await page.goto(`${WEB}/app/platform/schools`);
  await page.getByPlaceholder(/Search name/).fill(schoolName);
  await page.getByRole("link", { name: new RegExp(schoolName) }).click();
  await page.getByLabel(L("Reason for suspension")).fill("E2E suspension check");
  await page.getByRole("button", { name: "Suspend school" }).click();
  await page.getByText("Suspended", { exact: true }).waitFor();
  const afterSuspend = await parent.evaluate(async () => (await fetch("/api/v1/me/children")).status);
  assert(afterSuspend === 403, `parent after suspension -> ${afterSuspend}`);
  await page.getByRole("button", { name: "Reactivate school" }).click();
  await page.getByRole("button", { name: "Suspend school" }).waitFor();
  pass();

  step("Sign-out invalidates the parent session");
  await parent.goto(`${WEB}/app/account`);
  await signOut(parent);
  const afterLogout = await parent.evaluate(async () => (await fetch("/api/v1/auth/session")).status);
  assert(afterLogout === 401, `session after logout -> ${afterLogout}`);
  pass();

  step("No uncaught page errors");
  assert(consoleErrors.length === 0, consoleErrors.join("\n"));
  pass();
} catch (e) {
  console.error("\n✗", e.message);
  await page.screenshot({ path: `${SHOTS}failure-admin.png` }).catch(() => {});
  for (const p of browser.contexts().flatMap((c) => c.pages()))
    await p.screenshot({ path: `${SHOTS}failure-${Math.random().toString(36).slice(2, 6)}.png` }).catch(() => {});
} finally {
  await browser.close();
  const failed = results.filter((r) => !r.ok);
  console.log(`\n${results.length - failed.length}/${results.length} steps passed`);
  process.exitCode = failed.length ? 1 : 0;
}
