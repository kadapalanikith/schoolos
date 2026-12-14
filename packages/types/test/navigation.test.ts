import assert from "node:assert/strict";
import { test } from "node:test";
import { NAVIGATION, mobileTabs } from "../src/navigation.ts";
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
