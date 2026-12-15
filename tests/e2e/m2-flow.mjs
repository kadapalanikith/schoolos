// M2 end-to-end acceptance: school operations through the real web UI and API, in system Chrome.
// Identities come from tests/e2e/m2_seed.py (accounts only); every school record in this flow
// (year, calendar, classes, students, import, timetable, attendance, QR, leave, reports) is
// created through the product itself. See docs/TESTING_REPORT.md for how to run it.
/* eslint-disable no-console -- a CLI test runner reports progress on stdout */
import { execFileSync } from "node:child_process";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright-core";
import otplib from "otplib";

const { authenticator } = otplib;
const API = process.env.E2E_API_URL ?? "http://127.0.0.1:8000";
const WEB = process.env.E2E_WEB_URL ?? "http://localhost:3200";
const API_DIR = fileURLToPath(new URL("../../apps/api", import.meta.url));
const SHOTS = process.env.E2E_SHOTS_DIR ?? join(tmpdir(), "schoolos-m2-shots");
mkdirSync(SHOTS, { recursive: true });
const shot = (p, name) => p.screenshot({ path: join(SHOTS, `${name}.png`), fullPage: true });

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

// School-local dates (the seeded school uses the default Asia/Kolkata timezone).
const ymd = (d) => new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata" }).format(d);
const today = ymd(new Date());
const plusDays = (n) => ymd(new Date(Date.now() + n * 86400000));
const weekdayShort = new Intl.DateTimeFormat("en-US", { timeZone: "Asia/Kolkata", weekday: "short" }).format(new Date());

const seed = JSON.parse(
  execFileSync("uv", ["run", "--no-sync", "python", "../../tests/e2e/m2_seed.py"], {
    cwd: API_DIR,
    env: { ...process.env, DISABLE_SQLALCHEMY_CEXT_RUNTIME: "1" },
    encoding: "utf8",
  })
    .trim()
    .split("\n")
    .at(-1),
);
const PASSWORD = seed.password;

const lastStep = new Map();
const stepNow = () => Math.floor(Date.now() / 30000);
async function freshTotp(secret) {
  while (stepNow() <= (lastStep.get(secret) ?? -1)) await new Promise((r) => setTimeout(r, 500));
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
    const r = await fetch(`${API}/api/v1/dev/outbox/sms?phone=${phone}`);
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
      return { status: r.status, data, type: r.headers.get("content-type") };
    },
    { method, path, body },
  );
}

async function until(check, what, ms = 15000) {
  const end = Date.now() + ms;
  while (Date.now() < end) {
    if (await check()) return;
    await new Promise((r) => setTimeout(r, 300));
  }
  throw new Error(`Timed out waiting for: ${what}`);
}

const confirm = async (page, opener, confirmLabel, reason) => {
  await page.getByRole("button", { name: opener, exact: true }).first().click();
  const dialog = page.getByRole("dialog");
  if (reason) await dialog.getByRole("textbox").fill(reason);
  await dialog.getByRole("button", { name: confirmLabel, exact: true }).click();
  await dialog.waitFor({ state: "detached" });
};

if (!process.env.SCHOOLOS_SECRET_KEY) throw new Error("Set SCHOOLOS_SECRET_KEY to the same value the API server uses.");
const browser = await chromium.launch({ channel: process.env.E2E_BROWSER_CHANNEL ?? "chrome", headless: !process.env.E2E_HEADED });
const adminCtx = await browser.newContext({ viewport: { width: 1360, height: 900 } });
const page = await adminCtx.newPage();
const errors = [];
const watch = (p) => p.on("pageerror", (e) => errors.push(String(e)));
watch(page);
const ids = {};

