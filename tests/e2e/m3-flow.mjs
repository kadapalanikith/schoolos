// M3 end-to-end acceptance: the complete academic experience through the real web UI and API.
// People, classes and guardians come from tests/e2e/m3_seed.py (synthetic); every exam, mark,
// result, assignment and report card is created through the product itself.
// See docs/TESTING_REPORT.md for how to run it.
/* eslint-disable no-console -- a CLI test runner reports progress on stdout */
import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { mkdirSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright-core";
import otplib from "otplib";

const { authenticator } = otplib;
const API = process.env.E2E_API_URL ?? "http://127.0.0.1:8000";
const WEB = process.env.E2E_WEB_URL ?? "http://localhost:3200";
const API_DIR = fileURLToPath(new URL("../../apps/api", import.meta.url));
const SHOTS = process.env.E2E_SHOTS_DIR ?? join(tmpdir(), "schoolos-m3-shots");
mkdirSync(SHOTS, { recursive: true });
const shot = async (p, name) => {
  await p.waitForLoadState("networkidle");
  await p.screenshot({ path: join(SHOTS, `${name}.png`), fullPage: true });
};
const python = (...args) =>
  execFileSync("uv", ["run", "--no-sync", "python", ...args], {
    cwd: API_DIR,
    env: { ...process.env, DISABLE_SQLALCHEMY_CEXT_RUNTIME: "1" },
    encoding: "utf8",
  });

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

if (!process.env.SCHOOLOS_SECRET_KEY) throw new Error("Set SCHOOLOS_SECRET_KEY to the same value the API server uses.");
const seed = JSON.parse(python("../../tests/e2e/m3_seed.py").trim().split("\n").at(-1));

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
  await page.getByLabel(L("Password")).fill(seed.password);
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
const sha = (b) => createHash("sha256").update(b).digest("hex");

const browser = await chromium.launch({ channel: process.env.E2E_BROWSER_CHANNEL ?? "chrome", headless: !process.env.E2E_HEADED });
const errors = [];
async function person(viewport = { width: 1360, height: 900 }) {
  const ctx = await browser.newContext({ viewport, timezoneId: "Asia/Kolkata" });
  const p = await ctx.newPage();
  p.on("pageerror", (e) => errors.push(String(e)));
  return p;
}
const A = seed.a;
const ids = {};
const SECTION = "Class 6 · A";

try {
  step("Everyone signs in: administrator, two teachers, student, parent, and an unrelated teacher");
  const admin = await person();
  const teacher = await person();
  const teacher2 = await person();
  const outsider = await person();
  const student = await person();
  const parent = await person();
  await signIn(admin, A.admin.email, A.admin.totp);
  await signIn(teacher, A.teacher.email);
  await signIn(teacher2, A.teacher2.email);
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

  // ── The school's own rules ─────────────────────────────────────────────────
  step("Admin sets the school's own grades, exam type and report card details (nothing is preset)");
  await admin.goto(`${WEB}/app/school/academic-settings`);
  await admin.getByText("No grades yet").waitFor();
  await button(admin, "Add a scheme").click();
  await admin.getByLabel(L("Name")).fill("Middle school");
  const bands = [
    ["A", "75", "Very good", "yes"],
    ["B", "50", "Good", "yes"],
    ["C", "35", "Fair", "yes"],
    ["D", "0", "Needs support", "no"],
  ];
  for (let i = 2; i < bands.length; i++) await button(admin, "Add a grade").click();
  for (const [i, [label, min, text, counts]] of bands.entries()) {
    await admin.getByLabel(L("Grade")).nth(i).fill(label);
    await admin.getByLabel(L("From %")).nth(i).fill(min);
    await admin.getByLabel(L("Meaning (optional)")).nth(i).fill(text);
    await admin.getByLabel(L("Counts as")).nth(i).selectOption(counts);
  }
  await button(admin, "Save scheme").click();
  await admin.getByText("to below 75%").waitFor();
  await admin.getByLabel(L("New exam type")).fill("Unit test");
  await button(admin, "Add").click();
  await admin.getByRole("button", { name: "Stop using: Unit test" }).waitFor();
  await admin.getByLabel(L("Signed by")).fill("Dr. Meena Iyer");
  await admin.getByLabel(L("Their title")).fill("Principal");
  await button(admin, "Save settings").click();
  await admin.getByText("Saved.").waitFor();
  await shot(admin, "m3-01-grading-setup");
  pass();

  // ── Examination ────────────────────────────────────────────────────────────
  step("Admin creates an exam, adds papers and schedules subjects and dates; a clash is refused");
  await admin.goto(`${WEB}/app/exams`);
  await admin.getByLabel(L("Name")).fill("Unit test 1");
  await admin.getByLabel(L("First day")).fill(today);
  await admin.getByLabel(L("Last day")).fill(plusDays(5));
  await admin.getByLabel(L("Instructions for students")).fill("Bring your own pen. Reach the hall ten minutes early.");
  await admin.locator("form").getByRole("button").last().click();
  await admin.waitForURL(/\/app\/exams\/[0-9a-f-]{36}/);
  ids.exam = admin.url().split("/").at(-1);
  await admin.getByLabel(L("Maximum marks")).fill("50");
  await admin.getByLabel(L("Pass mark")).fill("17.5");
  await admin.getByLabel("Class 6 · B").uncheck();
  await button(admin, "Add 2 papers").click();
  const slot = async (subject, from, to) => {
    await admin.getByLabel(`Date, ${SECTION} ${subject}`).fill(today);
    await admin.getByLabel(`Starts, ${SECTION} ${subject}`).fill(from);
    await admin.getByLabel(`Ends, ${SECTION} ${subject}`).fill(to);
  };
  await slot("Mathematics", "09:00", "10:00");
  await slot("Science", "09:30", "10:30");
  await button(admin, "Save timetable").click();
  await admin.getByRole("main").getByRole("alert").first().waitFor();
  assert(
    (await get(admin, `/api/v1/exams/${ids.exam}`)).papers.every((p) => !p.sittings[0].held_on),
    "a clashing timetable was saved",
  );
  await shot(admin, "m3-02-exam-clash");
  await slot("Science", "11:00", "12:00");
  await button(admin, "Save timetable").click();
  await admin.getByText("not saved yet").waitFor({ state: "detached" });
  const draft = await get(admin, `/api/v1/exams/${ids.exam}`);
  for (const p of draft.papers) ids[p.subject_name] = p.sittings[0].id;
  pass();

  step("A draft exam is confidential: teachers, students and parents can't see it");
  for (const [who, p] of [
    ["teacher", teacher],
    ["student", student],
  ]) {
    assert((await get(p, "/api/v1/me/exams")).length === 0, `${who} sees a draft exam`);
    assert((await call(p, "GET", `/api/v1/exams/${ids.exam}`)).status === 403, `${who} opened the draft`);
  }
  assert((await get(parent, `/api/v1/me/children/${A.student_id}/exams`)).length === 0, "parent sees a draft exam");
  assert((await call(teacher, "GET", `/api/v1/marks/registers/${ids.Mathematics}`)).status === 404, "draft register visible");
  pass();

  step("Admin publishes the timetable; student, parent and teacher see it, and notices arrive from the worker");
  await button(admin, "Publish timetable").click();
  await admin.getByRole("heading", { name: "Results" }).waitFor();
  await shot(admin, "m3-03-exam-published");
  python("-m", "app.cli", "run-worker", "--once");
  await student.goto(`${WEB}/app/exams`);
  await student.getByText("Unit test 1").first().waitFor();
  await student.getByText("Mathematics").first().waitFor();
  await shot(student, "m3-04-student-exams");
  await parent.goto(`${WEB}/app/exams`);
  await parent.getByText("Unit test 1").first().waitFor();
  await teacher.goto(`${WEB}/app/exams`);
  await teacher.getByText("Unit test 1").first().waitFor();
  await student.goto(`${WEB}/app/notices`);
  await student.getByRole("link", { name: /^Notices, \d+ unread$/ }).waitFor();
  await student.getByText("New", { exact: true }).first().waitFor();
  await shot(student, "m3-05-notices");
  await button(student, "Mark all as read").click();
  await student.getByRole("link", { name: "Notices", exact: true }).first().waitFor();
  pass();

  // ── Marks ──────────────────────────────────────────────────────────────────
  step("Teacher enters a whole class's marks; marks above the maximum are refused by the page and the API");
  await teacher.goto(`${WEB}/app/marks`);
  await teacher.locator(`a[href="/app/marks/${ids.Mathematics}"]`).first().click();
  await teacher.getByLabel("Marks, Anu Reddy").fill("55");
  await teacher.getByText("The maximum is 50.").waitFor();
  assert(await button(teacher, "Save 1 entry").isDisabled(), "invalid marks could be saved");
  const bad = await call(teacher, "PUT", `/api/v1/marks/registers/${ids.Mathematics}`, {
    entries: [{ student_id: A.student_id, status: "scored", marks: 55, revision: 0 }],
  });
  assert(bad.status === 422, `API accepted 55/50: ${bad.status}`);
  const negative = await call(teacher, "PUT", `/api/v1/marks/registers/${ids.Mathematics}`, {
    entries: [{ student_id: A.student_id, status: "scored", marks: -1, revision: 0 }],
  });
  assert(negative.status === 422, "API accepted negative marks");
  await shot(teacher, "m3-06-invalid-marks");
  await teacher.getByLabel("Marks, Anu Reddy").fill("45");
  await teacher.getByLabel("Marks, Bala Naik").fill("20");
  await teacher.getByLabel("Remark, Bala Naik").fill("Revise fractions");
  await teacher.getByLabel("Marks, Chitra Rao").fill("10");
  await button(teacher, "Save 3 entries").click();
  await teacher.getByText("Saved.").waitFor();
  await shot(teacher, "m3-07-marks-register");
  await confirm(teacher, "Submit for approval", "Submit marks");
  await teacher.getByText("These marks have been submitted.").waitFor();
  pass();

  step("Only the subject's own teacher can enter marks; submitted marks can't be changed");
  const tamper = { entries: [{ student_id: A.student_id, status: "scored", marks: 50, revision: 1 }] };
  assert((await call(teacher, "PUT", `/api/v1/marks/registers/${ids.Mathematics}`, tamper)).status === 409, "submitted marks were changed");
  for (const [who, p] of [
    ["another subject's teacher", teacher2],
    ["an unrelated teacher", outsider],
    ["the student", student],
    ["the administrator", admin],
  ]) {
    const r = await call(p, "PUT", `/api/v1/marks/registers/${ids.Mathematics}`, tamper);
    assert([403, 404, 409].includes(r.status), `${who} changed marks: ${r.status}`);
  }
  await teacher2.goto(`${WEB}/app/marks/${ids.Science}`);
  await teacher2.getByLabel("Marks, Anu Reddy").fill("30");
  await teacher2.getByLabel("Attendance, Bala Naik").selectOption("absent");
  await teacher2.getByLabel("Marks, Chitra Rao").fill("25");
  await button(teacher2, "Save 3 entries").click();
  await teacher2.getByText("Saved.").waitFor();
  await confirm(teacher2, "Submit for approval", "Submit marks");
  pass();

  step("Unpublished results are invisible to the student and parent");
  const sawNothing = async () => {
    assert((await get(student, "/api/v1/me/results")).length === 0, "student sees unpublished results");
    assert((await get(parent, `/api/v1/me/children/${A.student_id}/results`)).length === 0, "parent sees unpublished results");
    assert((await get(student, "/api/v1/me/progress")).exams.length === 0, "progress leaks unpublished results");
  };
  await sawNothing();
  assert((await call(student, "GET", `/api/v1/exams/${ids.exam}/results/${A.section_a}`)).status === 404, "student opened class results");
  assert((await call(student, "GET", `/api/v1/marks/registers/${ids.Mathematics}`)).status === 403, "student opened a register");
  pass();

  step("Admin reviews and approves; approval alone publishes nothing; then results are published");
  for (const subject of ["Mathematics", "Science"]) {
    await admin.goto(`${WEB}/app/marks/${ids[subject]}`);
    await button(admin, "Start review").click();
    await admin.getByText("Under review").first().waitFor();
    await button(admin, "Approve marks").click();
    await admin.getByText("Approved", { exact: true }).first().waitFor();
  }
  await shot(admin, "m3-08-marks-approved");
  await sawNothing();
  await admin.goto(`${WEB}/app/exams/${ids.exam}`);
  await confirm(admin, "Publish results", "Publish");
  await until(async () => (await get(student, "/api/v1/me/results")).length === 1, "published result");
  await admin.reload();
  await shot(admin, "m3-09-results-published");
  pass();

  step("Student and parent see the published result, calculated by the school's own rules");
  const [mine] = await get(student, "/api/v1/me/results");
  assert(
    mine.obtained === 75 && mine.maximum === 100 && mine.percent === 75 && mine.grade === "A" && mine.result === "pass",
    JSON.stringify(mine),
  );
  assert(mine.rank === null, "a rank was shown although the school never enabled ranks");
  await student.goto(`${WEB}/app/results`);
  await student.getByText("Unit test 1").first().waitFor();
  await student.getByText("75%").first().waitFor();
  await shot(student, "m3-10-student-results");
  await parent.goto(`${WEB}/app/results`);
  await parent.getByText("75%").first().waitFor();
  await shot(parent, "m3-11-parent-results");
  const all = await get(admin, `/api/v1/exams/${ids.exam}/results/${A.section_a}`);
  const bala = all.results.find((r) => r.student_name === "Bala Naik");
  assert(bala.subjects.find((s) => s.subject_name === "Science").status === "absent", "absence became a mark");
  assert(
    bala.maximum === 100 && bala.percent === 20 && bala.result === "fail",
    `absent policy (counts as zero in the total): ${JSON.stringify(bala)}`,
  );
  pass();

  // ── Assignments ────────────────────────────────────────────────────────────
  step("Assignment: teacher creates it with a document and publishes; the student hands in an answer and a file");
  await teacher.goto(`${WEB}/app/assignments/new`);
  await teacher.getByLabel(L("Title")).fill("Fractions worksheet");
  await teacher.getByLabel(L("Instructions")).fill("Solve questions 1 to 10. Show your working.");
  await teacher.getByLabel(L("Due")).fill(`${plusDays(3)}T18:00`);
  await teacher.getByLabel(L("Maximum marks")).fill("20");
  await teacher.locator("form button[type=submit]").click();
  await teacher.waitForURL(/\/app\/assignments\/[0-9a-f-]{36}/);
  ids.homework = teacher.url().split("/").at(-1);
  await teacher.locator("input[type=file]").setInputFiles({ name: "worksheet.pdf", mimeType: "application/pdf", buffer: PDF });
  await teacher.getByText("worksheet.pdf").first().waitFor();
  assert((await get(student, "/api/v1/me/assignments")).length === 0, "the draft assignment is visible");
  await button(teacher, "Publish").click();
  await button(teacher, "Close").waitFor();
  await student.goto(`${WEB}/app/assignments`);
  await student
    .getByRole("link", { name: /Fractions worksheet/ })
    .first()
    .click();
  await student.getByLabel(L("Your answer")).fill("1) 3/4  2) 5/8");
  await student.locator("input[type=file]").setInputFiles({
    name: "not-really.pdf",
    mimeType: "application/pdf",
    buffer: Buffer.from([0x4d, 0x5a, 0x90, 0, 3, 0, 0, 0, 0xff, 0xff]),
  });
  await student.getByRole("main").getByRole("alert").first().waitFor();
  await student.locator("input[type=file]").setInputFiles({ name: "my page.pdf", mimeType: "application/pdf", buffer: PDF });
  await student.getByText("my page.pdf").first().waitFor();
  await button(student, "Hand in").click();
  await student.getByText("Handed in. Your teacher can see it now.").waitFor();
  await shot(student, "m3-12-student-assignment");
  pass();

  step("Teacher returns the work, the student improves it, the teacher marks it, and both student and parent see feedback");
  await teacher.reload();
  await button(teacher, "Review work by Anu Reddy").click();
  await teacher.getByLabel(L("Feedback")).fill("Please show the working for question 2.");
  await button(teacher, "Return for changes").click();
  await until(async () => (await get(student, `/api/v1/me/assignments/${ids.homework}`)).work.status === "returned", "returned work");
  await student.reload();
  await student.getByText("Your teacher asked for changes").waitFor();
  await student.getByLabel(L("Your answer")).fill("1) 3/4  2) 5/8 because 1/4 + 3/8 = 2/8 + 3/8");
  await button(student, "Hand in").click();
  await student.getByText("Handed in. Your teacher can see it now.").waitFor();
  await teacher.reload();
  await button(teacher, "Review work by Anu Reddy").click();
  await teacher.getByLabel(L("Marks out of 20")).fill("18");
  await teacher.getByLabel(L("Feedback")).fill("Clear working. Well done.");
  await shot(teacher, "m3-13-review");
  await button(teacher, "Save review").click();
  await until(async () => (await get(student, `/api/v1/me/assignments/${ids.homework}`)).work.marks === 18, "assignment marks");
  await student.reload();
  await student.getByText("Clear working. Well done.").waitFor();
  await parent.goto(`${WEB}/app/assignments`);
  await parent.getByText("Fractions worksheet").first().waitFor();
  const [childWork] = (await get(parent, `/api/v1/me/children/${A.student_id}/assignments`)).filter((a) => a.id === ids.homework);
  assert(
    childWork.work.marks === 18 && childWork.work.body === null && childWork.work.files.length === 0,
    "parent view of the work is wrong",
  );
  await shot(parent, "m3-14-parent-assignments");
  const ownFile = (await get(student, `/api/v1/me/assignments/${ids.homework}`)).work.files[0].id;
  for (const [who, p] of [
    ["parent", parent],
    ["unrelated teacher", outsider],
  ])
    assert((await call(p, "GET", `/api/v1/academic-files/${ownFile}`)).status === 404, `${who} opened the student's file`);
  pass();

  // ── Report cards ───────────────────────────────────────────────────────────
  step("Report cards: generated from published results, remarks by the class teacher, admin review, publication");
  await admin.goto(`${WEB}/app/report-cards`);
  await button(admin, "Generate report cards").click();
  await admin.getByLabel(L("Title on the card")).fill("Term 1 report card");
  await admin.getByLabel(/^Unit test 1/).check();
  await admin.getByLabel(SECTION).check();
  await button(admin, "Generate for 1 class").click();
  await admin.getByRole("link", { name: "Term 1 report card" }).click();
  await admin.waitForURL(/\/runs\//);
  ids.run = admin.url().split("/").at(-1);
  assert((await get(student, "/api/v1/me/report-cards")).length === 0, "student sees an unpublished card");
  const run = await get(admin, `/api/v1/report-cards/runs/${ids.run}`);
  ids.card = run.cards.find((c) => c.student_id === A.student_id).id;
  assert((await call(student, "GET", `/api/v1/report-cards/${ids.card}/pdf`)).status === 404, "unpublished PDF is downloadable");
  await teacher.goto(`${WEB}/app/report-cards/runs/${ids.run}`);
  await button(teacher, "Add remarks for Anu Reddy").click();
  await teacher.getByLabel(L("Teacher's remark")).fill("Anu works steadily and helps others.");
  await teacher.getByLabel(L("Achievements")).fill("Led the class science display.");
  await teacher.getByLabel(L("Areas for improvement")).fill("Showing each step in written answers.");
  await button(teacher, "Save remarks").click();
  await teacher.getByText("1 of 3 cards").waitFor();
  await confirm(teacher, "Send for review", "Send for review");
  assert((await call(teacher, "POST", `/api/v1/report-cards/runs/${ids.run}/publish`)).status === 403, "a teacher published cards");
  await admin.reload();
  await shot(admin, "m3-15-report-card-run");
  await confirm(admin, "Publish", "Publish report cards");
  await until(async () => (await get(student, "/api/v1/me/report-cards")).length === 1, "published report card");
  pass();

  step("The report card opens and downloads as a PDF for authorised people only");
  await student.goto(`${WEB}/app/report-cards/${ids.card}`);
  await student.getByText("Anu works steadily and helps others.").waitFor();
  await shot(student, "m3-16-report-card");
  const pdf = async (p) => {
    const r = await p.context().request.get(`${WEB}/api/v1/report-cards/${ids.card}/pdf`);
    return { status: r.status(), type: r.headers()["content-type"], body: await r.body() };
  };
  const first = await pdf(student);
  assert(first.status === 200 && first.type === "application/pdf" && first.body.subarray(0, 5).toString() === "%PDF-", "no PDF");
  for (const [who, p, want] of [
    ["parent", parent, 200],
    ["class teacher", teacher, 200],
    ["administrator", admin, 200],
    ["unrelated teacher", outsider, 404],
  ])
    assert((await pdf(p)).status === want, `${who}: expected ${want}`);
  pass();

  step("A correction needs a reason and a new version; the published report card doesn't change");
  await admin.goto(`${WEB}/app/marks/${ids.Mathematics}`);
  await confirm(admin, "Send back for correction", "Reopen", "Question 4 was added up wrongly");
  assert((await get(student, "/api/v1/me/results"))[0].percent === 75, "the published result vanished or changed on reopening");
  await teacher.goto(`${WEB}/app/marks/${ids.Mathematics}`);
  await teacher.getByLabel("Marks, Anu Reddy").fill("47");
  assert(await button(teacher, "Save 1 entry").isDisabled(), "a correction was possible without a reason");
  await teacher.getByLabel(L("Reason for the correction")).fill("Question 4 re-added");
  await button(teacher, "Save 1 entry").click();
  await teacher.getByText("Saved.").waitFor();
  await confirm(teacher, "Submit for approval", "Submit marks");
  await admin.reload();
  await button(admin, "Approve marks").click();
  await admin.getByText("Approved", { exact: true }).first().waitFor();
  const again = await call(admin, "POST", `/api/v1/exams/${ids.exam}/results/publish`, {
    section_ids: [A.section_a],
    reason: "Corrected totals",
  });
  assert(again.status === 200, JSON.stringify(again.data));
  const now = await get(student, "/api/v1/me/results");
  assert(now[0].percent === 77 && now[0].version === 2, `corrected result: ${JSON.stringify(now[0])}`);
  const old = await get(admin, `/api/v1/exams/${ids.exam}/results/${A.section_a}?version=1`);
  assert(old.results.find((r) => r.student_id === A.student_id).percent === 75, "version 1 was rewritten");
  assert(sha((await pdf(student)).body) === sha(first.body), "the published report card changed");
  await admin.goto(`${WEB}/app/report-cards/runs/${ids.run}`);
  await admin.getByText("The results have changed since these cards were made").waitFor();
  pass();

  // ── Analytics, agenda, other schools ───────────────────────────────────────
  step("Analytics come from the published figures; the dashboards and calendar show real dates");
  const a = await get(admin, `/api/v1/analytics/exams/${ids.exam}`);
  assert(a.sections[0].students === 3, "analytics student count");
  await admin.goto(`${WEB}/app/analytics`);
  await admin.getByText("May need support").first().waitFor();
  await shot(admin, "m3-17-analytics");
  await teacher.goto(`${WEB}/app/analytics`);
  await teacher.getByText("Assignment completion").first().waitFor();
  await student.goto(`${WEB}/app/results?view=progress`);
  await student.goto(`${WEB}/app/calendar`);
  await student.getByText("Mathematics: Fractions worksheet").first().waitFor();
  await shot(student, "m3-18-calendar");
  await parent.goto(`${WEB}/app`);
  await parent.getByText("Coming up for Anu Reddy").first().waitFor();
  await shot(parent, "m3-19-parent-home");
  await admin.goto(`${WEB}/app`);
  await admin.getByText("Marks to approve").first().waitFor();
  await teacher.goto(`${WEB}/app`);
  await teacher.getByText("Submissions to review").first().waitFor();
  await shot(teacher, "m3-20-teacher-home");
  pass();

  step("Another school can't reach any of it, by link or by API");
  const other = await person();
  await signIn(other, seed.b.admin.email, seed.b.admin.totp);
  for (const path of [
    `/api/v1/exams/${ids.exam}`,
    `/api/v1/exams/${ids.exam}/results/${A.section_a}`,
    `/api/v1/marks/registers/${ids.Mathematics}`,
    `/api/v1/assignments/${ids.homework}`,
    `/api/v1/academic-files/${ownFile}`,
    `/api/v1/report-cards/${ids.card}`,
    `/api/v1/report-cards/${ids.card}/pdf`,
    `/api/v1/report-cards/runs/${ids.run}`,
    `/api/v1/report-cards/runs/${ids.run}/pdf`,
    `/api/v1/analytics/exams/${ids.exam}`,
    `/api/v1/analytics/students/${A.student_id}`,
  ])
    assert((await call(other, "GET", path)).status === 404, `school B reached ${path}`);
  assert((await get(other, "/api/v1/exams")).length === 0, "school B lists school A's exams");
  await other.goto(`${WEB}/app/exams/${ids.exam}`);
  await other.getByRole("button", { name: "Try again" }).waitFor();
  const anonymous = await (await browser.newContext()).request.get(`${WEB}/api/v1/report-cards/${ids.card}/pdf`);
  assert(anonymous.status() === 401, `signed out: ${anonymous.status()}`);
  pass();

  // ── Quality ────────────────────────────────────────────────────────────────
  const screens = [
    [
      admin,
      [
        "/app",
        "/app/exams",
        `/app/exams/${ids.exam}`,
        `/app/exams/${ids.exam}/results/${A.section_a}`,
        "/app/marks",
        `/app/marks/${ids.Mathematics}`,
        "/app/report-cards",
        `/app/report-cards/runs/${ids.run}`,
        "/app/analytics",
        `/app/analytics/students/${A.student_id}`,
        "/app/school/academic-settings",
        "/app/notices",
        "/app/assignments",
      ],
    ],
    [teacher, ["/app", "/app/assignments", "/app/assignments/new", `/app/assignments/${ids.homework}`, "/app/marks", "/app/analytics"]],
    [
      student,
      [
        "/app",
        "/app/assignments",
        `/app/assignments/${ids.homework}`,
        "/app/exams",
        "/app/results",
        `/app/report-cards/${ids.card}`,
        "/app/calendar",
        "/app/notices",
      ],
    ],
    [parent, ["/app", "/app/assignments", "/app/exams", "/app/results", "/app/children", "/app/calendar"]],
  ];
  const failures = async (p, path) => {
    const alerts = await p.getByText(/Couldn't load|Something went wrong/).count();
    return alerts ? [`${path} shows a load error`] : [];
  };

  step("Accessibility: no serious axe violations on the M3 screens of any role, light and dark");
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

  step("Small screens: no M3 page scrolls sideways at 360 px");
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
  await student.goto(`${WEB}/app/results`);
  await shot(student, "m3-21-student-results-360");
  await teacher.goto(`${WEB}/app/marks/${ids.Mathematics}`);
  await shot(teacher, "m3-22-register-360");
  pass();

  step("No uncaught page errors in any browser");
  assert(errors.length === 0, errors.join("\n"));
  pass();
} catch (e) {
  console.error(`\n✗ ${results.at(-1)?.name}\n`, e);
  for (const [i, ctx] of browser.contexts().entries())
    for (const p of ctx.pages()) await p.screenshot({ path: join(SHOTS, `failure-${i}.png`), fullPage: true }).catch(() => undefined);
  process.exitCode = 1;
} finally {
  await browser.close();
  console.log(`\n${results.filter((r) => r.ok).length}/${results.length} steps passed`);
}
