import assert from "node:assert/strict";
import { test } from "node:test";
import { NAVIGATION, mobileTabs, workspaceNavigation, workspaceTabs } from "../src/navigation.ts";
import { ROLES, ROLE_PERMISSIONS, PERMISSIONS, roleCan } from "../src/roles.ts";

for (const role of ROLES) {
  test(`${role}: 2–5 mobile tabs (Hick's Law budget)`, () => {
    const n = mobileTabs(role).length;
    assert.ok(n >= 2 && n <= 5, `${role} has ${n} tabs`);
  });
  test(`${role}: nav ids are unique`, () => {
    const ids = NAVIGATION[role].flatMap((g) => g.items.map((i) => i.id));
    assert.equal(new Set(ids).size, ids.length);
  });
  test(`${role}: permissions are known`, () => {
    for (const p of ROLE_PERMISSIONS[role]) assert.ok(PERMISSIONS.includes(p));
  });
}

test("students and parents can never mark attendance or publish marks", () => {
  for (const role of ["student", "parent"] as const) {
    assert.equal(roleCan(role, "attendance.mark"), false);
    assert.equal(roleCan(role, "marks.publish"), false);
    assert.equal(roleCan(role, "marks.enter"), false);
  }
});

test("platform admins hold no school-data permissions by default", () => {
  assert.ok(ROLE_PERMISSIONS.platform_super_admin.every((p) => p.startsWith("platform.")));
});

test("workspace navigation is derived from granted permissions", () => {
  const ids = (perms: readonly string[]) => workspaceNavigation(perms).flatMap((g) => g.items.map((i) => i.id));
  assert.deepEqual(ids([]), ["home", "account"]);
  assert.ok(ids(ROLE_PERMISSIONS.parent).includes("children"));
  assert.ok(!ids(ROLE_PERMISSIONS.parent).includes("people"));
  assert.ok(!ids(ROLE_PERMISSIONS.school_admin).some((id) => id.startsWith("platform") || id === "applications"));
  assert.ok(ids(ROLE_PERMISSIONS.platform_super_admin).includes("applications"));
  assert.ok(!ids(ROLE_PERMISSIONS.platform_super_admin).includes("children"));
  for (const role of Object.keys(ROLE_PERMISSIONS) as (keyof typeof ROLE_PERMISSIONS)[]) {
    assert.ok(workspaceTabs(ROLE_PERMISSIONS[role]).length <= 5);
  }
});

test("mobile tabs per role fit the budget and keep Account", () => {
  const tabs = (role: keyof typeof ROLE_PERMISSIONS) => workspaceTabs(ROLE_PERMISSIONS[role]).map((t) => t.id);
  assert.deepEqual(tabs("teacher"), ["home", "attendance", "timetable", "assignments", "account"]);
  assert.deepEqual(tabs("student"), ["home", "attendance", "timetable", "assignments", "account"]);
  assert.deepEqual(tabs("parent"), ["home", "attendance", "assignments", "children", "account"]);
  assert.deepEqual(tabs("school_admin"), ["home", "attendance", "fees", "people", "account"]);
  assert.deepEqual(tabs("accountant"), ["home", "fees", "account"]);
});

test("M2 school management pages are admin-only; teachers get their own classes", () => {
  const ids = (perms: readonly string[]) => workspaceNavigation(perms).flatMap((g) => g.items.map((i) => i.id));
  const teacher = ids(ROLE_PERMISSIONS.teacher);
  for (const adminOnly of ["students", "classes", "staff", "settings", "guardians"]) assert.ok(!teacher.includes(adminOnly), adminOnly);
  assert.ok(teacher.includes("my-classes") && teacher.includes("reports"));
  const parent = ids(ROLE_PERMISSIONS.parent);
  assert.ok(!parent.includes("reports") && parent.includes("leave") && parent.includes("timetable"));
  const student = ids(ROLE_PERMISSIONS.student);
  assert.ok(!student.includes("leave") && student.includes("calendar"));
});

test("M4: the accountant gets finance only; teachers get no fees", () => {
  const ids = (role: keyof typeof ROLE_PERMISSIONS) => workspaceNavigation(ROLE_PERMISSIONS[role]).flatMap((g) => g.items.map((i) => i.id));
  assert.deepEqual(ids("accountant"), ["home", "calendar", "fees", "announcements", "notices", "account"]);
  assert.ok(!ids("teacher").includes("fees") && ids("teacher").includes("messages"));
  assert.ok(ids("parent").includes("fees") && ids("parent").includes("messages"));
  assert.ok(!ids("student").includes("messages") && !ids("student").includes("communication"));
  for (const p of ["fees.approve", "fees.gateway.manage"] as const) {
    for (const role of ROLES) assert.equal(roleCan(role, p), role === "school_admin", `${role} ${p}`);
  }
});
