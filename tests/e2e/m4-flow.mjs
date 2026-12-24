// M4 end-to-end acceptance: fees, online payment, reconciliation, announcements, parent-school
// messages and reminders through the real web UI and API. People and classes come from
// tests/e2e/m4_seed.py (synthetic); everything else is created through the product itself.
// Payments use the built-in simulator: no money moves and no provider is contacted.
// See docs/TESTING_REPORT.md for how to run it.
/* eslint-disable no-console -- a CLI test runner reports progress on stdout */
import { mkdirSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright-core";
import otplib from "otplib";
import { PASSWORD, python, redact, requireSafeTargets, retireAccounts, runSeed } from "./e2e-env.mjs";

const { authenticator } = otplib;
const API = process.env.E2E_API_URL ?? "http://127.0.0.1:8000";
const WEB = process.env.E2E_WEB_URL ?? "http://localhost:3200";
const SHOTS = process.env.E2E_SHOTS_DIR ?? join(tmpdir(), "schoolos-m4-shots");
mkdirSync(SHOTS, { recursive: true });
const shot = async (p, name) => {
  await p.waitForLoadState("networkidle");
  await p.screenshot({ path: join(SHOTS, `${name}.png`), fullPage: true });
};

const L = (t) => new RegExp(`^${t.replace(/[.*+?^${}()|[\]\\/]/g, "\\$&")}\\s*\\*?$`);
const results = [];
function step(name) {
  console.log(`\n▶ ${results.length + 1}. ${name}`);
  results.push({ name, ok: false });
}
function pass() {
  results.at(-1).ok = true;
  console.log("  ✓");
}
function assert(cond, msg) {
  if (!cond) throw new Error(`Assertion failed: ${msg}`);
}

// The seeded schools use the default Asia/Kolkata time zone.
const ymd = (d) => new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata" }).format(d);
const today = ymd(new Date());
const plusDays = (n) => ymd(new Date(Date.now() + n * 86400000));

requireSafeTargets(API, WEB);
const seed = runSeed("m4_seed.py");

const lastStep = new Map();
const stepNow = () => Math.floor(Date.now() / 30000);
// The seed itself signed the administrators in, so the code of that moment is already used.
const seededAt = stepNow();
async function freshTotp(secret) {
  while (stepNow() <= (lastStep.get(secret) ?? seededAt)) await new Promise((r) => setTimeout(r, 500));
  lastStep.set(secret, stepNow());
  return authenticator.generate(secret);
}

async function signIn(page, identifier, secret) {
  await page.goto(`${WEB}/login`);
  await page.getByLabel(L("Email or login ID")).fill(identifier);
  await page.getByLabel(L("Password")).fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  if (secret) {
    await page.getByLabel(L("Authenticator code")).fill(await freshTotp(secret));
    await page.getByRole("button", { name: "Verify and sign in" }).click();
  }
  await page.waitForURL(/\/app(\/|$|\?)/);
}

async function latestOtp(phone) {
  for (let i = 0; i < 20; i++) {
    const r = await fetch(`${API}/api/v1/dev/outbox/sms?phone=${encodeURIComponent(phone)}`);
    const box = r.ok ? await r.json() : [];
    if (box[0]?.variables?.otp) return box[0].variables.otp;
    await new Promise((res) => setTimeout(res, 300));
  }
  throw new Error("no OTP in dev outbox");
}

/** Same-origin API call from inside a signed-in page (cookie + CSRF, exactly as the app does). */
async function call(page, method, path, body) {
  return page.evaluate(
    async ({ method, path, body }) => {
      const csrf = document.cookie
        .split("; ")
        .find((c) => c.startsWith("schoolos_csrf="))
        ?.split("=")[1];
      const r = await fetch(path, {
        method,
        headers: { "Content-Type": "application/json", ...(csrf ? { "X-CSRF-Token": decodeURIComponent(csrf) } : {}) },
        body: body ? JSON.stringify(body) : undefined,
      });
      const text = await r.text();
      let data = null;
      try {
        data = JSON.parse(text);
      } catch {
        data = text;
      }
      return { status: r.status, data };
    },
    { method, path, body },
  );
}
const get = async (page, path) => (await call(page, "GET", path)).data;

async function until(check, what, ms = 15000) {
  const end = Date.now() + ms;
  while (Date.now() < end) {
    if (await check()) return;
    await new Promise((r) => setTimeout(r, 300));
  }
  throw new Error(`Timed out waiting for: ${what}`);
}

const button = (page, name) => page.getByRole("button", { name, exact: true });
const confirm = async (page, opener, confirmLabel, reason) => {
  await button(page, opener).first().click();
  const dialog = page.getByRole("dialog");
  if (reason) await dialog.getByRole("textbox").fill(reason);
  await dialog.getByRole("button", { name: confirmLabel, exact: true }).click();
  await dialog.waitFor({ state: "detached" });
};

const PDF = Buffer.from("%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF");

const browser = await chromium.launch({ channel: process.env.E2E_BROWSER_CHANNEL ?? "chrome", headless: !process.env.E2E_HEADED });
const errors = [];
async function person(viewport = { width: 1360, height: 900 }) {
  const ctx = await browser.newContext({ viewport, timezoneId: "Asia/Kolkata" });
  const p = await ctx.newPage();
  p.on("pageerror", (e) => errors.push(String(e)));
  return p;
}
const A = seed.a;
const [ANU, BALA, CHITRA, DEV] = A.students;
const ids = {};
const SECTION = "Class 6 · A";

/** Background work, as the worker process does it. */
const seedCommand = (...args) =>
  JSON.parse(
    python(["../../tests/e2e/m4_seed.py", ...args], { SCHOOLOS_E2E_PASSWORD: PASSWORD })
      .trim()
      .split("\n")
      .at(-1),
  );
const runJobs = () => seedCommand("run-jobs", A.school_id).done;
const office = (student) => `/api/v1/fees/accounts/${student}`;
/** The account, after checking that its ledger, invoices and credit agree. */
async function account(page, student) {
  const a = await get(page, office(student));
  const sum = a.ledger.reduce((n, l) => n + l.amount_minor, 0);
  assert(sum === a.summary.balance_minor, `ledger adds up to ${sum}, balance is ${a.summary.balance_minor}`);
  assert(a.summary.balance_minor === a.summary.outstanding_minor - a.summary.credit_minor, "balance differs from dues minus credit");
  return a;
}
const approve = async (page, what) => {
  const item = page.getByRole("listitem").filter({ hasText: what }).first();
  await button(item, "Approve").click();
  const dialog = page.getByRole("dialog");
  await button(dialog, "Approve").click();
  await dialog.waitFor({ state: "detached" });
};

try {
  step("Everyone signs in: administrator, accountant, two teachers, student and parent");
  const admin = await person();
  const accountant = await person();
  const teacher = await person();
  const outsider = await person();
  const student = await person();
  const parent = await person();
  await signIn(admin, A.admin.email, A.admin.totp);
  await signIn(accountant, A.accountant.email, A.accountant.totp);
  await signIn(teacher, A.teacher.email);
  await signIn(outsider, A.outsider.email);
  await signIn(student, A.student.login_id);
  await parent.goto(`${WEB}/login`);
  await parent
    .getByRole("radio", { name: "Parents" })
    .or(parent.getByRole("tab", { name: "Parents" }))
    .or(parent.getByRole("button", { name: "Parents" }))
    .first()
    .click();
  await parent.getByLabel(L("Mobile number")).fill(A.parent.phone.replace("+91", ""));
  await button(parent, "Send code").click();
  await parent.getByLabel(L("One-time code")).fill(await latestOtp(A.parent.phone));
  await button(parent, "Sign in").click();
  await parent.waitForURL(/\/app(\/|$|\?)/);
  pass();

  // ── Fees ───────────────────────────────────────────────────────────────────
  step("Admin sets the school's own fee rules and connects the payment simulator");
  await admin.goto(`${WEB}/app/fees/settings`);
  await admin.getByLabel("Families may pay part of an invoice online").check();
  await admin.getByLabel("Two people for every approval").check();
  await admin.getByLabel("Cheque", { exact: true }).check();
  await admin.getByLabel(L("Student categories")).fill("Day scholar\nBoarder");
  await button(admin, "Save settings").click();
  await admin.getByText("Saved.").waitFor();
  await button(admin, "Connect a provider").click();
  const connecting = admin.getByRole("dialog");
  await connecting.getByLabel(L("Name in SchoolOS")).fill("Test payments");
  await button(connecting, "Connect").click();
  await connecting.waitFor({ state: "detached" });
  if (await button(admin, "Turn on").count()) await confirm(admin, "Turn on", "Turn on");
  await admin.getByText("In use", { exact: true }).waitFor();
  await shot(admin, "m4-01-fee-settings");
  pass();

  step("Accountant names the fees and drafts a plan with two installments; only an administrator can activate it");
  await accountant.goto(`${WEB}/app/fees/plans`);
  for (const [name, category] of [
    ["Tuition", "tuition"],
    ["Lab", "lab"],
  ]) {
    await button(accountant, "Add").click();
    const d = accountant.getByRole("dialog");
    await d.getByLabel(L("Name")).fill(name);
    await d.getByLabel(L("Category")).selectOption(category);
    await button(d, "Save").click();
    await d.waitFor({ state: "detached" });
    await button(accountant, `Archive: ${name}`).waitFor();
  }
  await button(accountant, "New fee plan").click();
  await accountant.getByLabel(L("Plan name")).fill("Class 6 fees");
  await accountant.getByLabel(L("Class")).selectOption(A.class_id);
  await accountant.getByLabel(L("Fee 1")).selectOption({ label: "Tuition" });
  await accountant.getByLabel(L("Amount")).first().fill("10000");
  await button(accountant, "Add a fee").click();
  await accountant.getByLabel(L("Fee 2")).selectOption({ label: "Lab" });
  await accountant.getByLabel(L("Amount")).nth(1).fill("2000");
  await accountant.getByLabel(L("Charged with")).nth(1).selectOption("first");
  await accountant.getByLabel(L("How often")).selectOption("half_yearly");
  for (const [i, [label, issue, due]] of [
    ["Term 1", today, plusDays(3)],
    ["Term 2", plusDays(40), plusDays(50)],
  ].entries()) {
    await accountant.getByLabel(L(`Installment ${i + 1}`)).fill(label);
    await accountant.getByLabel(L("Invoice date")).nth(i).fill(issue);
    await accountant.getByLabel(L("Due")).nth(i).fill(due);
  }
  await accountant.getByText("22,000.00 for the year, before tax and concessions").waitFor();
  await shot(accountant, "m4-02-plan-editor");
  await button(accountant, "Save draft").click();
  await button(accountant, "New fee plan").waitFor();
  ids.plan = (await get(accountant, "/api/v1/fees/plans"))[0].id;
  assert((await button(accountant, "Activate").count()) === 0, "the accountant is offered activation");
  assert((await call(accountant, "POST", `/api/v1/fees/plans/${ids.plan}/activate`)).status === 403, "accountant activated a plan");
  await admin.goto(`${WEB}/app/fees/plans`);
  await confirm(admin, "Activate", "Activate");
  await admin.getByText("Class 6 fees is in use.").waitFor();
  pass();

  step("Accountant gives the plan to the whole class");
  await accountant.reload();
  await confirm(accountant, "Give to students", "Give plan");
  await accountant.getByText("4 students were given Class 6 fees.").waitFor();
  await shot(accountant, "m4-03-plans");
  pass();

  step("Accountant asks for a sibling concession; the administrator approves it and the accountant can't");
  await accountant.goto(`${WEB}/app/fees/approvals`);
  await button(accountant, "Request a concession").click();
  const asking = accountant.getByRole("dialog");
  await asking.getByLabel(L("Student")).fill("Anu");
  await asking.getByRole("button", { name: /^Anu Reddy/ }).click();
  await asking.getByLabel(L("Percent")).fill("10");
  await asking.getByLabel(L("Reason")).fill("Brother in Class 6 B");
  await button(asking, "Ask for approval").click();
  await asking.waitFor({ state: "detached" });
  await accountant.getByText("Brother in Class 6 B").waitFor();
  ids.concession = (await get(accountant, "/api/v1/fees/concessions"))[0].id;
  const self = await call(accountant, "POST", `/api/v1/fees/concessions/${ids.concession}/decide`, { approve: true });
  assert(self.status === 403, `the accountant decided a concession: ${self.status}`);
  await admin.goto(`${WEB}/app/fees/approvals`);
  await admin.getByText("Brother in Class 6 B").waitFor();
  await shot(admin, "m4-04-approvals");
  await approve(admin, "Brother in Class 6 B");
  await admin.getByText("The concession for Anu Reddy was approved.").waitFor();
  pass();

  step("Accountant previews and issues the term's invoices; running it again bills nobody twice");
  await accountant.goto(`${WEB}/app/fees/invoices`);
  await button(accountant, "Create from plans").click();
  const billing = accountant.getByRole("dialog");
  await button(billing, "Preview").click();
  await billing.getByText(/^4 invoices for 4 students, .*46,800\.00 after concessions and tax\.$/).waitFor();
  await button(billing, "Create and issue").click();
  await billing.waitFor({ state: "detached" });
  await accountant.getByText(/^4 invoices created, /).waitFor();
  await shot(accountant, "m4-05-invoices");
  await button(accountant, "Create from plans").click();
  await button(billing, "Preview").click();
  await billing.getByText("Everything up to this date is billed already.").waitFor();
  await accountant.keyboard.press("Escape");
  const bills = (await get(accountant, "/api/v1/fees/invoices")).items;
  for (const i of bills) ids[i.student_id] = i.id;
  assert(bills.length === 4 && new Set(bills.map((i) => i.number)).size === 4, "not four invoices with their own numbers");
  pass();

  step("The concession shows on the invoice, and the parent opens the invoice of a linked child only");
  assert(runJobs() > 0, "issuing invoices queued no notices");
  await parent.goto(`${WEB}/app/fees?student=${ANU}`);
  await parent.getByRole("checkbox", { name: /^Pay / }).first().waitFor();
  await shot(parent, "m4-06-parent-fees");
  await parent.goto(`${WEB}/app/fees/invoices/${ids[ANU]}`);
  await parent
    .getByText(/Sibling/)
    .first()
    .waitFor();
  const seen = (await get(parent, `/api/v1/me/fees/invoices/${ids[ANU]}`)).invoice;
  assert(seen.total_minor === 1080000, `10% off 12,000 gave ${seen.total_minor}`);
  await shot(parent, "m4-07-parent-invoice");
  const foreign = await call(parent, "GET", `/api/v1/me/fees/invoices/${ids[BALA]}`);
  assert(foreign.status === 404, `parent opened another family's invoice: ${foreign.status}`);
  pass();

  // ── Online payment ─────────────────────────────────────────────────────────
  const startPayment = async (child, amount) => {
    await parent.goto(`${WEB}/app/fees?student=${child}`);
    await parent.getByRole("checkbox", { name: /^Pay / }).first().check();
    if (amount)
      await parent
        .getByRole("textbox", { name: /^Amount to pay for / })
        .first()
        .fill(String(amount));
    await parent.getByRole("button", { name: /^Pay \S*\d/ }).click();
    await parent.waitForURL(/\/pay\/simulator\/sim_/);
    await button(parent, "Pay").waitFor();
    return parent.url().split("/").at(-1);
  };

  step("Parent starts a part payment; coming back from the payment page is not taken for a payment");
  const ref = await startPayment(ANU, 4000);
  await shot(parent, "m4-08-simulator");
  assert((await account(accountant, ANU)).summary.outstanding_minor === 1080000, "starting a payment changed the balance");
  const started = (await get(parent, `/api/v1/me/fees/children/${ANU}`)).open_order;
  assert(started, "the started payment isn't shown as unfinished");
  await parent.goto(`${WEB}/pay/return?order=${started.id}`);
  await parent.getByText("Waiting for confirmation").waitFor();
  assert((await account(accountant, ANU)).summary.outstanding_minor === 1080000, "coming back was credited");
  pass();

  step("The provider's signed message confirms it; the ledger has it once and a receipt exists");
  await parent.goto(`${WEB}/pay/simulator/${ref}`);
  await button(parent, "Pay").click();
  await parent.getByRole("heading", { name: "Payment confirmed" }).waitFor();
  await parent.getByText("This was a test payment. No money was received.").waitFor();
  await shot(parent, "m4-09-payment-confirmed");
  let anu = await account(accountant, ANU);
  assert(anu.summary.outstanding_minor === 680000, `10,800 less 4,000 left ${anu.summary.outstanding_minor}`);
  assert(anu.payments.length === 1 && anu.payments[0].status === "confirmed", "not exactly one confirmed payment");
  assert(anu.invoices.find((i) => i.id === ids[ANU]).status === "partially_paid", "invoice isn't partially paid");
  ids.online = anu.payments[0].id;
  ids.receipt = anu.payments[0].receipt_id;
  const receipt = async () => {
    const r = await parent.request.get(`${WEB}/api/v1/fee-documents/receipts/${ids.receipt}/pdf`);
    return { status: r.status(), body: await r.body() };
  };
  const printed = await receipt();
  assert(printed.status === 200 && printed.body.subarray(0, 5).toString() === "%PDF-", `receipt: ${printed.status}`);
  assert((await receipt()).body.equals(printed.body), "the same receipt came out differently");
  pass();

  step("A repeated, a replayed and a forged provider message change nothing");
  const again = seedCommand("event", A.school_id, ref);
  const send = async (signature, body = again.body) => {
    const path = again.path.startsWith("/api") ? again.path : `/api/v1${again.path}`;
    const r = await fetch(`${API}${path}`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "x-simulator-signature": signature },
      body,
    });
    return r.status;
  };
  assert((await send(again.signature)) === 200, "a second message about the same payment wasn't accepted quietly");
  assert((await send(again.signature)) === 200, "the same event twice wasn't accepted quietly");
  const changed = again.body.replace('"amount": 400000', '"amount": 900000');
  assert(changed !== again.body, "the forged message is the same as the real one");
  const forged = [await send("0".repeat(64)), await send(again.signature, changed)];
  assert(
    forged.every((s) => s >= 400 && s < 500),
    `forged messages answered ${forged}`,
  );
  anu = await account(accountant, ANU);
  assert(anu.payments.length === 1 && anu.summary.outstanding_minor === 680000, "a repeated message changed the ledger");
  pass();

  step("A declined payment credits nothing; one whose message was lost is found by asking the provider");
  await startPayment(ANU, 1000);
  await button(parent, "Decline the payment").click();
  await parent.getByRole("heading", { name: "The payment didn't go through" }).waitFor();
  await shot(parent, "m4-10-payment-declined");
  assert((await account(accountant, ANU)).summary.outstanding_minor === 680000, "a declined payment was credited");
  await startPayment(DEV);
  await button(parent, "Pay, but lose the provider's message").click();
  await parent.getByRole("heading", { name: "Payment confirmed" }).waitFor({ timeout: 60000 });
  assert((await account(accountant, DEV)).summary.outstanding_minor === 0, "the recovered payment wasn't credited");
  pass();

  // ── The office ─────────────────────────────────────────────────────────────
  step("Accountant records cash and a cheque; the cheque counts only once the bank has cleared it");
  const record = async (child, amount, fill) => {
    await accountant.goto(`${WEB}/app/fees/accounts/${child}`);
    await button(accountant, "Record payment").click();
    const d = accountant.getByRole("dialog");
    await d.getByLabel(L("Amount received")).fill(String(amount));
    if (fill) await fill(d);
    await d.getByRole("button", { name: /^Record \S*\d/ }).click();
    await d.waitFor({ state: "detached" });
  };
  await record(BALA, 5000);
  assert((await account(accountant, BALA)).summary.outstanding_minor === 700000, "cash wasn't credited");
  await record(CHITRA, 12000, async (d) => {
    await d.getByLabel(L("How it was paid")).selectOption("cheque");
    await d.getByLabel(L("Cheque number")).fill("004512");
  });
  let chitra = await account(accountant, CHITRA);
  assert(chitra.summary.outstanding_minor === 1200000 && chitra.payments[0].status === "pending", "an uncleared cheque was credited");
  await accountant.goto(`${WEB}/app/fees/payments?id=${chitra.payments[0].id}`);
  await button(accountant, "Money arrived").click();
  const cleared = accountant.getByRole("dialog");
  if (await cleared.getByRole("textbox").count()) await cleared.getByRole("textbox").first().fill("Seen on the bank statement");
  await shot(accountant, "m4-11-cheque");
  await cleared.getByRole("button", { name: /^Confirm payment/ }).click();
  await cleared.waitFor({ state: "detached" });
  chitra = await account(accountant, CHITRA);
  assert(chitra.summary.outstanding_minor === 0 && chitra.payments[0].receipt_id, "the cleared cheque has no receipt");
  pass();

  step("A refund needs an administrator and is a new entry: the payment stays as it was recorded");
  const cash = (await account(accountant, BALA)).payments[0];
  await accountant.goto(`${WEB}/app/fees/payments?id=${cash.id}`);
  await button(accountant, "Refund or reverse").click();
  const refund = accountant.getByRole("dialog");
  await refund.getByLabel(L("Amount")).fill("1000");
  await refund.getByLabel(L("Reason")).fill("Paid too much by mistake");
  await button(refund, "Ask for approval").click();
  await refund.waitFor({ state: "detached" });
  assert((await account(accountant, BALA)).summary.outstanding_minor === 700000, "a refund took effect before approval");
  await admin.goto(`${WEB}/app/fees/approvals`);
  await approve(admin, "Paid too much by mistake");
  await admin.getByText("The refund for Bala Naik was approved.").waitFor();
  const bala = await account(accountant, BALA);
  assert(bala.summary.outstanding_minor === 800000, `after the refund ${bala.summary.outstanding_minor} is due`);
  assert(bala.payments[0].amount_minor === 500000, "the recorded payment was edited");
  assert(bala.ledger.length === 3, `expected invoice, payment and refund, got ${bala.ledger.length} entries`);
  await accountant.goto(`${WEB}/app/fees/accounts/${BALA}`);
  await accountant.getByText("Every entry that changed the balance").waitFor();
  await shot(accountant, "m4-12-student-account");
  pass();

  step("Admin counts the day's cash, which matches payments less refunds, and downloads every report");
  await admin.goto(`${WEB}/app/fees/daily-close`);
  const cashRow = admin.getByRole("row").filter({ hasText: "Cash" });
  await cashRow.getByText("4,000.00").first().waitFor();
  await button(cashRow, "Enter count").click();
  const counting = admin.getByRole("dialog");
  await counting.getByLabel(L("Cash counted")).fill("4000");
  await button(counting, "Save count").click();
  await cashRow.getByText("Matches").waitFor();
  await shot(admin, "m4-13-daily-close");
  for (const kind of [
    "outstanding",
    "overdue",
    "collections",
    "daily",
    "monthly",
    "classes",
    "categories",
    "methods",
    "concessions",
    "refunds",
    "reconciliation",
  ]) {
    await admin.goto(`${WEB}/app/fees/reports?kind=${kind}`);
    await admin.getByText(/^Generated /).waitFor();
    for (const format of ["CSV", "PDF"]) {
      const href = await admin.getByRole("link", { name: format, exact: true }).getAttribute("href");
      const r = await admin.request.get(new URL(href, WEB).href);
      assert(r.status() === 200, `${kind} as ${format}: ${r.status()}`);
    }
  }
  await admin.goto(`${WEB}/app/fees/reports?kind=methods`);
  await admin.getByRole("region").getByText("Cash").first().waitFor();
  await shot(admin, "m4-14-report");
  pass();

  // ── Announcements ──────────────────────────────────────────────────────────
  step("Admin writes an announcement for the parents of one section, attaches a file and publishes it");
  await admin.goto(`${WEB}/app/announcements?view=manage`);
  await button(admin, "New announcement").click();
  await admin.getByLabel(L("Where")).selectOption("sections");
  await admin.getByLabel(SECTION).check();
  await admin.getByText(/^1 person now: 1 parent/).waitFor();
  await admin.getByLabel(L("Title")).fill("Science visit on Friday");
  await admin.getByLabel(L("Text")).fill("The class visits the science centre on Friday.\nPlease send a packed lunch.");
  await admin.getByLabel("Ask everyone to confirm that they read it").check();
  await shot(admin, "m4-15-announcement-editor");
  await button(admin, "Save draft").click();
  await button(admin, "Publish now").waitFor();
  assert((await get(parent, "/api/v1/me/announcements")).length === 0, "a draft is visible");
  await admin.locator('input[type="file"]').setInputFiles({ name: "plan.pdf", mimeType: "application/pdf", buffer: PDF });
  await admin.getByText("plan.pdf").first().waitFor();
  await confirm(admin, "Publish now", "Publish");
  await admin.getByText("Who has seen it").waitFor();
  ids.announcement = (await get(admin, "/api/v1/announcements"))[0].id;
  pass();

  step("It reaches only the chosen audience");
  runJobs();
  const mine = await get(parent, "/api/v1/me/announcements");
  assert(mine.length === 1 && mine[0].files.length === 1, "the parent didn't get it");
  ids.file = mine[0].files[0].id;
  assert((await parent.request.get(`${WEB}/api/v1/communication-files/${ids.file}`)).status() === 200, "the parent can't open its file");
  for (const [who, p] of [
    ["student", student],
    ["teacher", teacher],
    ["unrelated teacher", outsider],
    ["accountant", accountant],
  ]) {
    assert((await get(p, "/api/v1/me/announcements")).length === 0, `the ${who} got it`);
    const file = await call(p, "GET", `/api/v1/communication-files/${ids.file}`);
    assert(file.status === 404, `the ${who} and its file: ${file.status}`);
  }
  pass();

  step("Parent reads and confirms it; the admin sees who has");
  await parent.goto(`${WEB}/app/announcements?id=${ids.announcement}`);
  await parent.getByRole("heading", { name: "Science visit on Friday" }).waitFor();
  await shot(parent, "m4-16-parent-announcement");
  await button(parent, "I have read this").click();
  await parent.getByText("You confirmed that you have read this").waitFor();
  await admin.goto(`${WEB}/app/announcements?view=manage`);
  await button(admin, "Science visit on Friday").click();
  await admin.getByText(/^1 of 1 read it, 1 confirmed it/).waitFor();
  await shot(admin, "m4-17-announcement-reach");
  pass();

  // ── Messages ───────────────────────────────────────────────────────────────
  step("Parent writes to the child's teacher, who answers; nobody else can read it, and students have no messages");
  await parent.goto(`${WEB}/app/messages?new=academic&student=${ANU}`);
  const choice = parent.getByLabel(L("To")).locator("option", { hasText: "Suresh Babu" }).first();
  await choice.waitFor({ state: "attached" });
  await parent.getByLabel(L("To")).selectOption(await choice.getAttribute("value"));
  await parent.getByLabel(L("Subject")).fill("Homework on Monday");
  await parent.getByLabel(L("Message")).fill("Anu was unwell. May she hand it in on Tuesday?");
  await button(parent, "Send").click();
  await parent.waitForURL(/messages\?id=/);
  ids.conversation = new URL(parent.url()).searchParams.get("id");
  await teacher.goto(`${WEB}/app/messages`);
  await teacher.getByRole("button", { name: /Homework on Monday/ }).click();
  await teacher.getByLabel(L("Your message")).fill("Yes, Tuesday is fine.");
  await button(teacher, "Send").click();
  await teacher.getByRole("listitem").filter({ hasText: "Yes, Tuesday is fine." }).waitFor();
  await shot(teacher, "m4-18-teacher-conversation");
  await parent.reload();
  await parent.getByText("Yes, Tuesday is fine.").waitFor();
  const thread = `/api/v1/conversations/${ids.conversation}`;
  for (const [who, p, expected] of [
    ["an unrelated teacher", outsider, 404],
    ["the student", student, 403],
    ["the accountant", accountant, 403],
  ]) {
    const r = await call(p, "GET", thread);
    assert(r.status === expected, `${who} and the conversation: ${r.status}`);
  }
  assert((await call(student, "GET", "/api/v1/conversations")).status === 403, "the student has messages");
  pass();

  // ── Reminders ──────────────────────────────────────────────────────────────
  step("Admin switches on SMS and a fee reminder three days before the due date");
  await admin.goto(`${WEB}/app/school/communication`);
  await admin.getByLabel(/^SMS/).first().check();
  await admin.getByLabel(L("Quiet from")).fill("00:00");
  await admin.getByLabel(L("Until")).fill("00:00");
  await button(admin, "Save").click();
  await admin
    .getByText("Saved.")
    .waitFor()
    .catch(() => undefined); // the form is redrawn when a channel changes
  await until(async () => (await get(admin, "/api/v1/communication/settings")).sms_enabled, "SMS to be switched on");
  const rule = admin.getByRole("group", { name: "An invoice is due soon" });
  await rule.getByRole("textbox").fill("3");
  await rule.getByLabel("An invoice is due soon: SMS").check();
  const ready = async () =>
    (await get(admin, "/api/v1/communication/settings")).rules.find(
      (r) => r.kind === "fee_upcoming" && r.enabled && r.channels.includes("sms"),
    );
  await rule.getByRole("checkbox", { name: "An invoice is due soon", exact: true }).click();
  await until(ready, "the reminder rule");
  assert((await ready()).offsets.join() === "3", "the reminder isn't three days before");
  await shot(admin, "m4-19-reminders");
  pass();

  step("The worker sends the reminder once, records its delivery and leaves every balance alone");
  const before = (await account(accountant, ANU)).summary.balance_minor;
  assert(seedCommand("day-start", A.school_id).done > 0, "the worker had nothing to do");
  seedCommand("day-start", A.school_id);
  const sent = (await get(admin, "/api/v1/communication/deliveries")).items;
  assert(sent.length === 1, `expected one message, for the one unpaid linked child, got ${sent.map((d) => `${d.kind}/${d.status}`)}`);
  assert(sent[0].status === "sent" && sent[0].provider === "development", `the reminder is ${sent[0].status} (${sent[0].reason})`);
  assert((await account(accountant, ANU)).summary.balance_minor === before, "a reminder changed the balance");
  const outbox = await (await fetch(`${API}/api/v1/dev/outbox/sms?phone=${encodeURIComponent(A.parent.phone)}`)).json();
  assert(outbox.length > 1, "the reminder isn't in the development outbox");
  assert(!/Anu|Dev Kumar|6,?800|10,?800/.test(JSON.stringify(outbox)), "a text message names a child or an amount");
  await admin.goto(`${WEB}/app/school/communication`);
  await admin.getByText("Delivery history", { exact: true }).first().click();
  await admin.getByText("test, not sent").first().waitFor();
  await shot(admin, "m4-20-delivery-history");
  await parent.goto(`${WEB}/app/notices`);
  await parent.getByRole("heading", { name: "Notifications", level: 1 }).waitFor();
  await shot(parent, "m4-21-notifications");
  pass();

  // ── Permissions and isolation ──────────────────────────────────────────────
  step("Teachers, students and parents can't read or do the office's finance work");
  const officeWork = [
    ["GET", office(ANU)],
    ["GET", "/api/v1/fees/invoices"],
    ["GET", "/api/v1/fees/payments"],
    ["GET", "/api/v1/fees/reports/outstanding"],
    ["GET", "/api/v1/fees/settings"],
    ["POST", "/api/v1/fees/payments", { student_id: ANU, amount_minor: 100, method: "cash", idempotency_key: "not-allowed-1" }],
    ["POST", "/api/v1/fees/invoices/generate", { issue: true }],
    ["POST", `/api/v1/fees/payments/${ids.online}/refunds`, { kind: "reversal", reason: "not allowed" }],
  ];
  for (const [who, p] of [
    ["teacher", teacher],
    ["student", student],
    ["parent", parent],
  ])
    for (const [method, path, body] of officeWork) {
      const r = await call(p, method, path, body);
      assert(r.status === 403, `${who}: ${method} ${path} answered ${r.status}`);
    }
  assert((await call(accountant, "GET", "/api/v1/fees/gateway")).status === 403, "the accountant sees the gateway");
  await student.goto(`${WEB}/app/fees`);
  await shot(student, "m4-22-student-fees");
  pass();

  step("School B's administrator and accountant can't reach anything of school A's");
  const other = await person();
  const books = await person();
  await signIn(other, seed.b.admin.email, seed.b.admin.totp);
  await signIn(books, seed.b.accountant.email, seed.b.accountant.totp);
  for (const path of [
    office(ANU),
    `/api/v1/fees/invoices/${ids[ANU]}`,
    `/api/v1/fees/payments/${ids.online}`,
    `/api/v1/fee-documents/receipts/${ids.receipt}/pdf`,
    `/api/v1/fee-documents/statements/${ANU}/pdf`,
  ])
    for (const p of [other, books]) {
      const r = await call(p, "GET", path);
      assert(r.status === 404, `school B and ${path}: ${r.status}`);
    }
  for (const path of [`/api/v1/announcements/${ids.announcement}`, thread, `/api/v1/communication-files/${ids.file}`])
    assert((await call(other, "GET", path)).status === 404, `school B reached ${path}`);
  assert((await get(books, "/api/v1/fees/invoices")).total === 0, "school B lists school A's invoices");
  const steal = { student_id: ANU, amount_minor: 100, method: "cash", idempotency_key: "cross-school-1" };
  assert((await call(books, "POST", "/api/v1/fees/payments", steal)).status === 404, "school B recorded a payment in school A");
  const anonymous = await (await browser.newContext()).request.get(`${WEB}/api/v1/fee-documents/receipts/${ids.receipt}/pdf`);
  assert(anonymous.status() === 401, `signed out: ${anonymous.status()}`);
  pass();

  // ── Quality ────────────────────────────────────────────────────────────────
  const screens = [
    [
      admin,
      [
        "/app/fees",
        "/app/fees/accounts",
        `/app/fees/accounts/${ANU}`,
        "/app/fees/invoices",
        `/app/fees/invoices/${ids[ANU]}`,
        "/app/fees/payments",
        `/app/fees/payments?id=${ids.online}`,
        "/app/fees/approvals",
        "/app/fees/daily-close",
        "/app/fees/plans",
        "/app/fees/reports",
        "/app/fees/settings",
        "/app/announcements?view=manage",
        "/app/messages",
        "/app/school/communication",
      ],
    ],
    [accountant, ["/app", "/app/fees", "/app/announcements"]],
    [teacher, ["/app/announcements", "/app/messages", `/app/messages?id=${ids.conversation}`]],
    [student, ["/app/fees", "/app/announcements"]],
    [
      parent,
      [
        "/app",
        `/app/fees?student=${ANU}`,
        `/app/fees/invoices/${ids[ANU]}`,
        "/app/announcements",
        "/app/messages?new=1",
        "/app/notices",
        "/app/account",
      ],
    ],
  ];
  const failures = async (p, path) => {
    const alerts = await p.getByText(/Couldn't load|Something went wrong/).count();
    return alerts ? [`${path} shows a load error`] : [];
  };

  step("Accessibility: no serious axe violations on the M4 screens of any role, light and dark");
  const axe = readFileSync(fileURLToPath(new URL("../../node_modules/axe-core/axe.min.js", import.meta.url)), "utf8");
  const problems = [];
  for (const [p, paths] of screens) {
    for (const path of paths) {
      await p.goto(`${WEB}${path}`);
      await p.waitForLoadState("networkidle");
      problems.push(...(await failures(p, path)));
      for (const theme of ["light", "dark"]) {
        await p.evaluate((t) => (document.documentElement.dataset.theme = t), theme);
        // Measure settled colours: on a slow machine a fade can outlast any fixed wait.
        await p.evaluate(async () => {
          const frame = () => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)));
          await frame();
          const fades = () => document.getAnimations().filter((x) => x instanceof CSSTransition);
          while (fades().length) {
            await Promise.allSettled(fades().map((x) => x.finished));
            await frame();
          }
        });
        await p.evaluate(axe);
        const found = await p.evaluate(() =>
          window.axe.run(document, { runOnly: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"] }).then((r) => {
            // A blank or broken page would trivially have no violations.
            if (r.passes.length < 10) return [`only ${r.passes.length} checks applied`];
            return r.violations
              .filter((v) => ["serious", "critical"].includes(v.impact))
              .map(
                (v) =>
                  `${v.id}: ${v.nodes
                    .slice(0, 3)
                    .map((n) => `${n.html.slice(0, 160)} ${n.any[0]?.message ?? ""}`)
                    .join(" | ")}`,
              );
          }),
        );
        problems.push(...found.map((f) => `${path} [${theme}] ${f}`));
      }
    }
  }
  assert(problems.length === 0, `\n${problems.join("\n")}`);
  pass();

  step("Small screens: no M4 page scrolls sideways at 360 px");
  const wide = [];
  for (const [p, paths] of screens) {
    await p.setViewportSize({ width: 360, height: 740 });
    for (const path of paths) {
      await p.goto(`${WEB}${path}`);
      await p.waitForLoadState("networkidle");
      const over = await p.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      if (over > 1) {
        const who = await p.evaluate(() =>
          [...document.querySelectorAll("main *, header *")]
            .filter((e) => e.getBoundingClientRect().right > document.documentElement.clientWidth + 1)
            .slice(0, 3)
            .map((e) => e.outerHTML.slice(0, 120)),
        );
        wide.push(`${path} by ${over}px: ${who.join(" | ")}`);
      }
    }
  }
  assert(wide.length === 0, `\n${wide.join("\n")}`);
  await parent.goto(`${WEB}/app/fees?student=${ANU}`);
  await parent.evaluate(() => (document.documentElement.dataset.theme = "dark"));
  await shot(parent, "m4-23-parent-fees-360-dark");
  await admin.goto(`${WEB}/app/fees/invoices`);
  await shot(admin, "m4-24-invoices-360");
  await admin.setViewportSize({ width: 1360, height: 900 });
  await admin.goto(`${WEB}/app/fees`);
  await admin.evaluate(() => (document.documentElement.dataset.theme = "dark"));
  await shot(admin, "m4-25-overview-dark");
  pass();

  step("No uncaught page errors in any browser");
  assert(errors.length === 0, errors.join("\n"));
  pass();
} catch (e) {
  console.error(`\n✗ ${results.at(-1)?.name}\n`, redact(e));
  for (const [i, ctx] of browser.contexts().entries())
    for (const p of ctx.pages()) await p.screenshot({ path: join(SHOTS, `failure-${i}.png`), fullPage: true }).catch(() => undefined);
  process.exitCode = 1;
} finally {
  await browser.close();
  console.log(`\n${results.filter((r) => r.ok).length}/${results.length} steps passed`);
  if (!retireAccounts([seed.a.admin.email, seed.b.admin.email])) process.exitCode = 1;
}