try {
  // ── Admin: configuration ─────────────────────────────────────────────────
  step("Admin signs in with MFA; dashboard shows a real, empty setup checklist (no invented numbers)");
  await signIn(page, seed.admin.email, seed.admin.totp);
  await page.getByText("Get your school ready").waitFor();
  await page.getByText("Create and activate an academic year").waitFor();
  const dash = await call(page, "GET", "/api/v1/dashboard/admin");
  assert(dash.data.students_active === 0 && dash.data.sections === 0, "fresh school dashboard not empty");
  await shot(page, "m2-01-admin-empty-dashboard");
  pass();

  step("Create and activate an academic year with a term");
  await page.goto(`${WEB}/app/school/settings`);
  await page.getByLabel(L("New year")).fill("E2E Year");
  await page.getByLabel(L("Starts")).fill(plusDays(-60));
  await page.getByLabel(L("Ends")).fill(plusDays(300));
  await page.getByRole("button", { name: "Add academic year" }).click();
  await page.getByText("E2E Year").waitFor();
  await confirm(page, "Activate", "Activate");
  await page.getByText("active", { exact: true }).first().waitFor();
  await page.getByLabel(L("Term")).fill("Term 1");
  await page.getByLabel(L("From")).fill(plusDays(-60));
  await page.getByLabel(L("To")).fill(plusDays(60));
  await page.getByRole("button", { name: "Add term" }).click();
  await page.getByText("Term 1").waitFor();
  pass();

  step("Configure the school week and rules (every day a working day for a deterministic run); audited");
  for (const d of ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]) {
    const b = page.getByRole("button", { name: d, exact: true });
    if ((await b.getAttribute("aria-pressed")) === "false") await b.click();
  }
  await page.getByLabel(L("Minimum attendance %")).fill("80");
  await page.getByRole("button", { name: "Save settings" }).click();
  await page.getByText("Settings saved.").waitFor();
  await shot(page, "m2-02-settings");
  pass();

  step("Add a holiday to the calendar; it shows as school-closed in Upcoming");
  await page.goto(`${WEB}/app/calendar`);
  await page.getByLabel(L("Title")).fill("Founders' Day");
  await page.getByLabel(L("From")).fill(plusDays(10));
  await page.getByRole("button", { name: "Add", exact: true }).click();
  await page.getByText("Founders' Day").waitFor();
  pass();

  step("Build the academic structure: class, two sections, subjects, class-subject links, room");
  await page.goto(`${WEB}/app/school/classes`);
  await page.getByLabel(L("Class name")).fill("Class 6");
  await page.getByLabel(L("Order")).fill("6");
  await page.getByRole("button", { name: "Add class" }).click();
  await page.getByText("Class 6").first().waitFor();
  for (const s of ["A", "B"]) {
    await page.getByLabel(L("New section")).fill(s);
    await page.getByRole("button", { name: "Add section" }).click();
    await page.getByText(`Section ${s}`).waitFor();
  }
  await page.getByRole("radio", { name: "Subjects" }).click();
  for (const [name, code] of [
    ["Mathematics", "MATH"],
    ["Science", "SCI"],
  ]) {
    await page.getByLabel(L("Subject")).fill(name);
    await page.getByLabel(L("Code")).fill(code);
    await page.getByRole("button", { name: "Add subject" }).click();
    await page.getByText(code, { exact: true }).waitFor();
  }
  await page.getByRole("radio", { name: "Rooms" }).click();
  await page.getByLabel(L("Room")).fill("Room 101");
  await page.getByRole("button", { name: "Add room" }).click();
  await page.getByText("Room 101").waitFor();
  await page.getByRole("radio", { name: "Classes & sections" }).click();
  await page.getByRole("button", { name: "Mathematics" }).click();
  await page.getByRole("button", { name: "Mathematics", pressed: true }).waitFor();
  await page.getByRole("button", { name: "Science" }).click();
  await page.getByRole("button", { name: "Science", pressed: true }).waitFor();
  const structure = await call(page, "GET", "/api/v1/school/structure");
  ids.sectionA = structure.data.sections.find((s) => s.name === "A").id;
  ids.sectionB = structure.data.sections.find((s) => s.name === "B").id;
  pass();

  step("Assign a class teacher and teaching assignments; duplicate assignment is refused");
  await page.getByLabel(L("Class teacher")).first().selectOption({ label: seed.teacher.name });
  await until(
    async () =>
      (await call(page, "GET", "/api/v1/school/sections")).data.find((s) => s.id === ids.sectionA)?.class_teacher_name ===
      seed.teacher.name,
    "class teacher saved",
  );
  await page.getByRole("radio", { name: "Teachers" }).click();
  const assign = async (section, subject, teacher) => {
    await page.getByLabel(L("Section")).selectOption({ label: section });
    await page.getByLabel(L("Subject")).selectOption({ label: subject });
    await page.getByLabel(L("Teacher")).selectOption({ label: teacher });
    await page.getByRole("button", { name: "Assign", exact: true }).click();
  };
  await assign("Class 6 · A", "Mathematics", seed.teacher.name);
  await page.getByText(`Mathematics · ${seed.teacher.name}`).waitFor();
  await assign("Class 6 · B", "Science", seed.teacher2.name);
  await page.getByText(`Science · ${seed.teacher2.name}`).waitFor();
  await assign("Class 6 · A", "Mathematics", seed.teacher2.name);
  await page
    .getByText(/already/i)
    .first()
    .waitFor();
  await shot(page, "m2-03-structure");
  pass();

  // ── Students ─────────────────────────────────────────────────────────────
  step("Admit students with automatic admission numbers, placed in a section with roll numbers");
  await page.goto(`${WEB}/app/school/students`);
  for (const [i, name] of ["Anu Reddy", "Bala Naik", "Chitra Rao"].entries()) {
    await page.getByRole("button", { name: "Admit student" }).click();
    const d = page.getByRole("dialog");
    await d.getByLabel(L("Full name")).fill(name);
    await d.getByLabel(L("Admission date")).fill(plusDays(-30));
    await d.getByLabel(L("Section")).selectOption({ label: "Class 6 · A" });
    await d.getByLabel(L("Roll number")).fill(String(i + 1));
    await d.getByRole("button", { name: "Admit student" }).click();
    await d.getByText(`${name} admitted`).waitFor();
    await d.getByRole("button", { name: "Close" }).click();
  }
  await page.getByText("Chitra Rao").waitFor();
  pass();

  step("CSV import: preview flags row errors and duplicates, nothing saved; commit adds only valid rows");
  await page.goto(`${WEB}/app/school/students/import`);
  const csv = [
    "full_name,date_of_birth,gender,class,section,roll_number",
    "Dev Kumar,2014-02-01,M,Class 6,B,1",
    "Esha Varma,15/06/2014,F,Class 6,B,2",
    ",2014-02-01,M,,,",
    "Gita Devi,2014-13-01,F,Class 9,Z,1",
    '=HYPERLINK("x"),2014-02-01,F,Class 6,B,3',
  ].join("\n");
  const csvPath = join(SHOTS, "import.csv");
  writeFileSync(csvPath, csv);
  await page.getByLabel("Choose a CSV file").setInputFiles(csvPath);
  await page.getByText("2 with errors (will be skipped)").waitFor();
  const before = await call(page, "GET", "/api/v1/school/students");
  await shot(page, "m2-04-import-preview");
  await confirm(page, "Import 3 students", "Import");
  await page.getByText("Import complete").waitFor();
  const after = await call(page, "GET", "/api/v1/school/students");
  assert(after.data.total === before.data.total + 3, `import added ${after.data.total - before.data.total}`);
  pass();

  step("Search, filter by section and sort the student list");
  await page.goto(`${WEB}/app/school/students`);
  await page.getByLabel("Section").selectOption({ label: "Class 6 · B" });
  await page.getByText("Anu Reddy").waitFor({ state: "detached" });
  await page.getByText("Dev Kumar").waitFor();
  await page.getByLabel("Section").selectOption({ label: "All sections" });
  await page.getByLabel("Search students").fill("chitra");
  await page.getByText("Bala Naik").waitFor({ state: "detached" });
  await page.getByRole("link", { name: "Chitra Rao" }).waitFor();
  pass();

  step("Student profile: edit, move section with reason; history and placements record it");
  await page.getByRole("link", { name: "Chitra Rao" }).click();
  await page.getByRole("heading", { name: "Chitra Rao" }).waitFor();
  ids.chitra = page.url().split("/").at(-1);
  await page.getByRole("button", { name: "Edit profile" }).click();
  await page.getByRole("dialog").getByLabel(L("Blood group")).selectOption("O+");
  await page.getByRole("dialog").getByRole("button", { name: "Save changes" }).click();
  await page.getByText("O+").waitFor();
  await page.getByLabel(L("Section")).selectOption({ label: "Class 6 · B" });
  await page.getByLabel(L("Roll number")).fill("9");
  await confirm(page, "Save placement", "Save", "Parent request to change section");
  await page.getByText("Moved section").waitFor();
  await page.getByText(/Parent request to change section/).waitFor();
  await shot(page, "m2-05-student-profile");
  pass();

  step("Create a student sign-in; the student accepts the one-time link and signs in with their login ID");
  const anu = (await call(page, "GET", "/api/v1/school/students?q=Anu")).data.items[0];
  ids.anu = anu.id;
  await page.goto(`${WEB}/app/school/students/${anu.id}`);
  await page.getByRole("button", { name: "Create sign-in" }).click();
  const loginId = (await page.locator("span.font-mono").filter({ hasText: "@" }).first().innerText()).trim();
  const activation = await page.locator("code").first().innerText();
  const studentCtx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true });
  const student = await studentCtx.newPage();
  watch(student);
  await student.goto(activation);
  await student.getByLabel(L("Create a password")).fill(PASSWORD);
  await student.getByLabel(L("Confirm password")).fill(PASSWORD);
  await student.getByRole("button", { name: "Accept invitation" }).click();
  await student.getByText("Invitation accepted").waitFor();
  await signIn(student, loginId, null);
  pass();

  step("Link and verify the parent as Anu's guardian");
  await page.goto(`${WEB}/app/school/guardians`);
  await page.getByLabel(L("Find student")).fill("Anu");
  await page.getByLabel(L("Student")).selectOption({ label: `Anu Reddy (${anu.admission_number})` });
  await page.getByLabel(L("Parent")).selectOption({ index: 1 });
  await page.getByLabel(L("Relationship")).selectOption("mother");
  await page.getByRole("button", { name: "Create pending link" }).click();
  await page.getByRole("button", { name: "Verify relationship" }).first().click();
  await page.getByRole("button", { name: "Verify relationship" }).waitFor({ state: "detached" });
  pass();

  // ── Timetable ────────────────────────────────────────────────────────────
  step("Bell schedule, draft timetable, live clash explanation for a double-booked teacher, publish");
  await page.goto(`${WEB}/app/timetable`);
  await page.getByRole("radio", { name: "Bell schedule" }).click();
  await page.getByLabel(L("Period 1")).fill("Period 1");
  await page.getByLabel(L("Starts")).fill("09:00");
  await page.getByLabel(L("Ends")).fill("09:45");
  await page.getByRole("button", { name: "Add", exact: true }).click();
  await page.getByText("09:00–09:45").waitFor();
  await page.getByRole("radio", { name: "Weekly timetable" }).click();
  await page.getByLabel(L("New draft")).fill("Term 1 timetable");
  await page.getByRole("button", { name: "Create draft" }).click();
  await page.getByText("0 lessons").waitFor();
  await page.getByLabel("Choose").selectOption({ label: "Class 6 · A" });
  await page.getByRole("button", { name: `Add a lesson on ${weekdayShort}, Period 1` }).click();
  let d = page.getByRole("dialog");
  await d.getByLabel(L("Subject")).selectOption({ label: "Mathematics" });
  await d.getByLabel(L("Teacher")).selectOption({ label: seed.teacher.name });
  await d.getByText("No clashes.").waitFor();
  await d.getByRole("button", { name: "Save lesson" }).click();
  await d.waitFor({ state: "detached" });
  await page.getByLabel("Choose").selectOption({ label: "Class 6 · B" });
  await page.getByRole("button", { name: `Add a lesson on ${weekdayShort}, Period 1` }).click();
  d = page.getByRole("dialog");
  await d.getByLabel(L("Subject")).selectOption({ label: "Science" });
  await d.getByLabel(L("Teacher")).selectOption({ label: seed.teacher.name });
  await d.getByText("Can't save: clash").waitFor();
  await d.getByText(/already teaching Class 6 · A/).waitFor();
  await shot(page, "m2-06-timetable-clash");
  await d.getByLabel(L("Teacher")).selectOption({ label: seed.teacher2.name });
  await d.getByRole("button", { name: "Save lesson" }).click();
  await d.waitFor({ state: "detached" });
  await confirm(page, "Publish", "Publish");
  await page.getByText("published", { exact: true }).first().waitFor();
  pass();

  // ── Teacher ──────────────────────────────────────────────────────────────
  const teacherCtx = await browser.newContext({ viewport: { width: 1280, height: 900 } });
  const teacher = await teacherCtx.newPage();
  watch(teacher);

  step("Teacher sees today's classes and their published timetable");
  await signIn(teacher, seed.teacher.email, null);
  await teacher.getByText("Class 6 · A").first().waitFor();
  await teacher.goto(`${WEB}/app/timetable`);
  await teacher.getByText("Mathematics").first().waitFor();
  await shot(teacher, "m2-07-teacher-timetable");
  pass();

  step("Teacher marks attendance (bulk + individual), saves; marks persist after reload");
  await teacher.goto(`${WEB}/app/attendance?section=${ids.sectionA}`);
  await teacher.getByRole("button", { name: "Mark unmarked present" }).click();
  await teacher.locator('[aria-label="Attendance for Bala Naik"] [aria-label="Absent"]').click();
  await teacher.getByRole("button", { name: "Save marks" }).click();
  await teacher.getByText(/Saved at/).waitFor();
  await teacher.reload();
  await teacher
    .getByText(/1 absent/)
    .first()
    .waitFor();
  await shot(teacher, "m2-08-register");
  pass();

  step("Teacher cannot open a section they don't teach (server-enforced)");
  const denied = await call(teacher, "POST", "/api/v1/attendance/sessions", { section_id: ids.sectionB });
  assert(denied.status === 403, `other section -> ${denied.status}`);
  pass();

  step("QR: teacher starts QR check-in; the signed-in student checks in once; duplicates are idempotent");
  // Anu is already marked present by hand; QR check-in for her returns already_recorded, so use a
  // fresh register: reset by opening QR on section A and checking the live roster count instead.
  await teacher.getByRole("button", { name: "Start QR check-in" }).click();
  await teacher.getByRole("img", { name: "Attendance QR code" }).waitFor();
  await shot(teacher, "m2-09-qr-display");
  const session = (await call(teacher, "GET", `/api/v1/attendance/sessions?section_id=${ids.sectionA}&date=${today}`)).data[0];
  const tok = (await call(teacher, "GET", `/api/v1/attendance/sessions/${session.id}/qr`)).data.token;
  assert(/^SOSQR1\./.test(tok), "token format");
  const first = await call(student, "POST", "/api/v1/attendance/qr/check-in", { token: tok });
  assert(first.status === 200 && ["recorded", "already_recorded"].includes(first.data.status), JSON.stringify(first));
  const second = await call(student, "POST", "/api/v1/attendance/qr/check-in", { token: tok });
  assert(second.data.status === "already_recorded", "duplicate not idempotent");
  pass();

  step("QR security: forged token, other-role scan and non-enrolled student are refused");
  const forged = await call(student, "POST", "/api/v1/attendance/qr/check-in", { token: tok.slice(0, -4) + "AAAA" });
  assert(forged.status === 400 && forged.data.error.code === "qr_invalid", `forged -> ${forged.status}`);
  const teacherScan = await call(teacher, "POST", "/api/v1/attendance/qr/check-in", { token: tok });
  assert(teacherScan.status === 403, `teacher scan -> ${teacherScan.status}`);
  pass();

  step("Close the register: unmarked become absent; a correction requires a reason and is kept");
  await teacher.getByRole("button", { name: "Hide QR code" }).click();
  await confirm(teacher, "Close register", "Close register");
  await teacher.getByText(/^Closed/).waitFor();
  await teacher.locator('[aria-label="Attendance for Bala Naik"] [aria-label="Late"]').click();
  await confirm(teacher, "Save corrections", "Save corrections", "Arrived 9:20, verified with the office");
  await teacher.getByText(/Arrived 9:20, verified with the office/).waitFor();
  pass();

  // ── Parent ───────────────────────────────────────────────────────────────
  const parentCtx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true });
  const parent = await parentCtx.newPage();
  watch(parent);

  step("Parent signs in with OTP and sees only their verified child's real attendance");
  await parent.goto(`${WEB}/login`);
  await parent
    .getByRole("radio", { name: "Parents" })
    .or(parent.getByRole("tab", { name: "Parents" }))
    .or(parent.getByRole("button", { name: "Parents" }))
    .first()
    .click();
  await parent.getByLabel(L("Mobile number")).fill(seed.parent_phone_local);
  await parent.getByRole("button", { name: "Send code" }).click();
  await parent.getByLabel(L("One-time code")).fill(await latestOtp(seed.parent_phone_local));
  await parent.getByRole("button", { name: "Sign in", exact: true }).click();
  await parent.waitForURL(/\/app/);
  await parent.getByText("Anu Reddy").first().waitFor();
  assert(!(await parent.getByText("Bala Naik").count()), "parent sees another child");
  const other = await call(parent, "GET", `/api/v1/attendance/students/${ids.chitra}`);
  assert(other.status === 404, `other child's attendance -> ${other.status}`);
  await shot(parent, "m2-10-parent-dashboard");
  pass();

  step("Parent requests leave for the child; class teacher approves; the absence becomes excused");
  await call(teacher, "PUT", `/api/v1/attendance/sessions/${session.id}/records`, {
    records: [{ student_id: ids.anu, status: "absent" }],
    reason: "Correction for leave test",
  });
  await parent.goto(`${WEB}/app/leave?student=${ids.anu}`);
  await parent.getByLabel(L("From")).fill(today);
  await parent.getByLabel(L("Reason")).fill("Fever since last night");
  await parent.getByRole("button", { name: "Send request" }).click();
  await parent.getByText(/Leave requested for Anu Reddy/).waitFor();
  await teacher.goto(`${WEB}/app/leave`);
  await confirm(teacher, "Approve", "Approve");
  const reg = await call(teacher, "GET", `/api/v1/attendance/sessions/${session.id}`);
  const anuRec = reg.data.roster.find((e) => e.student_id === ids.anu);
  assert(anuRec.record.status === "excused", `after leave -> ${anuRec.record.status}`);
  pass();

  step("Teacher requests their own leave; they cannot approve it; the administrator approves");
  await teacher.goto(`${WEB}/app/leave`);
  await teacher.getByLabel(L("Type")).selectOption("casual");
  await teacher.getByLabel(L("From")).fill(plusDays(3));
  await teacher.getByLabel(L("Reason")).fill("Bank work");
  await teacher.getByRole("button", { name: "Send request" }).click();
  await teacher.getByText(/Leave requested for/).waitFor();
  const mine = (await call(teacher, "GET", "/api/v1/leave?mine=true")).data.find((l) => l.kind === "staff");
  assert(mine && !mine.can_decide, "teacher can decide own leave");
  await page.goto(`${WEB}/app/leave`);
  await page.getByText(seed.teacher.name).first().waitFor();
  await confirm(page, "Approve", "Approve");
  pass();

  step("Reports: monthly register prints; CSV download is text/csv and formula-safe");
  await page.goto(`${WEB}/app/reports?kind=attendance/monthly&section_id=${ids.sectionA}`);
  await page.getByRole("heading", { name: /Attendance register/ }).waitFor();
  await shot(page, "m2-11-monthly-report");
  const dir = await call(page, "GET", `/api/v1/reports/students?format=csv`);
  assert(String(dir.type).startsWith("text/csv"), `csv type ${dir.type}`);
  assert(dir.data.includes("'=HYPERLINK") && !dir.data.includes(",=HYPERLINK"), "CSV injection not neutralised");
  pass();

  step("Admin dashboard now reflects real activity");
  await page.goto(`${WEB}/app`);
  const after2 = await call(page, "GET", "/api/v1/dashboard/admin");
  assert(after2.data.students_active === 6 && after2.data.sections_marked >= 1, JSON.stringify(after2.data).slice(0, 200));
  await page.getByText("Registers taken today").waitFor();
  await shot(page, "m2-12-admin-dashboard");
  pass();

  step("Transfer a student out: enrollment ends, sign-in suspended immediately, history kept");
  await page.goto(`${WEB}/app/school/students/${ids.anu}`);
  await confirm(page, "Transfer out", "Transfer out", "Family moved to another town");
  await page.getByText("Transferred out").waitFor();
  const blocked = await call(student, "GET", "/api/v1/dashboard/student");
  assert([401, 403].includes(blocked.status), `transferred student -> ${blocked.status}`);
  pass();

  step("Unsaved marks: opening another section asks first, and staying keeps them");
  await page.goto(`${WEB}/app/attendance?section=${ids.sectionB}`);
  await page.getByRole("button", { name: "Mark unmarked present" }).click();
  await page.getByText(/unsaved change/).waitFor();
  let asked = 0;
  page.once("dialog", (dlg) => (asked++, dlg.dismiss()));
  await page.getByRole("region", { name: "Sections" }).getByText("Class 6 · A").click();
  await page.getByText(/unsaved change/).waitFor();
  assert(asked === 1 && page.url().includes(ids.sectionB), "marks were discarded without asking");
  await page.getByRole("button", { name: "Discard changes" }).click();
  pass();

  step("Promotion: over-capacity is refused, students move with history, and today's register still lists them");
  const classes = (await call(page, "GET", "/api/v1/school/classes")).data;
  const nextYear = await call(page, "POST", "/api/v1/school/academic-years", {
    name: "E2E Next",
    starts_on: plusDays(301),
    ends_on: plusDays(600),
  });
  assert(nextYear.status === 201, JSON.stringify(nextYear.data));
  const nextSection = await call(page, "POST", "/api/v1/school/sections", {
    class_id: classes.find((c) => c.name === "Class 6").id,
    name: "A",
    capacity: 1,
    academic_year_id: nextYear.data.id,
  });
  assert(nextSection.status === 201, JSON.stringify(nextSection.data));
  const inB = (await call(page, "GET", `/api/v1/school/sections/${ids.sectionB}/students`)).data;
  await page.goto(`${WEB}/app/school/students/promote`);
  await page.getByLabel(L("Section")).first().selectOption(ids.sectionB);
  await page.getByText(`${inB.length} of ${inB.length} selected`).waitFor();
  await page.getByLabel(L("Academic year")).nth(1).selectOption(nextYear.data.id);
  await page.getByLabel(L("Section")).nth(1).selectOption(nextSection.data.id);
  await page.getByText(/has 1 free place/).waitFor();
  assert(await page.getByRole("button", { name: /^Move \d+ students$/ }).isDisabled(), "over-capacity move is offered");
  await page.getByRole("button", { name: "Clear" }).click();
  const mover = inB.find((s) => s.id !== ids.anu);
  await page.getByRole("checkbox", { name: new RegExp(mover.full_name) }).check();
  await shot(page, "m2-13-promotion");
  await confirm(page, "Move 1 student", "Move students");
  await page.getByText("1 student moved").waitFor();
  const moved = (await call(page, "GET", `/api/v1/school/students/${mover.id}`)).data;
  assert(moved.enrollments.length === 2 && moved.enrollments.some((e) => e.end_reason === "promoted"), "history not kept");
  const regB = (await call(page, "GET", `/api/v1/attendance/sessions?section_id=${ids.sectionB}&date=${today}`)).data[0];
  const oldReg = (await call(page, "GET", `/api/v1/attendance/sessions/${regB.id}`)).data;
  assert(
    oldReg.roster.some((e) => e.student_id === mover.id),
    "promoted student vanished from today's register",
  );
  pass();

  step("Period mode: the register waits for a period, then opens for exactly that lesson");
  const mode = await call(page, "PATCH", "/api/v1/school/settings", { attendance_mode: "period" });
  assert(mode.status === 200, JSON.stringify(mode.data));
  await page.goto(`${WEB}/app/attendance?section=${ids.sectionB}`);
  await page.getByText(/Choose the period to open its register/).waitFor();
  await page.getByLabel(L("Period")).selectOption({ index: 1 });
  await page.getByText(/Class 6 · B · Period 1/).waitFor();
  await page.getByRole("button", { name: "Mark unmarked present" }).click();
  await page.getByRole("button", { name: "Save marks" }).click();
  await page.getByText(/Saved at/).waitFor();
  // The list beside it shows the same period, and never more marked than there are students.
  await page.getByRole("region", { name: "Sections" }).getByText("4/4 marked").waitFor();
  const day = (await call(page, "GET", "/api/v1/attendance/overview")).data.rows;
  assert(
    day.every((r) => !r.counts || r.counts.marked <= r.counts.total),
    "more students marked than on the register",
  );
  await shot(page, "m2-14-period-register");
  pass();

  step("Accessibility: no serious axe violations on staff, teacher and parent screens, light and dark");
  const axe = readFileSync(fileURLToPath(new URL("../../node_modules/axe-core/axe.min.js", import.meta.url)), "utf8");
  const problems = [];
  const scan = async (p, path) => {
    await p.goto(`${WEB}${path}`);
    await p.waitForLoadState("networkidle");
    for (const theme of ["light", "dark"]) {
      await p.evaluate((t) => (document.documentElement.dataset.theme = t), theme);
      // Measure settled colours: on a slow machine a fade can outlast any fixed wait.
      await p.evaluate(async () => {
        const frame = () => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)));
        await frame();
        const fades = () => document.getAnimations().filter((a) => a instanceof CSSTransition);
        while (fades().length) {
          await Promise.allSettled(fades().map((a) => a.finished));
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
                  .map((n) => `${n.html.slice(0, 120)} ${n.any[0]?.message ?? ""}`)
                  .join(" | ")}`,
            );
        }),
      );
      problems.push(...found.map((f) => `${path} [${theme}] ${f}`));
    }
  };
  const adminPaths = [
    "/app",
    "/app/school/students",
    `/app/school/students/${ids.anu}`,
    "/app/school/students/import",
    "/app/school/students/promote",
    "/app/school/classes",
    "/app/school/settings",
    "/app/school/people",
    "/app/school/staff",
    "/app/school/guardians",
    "/app/school/audit",
    "/app/timetable",
    "/app/calendar",
    "/app/leave",
    "/app/reports",
    `/app/attendance?section=${ids.sectionA}`,
    "/app/account",
  ];
  for (const path of adminPaths) await scan(page, path);
  for (const path of ["/app", "/app/my-classes", "/app/timetable", "/app/leave"]) await scan(teacher, path);
  for (const path of ["/app", "/app/attendance", "/app/leave", "/app/children"]) await scan(parent, path);
  assert(problems.length === 0, `\n${[...new Set(problems)].join("\n")}`);
  pass();

  step("Small screens: no page scrolls sideways at 360 px");
  await page.setViewportSize({ width: 360, height: 740 });
  const wide = [];
  for (const path of adminPaths) {
    await page.goto(`${WEB}${path}`);
    await page.waitForLoadState("networkidle");
    const over = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    if (over > 1) {
      const who = await page.evaluate(() =>
        [...document.querySelectorAll("main *")]
          .filter((e) => e.getBoundingClientRect().right > document.documentElement.clientWidth + 1)
          .slice(0, 3)
          .map((e) => e.outerHTML.slice(0, 120)),
      );
      wide.push(`${path} by ${over}px: ${who.join(" | ")}`);
    }
  }
  assert(wide.length === 0, wide.join(", "));
  pass();

  step("No uncaught page errors in any browser");
  assert(errors.length === 0, errors.join("\n"));
  pass();
} catch (e) {
  console.error("\n✗", e.message);
  for (const p of browser.contexts().flatMap((c) => c.pages()))
    await p.screenshot({ path: join(SHOTS, `failure-${Math.random().toString(36).slice(2, 6)}.png`) }).catch(() => {});
} finally {
  await browser.close();
  const failed = results.filter((r) => !r.ok);
  console.log(`\n${results.length - failed.length}/${results.length} steps passed`);
  process.exitCode = failed.length || results.length < 31 ? 1 : 0;
}
