import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { evaluateAudits } from "./evaluate_dependency_audit.mjs";

const REPO_CONFIG = JSON.parse(readFileSync(new URL("../../.github/security/dependency-exceptions.json", import.meta.url), "utf8"));

function activeConfig(overrides = {}) {
  return {
    ...REPO_CONFIG,
    active: true,
    exceptions: REPO_CONFIG.exceptions.map((e) => ({
      ...e,
      approved: true,
      approved_by: "project-owner",
      approved_at: "2026-12-24",
    })),
    ...overrides,
  };
}

function samplePnpm(extraAdvisories = {}) {
  return {
    metadata: { vulnerabilities: { moderate: 1, high: 2, critical: 0 } },
    advisories: {
      1: {
        github_advisory_id: "GHSA-67qx-9g9r-35qr",
        severity: "high",
        module_name: "domutils",
        title: "Nested feed items multiply media objects in getFeed()",
        findings: [
          {
            version: "3.2.2",
            paths: [
              "apps__mobile>lucide-react-native>react-native-svg>css-select>domutils",
              "apps__mobile>react-native-svg>css-select>domutils",
            ],
          },
        ],
      },
      2: {
        github_advisory_id: "GHSA-42h4-gpjh-8xhf",
        severity: "high",
        module_name: "domutils",
        title: "Excessive CPU use in removeSubsets()",
        findings: [
          {
            version: "3.2.2",
            paths: ["apps__mobile>react-native-svg>css-select>domutils"],
          },
        ],
      },
      3: {
        github_advisory_id: "GHSA-g3hv-75wg-m249",
        severity: "moderate",
        module_name: "minimatch",
        title: "minimatch globparts amplification",
        findings: [{ version: "10.2.6", paths: ["apps__mobile>expo>@expo/fingerprint>minimatch"] }],
      },
      ...extraAdvisories,
    },
  };
}

function samplePip(extraDeps = []) {
  return {
    dependencies: [
      {
        name: "pillow",
        version: "13.0.0",
        vulns: [{ id: "CVE-2026-137940", fix_versions: [], aliases: [] }],
      },
      ...extraDeps,
    ],
  };
}

test("inactive config fails closed so unapproved exceptions never pass", () => {
  const inactive = { ...REPO_CONFIG, active: false };
  const res = evaluateAudits({
    pnpmReport: samplePnpm(),
    pipReport: samplePip(),
    exceptionsConfig: inactive,
    today: "2026-12-24",
  });
  assert.equal(res.passed, false);
  assert.equal(res.configErrors.length, 0);
  assert.equal(res.excepted.length, 0);
  assert.equal(res.blocking.length, 3);
  assert.equal(res.moderateNpm.length, 1);
});

test("repo config approves exactly the 3 scoped exceptions with owner metadata", () => {
  assert.equal(REPO_CONFIG.active, true);
  assert.equal(REPO_CONFIG.exceptions.length, 3);
  const res = evaluateAudits({
    pnpmReport: samplePnpm(),
    pipReport: samplePip(),
    exceptionsConfig: REPO_CONFIG,
    today: "2026-12-24",
  });
  assert.equal(res.passed, true);
  assert.equal(res.configErrors.length, 0);
  assert.equal(res.blocking.length, 0);
  assert.equal(res.excepted.length, 3);
  assert.equal(res.moderateNpm.length, 1);
});

test("1. exact approved advisories within scope are recognized and moderate findings remain reported", () => {
  const res = evaluateAudits({
    pnpmReport: samplePnpm(),
    pipReport: samplePip(),
    exceptionsConfig: activeConfig(),
    today: "2026-12-24",
  });
  assert.equal(res.passed, true);
  assert.equal(res.blocking.length, 0);
  assert.equal(res.excepted.length, 3);
  assert.equal(res.moderateNpm.length, 1);
});

test("2. unknown high or critical advisory fails CI", () => {
  const res = evaluateAudits({
    pnpmReport: samplePnpm({
      99: {
        github_advisory_id: "GHSA-xxxx-yyyy-zzzz",
        severity: "critical",
        module_name: "some-pkg",
        title: "Remote code execution",
        findings: [{ version: "1.0.0", paths: ["apps__web>some-pkg"] }],
      },
    }),
    pipReport: samplePip(),
    exceptionsConfig: activeConfig(),
    today: "2026-12-24",
  });
  assert.equal(res.passed, false);
  assert.equal(res.blocking.length, 1);
  assert.equal(res.blocking[0].advisory_id, "GHSA-xxxx-yyyy-zzzz");
});

test("3. wrong package, wrong version, or unexpected dependency path fails CI", () => {
  // Wrong Pillow version
  const badVersion = evaluateAudits({
    pnpmReport: samplePnpm(),
    pipReport: {
      dependencies: [{ name: "pillow", version: "12.9.0", vulns: [{ id: "CVE-2026-137940", fix_versions: [] }] }],
    },
    exceptionsConfig: activeConfig(),
    today: "2026-12-24",
  });
  assert.equal(badVersion.passed, false);
  assert.equal(badVersion.blocking.length, 1);

  // Unexpected npm dependency path (e.g., web app starts pulling domutils)
  const badPath = evaluateAudits({
    pnpmReport: samplePnpm({
      1: {
        github_advisory_id: "GHSA-67qx-9g9r-35qr",
        severity: "high",
        module_name: "domutils",
        title: "Nested feed items",
        findings: [{ version: "3.2.2", paths: ["apps__web>cheerio>domutils"] }],
      },
    }),
    pipReport: samplePip(),
    exceptionsConfig: activeConfig(),
    today: "2026-12-24",
  });
  assert.equal(badPath.passed, false);
  assert.equal(badPath.blocking[0].advisory_id, "GHSA-67qx-9g9r-35qr");
});

test("4. expired exception fails CI immediately", () => {
  // Pillow expires 2027-01-05 -> on 2027-01-06 it must fail.
  const res = evaluateAudits({
    pnpmReport: samplePnpm(),
    pipReport: samplePip(),
    exceptionsConfig: activeConfig(),
    today: "2027-01-06",
  });
  assert.equal(res.passed, false);
  assert.ok(res.configErrors.some((e) => e.includes("EXPIRED on 2027-01-05")));
  assert.ok(res.blocking.some((b) => b.advisory_id === "CVE-2026-137940"));
});

test("5. missing required exception metadata fails CI", () => {
  const cfg = activeConfig();
  cfg.exceptions[0].tracking_issue = "";
  cfg.exceptions[1].approved_by = null;
  const res = evaluateAudits({
    pnpmReport: samplePnpm(),
    pipReport: samplePip(),
    exceptionsConfig: cfg,
    today: "2026-12-24",
  });
  assert.equal(res.passed, false);
  assert.ok(res.configErrors.some((e) => e.includes("tracking_issue")));
  assert.ok(res.configErrors.some((e) => e.includes("approved_by")));
});

test("6. new advisory on an already-excepted package cannot be accidentally accepted", () => {
  const res = evaluateAudits({
    pnpmReport: samplePnpm({
      88: {
        github_advisory_id: "GHSA-new1-new2-new3",
        severity: "high",
        module_name: "domutils",
        title: "Brand new high vuln on domutils",
        findings: [{ version: "3.2.2", paths: ["apps__mobile>react-native-svg>css-select>domutils"] }],
      },
    }),
    pipReport: samplePip([{ name: "pillow", version: "13.0.0", vulns: [{ id: "CVE-2026-999999", fix_versions: [] }] }]),
    exceptionsConfig: activeConfig(),
    today: "2026-12-24",
  });
  assert.equal(res.passed, false);
  assert.deepEqual(res.blocking.map((b) => b.advisory_id).sort(), ["CVE-2026-999999", "GHSA-new1-new2-new3"]);
});

test("7. both audit reports are evaluated independently even when the other has blocking findings", () => {
  const res = evaluateAudits({
    pnpmReport: samplePnpm(),
    pipReport: samplePip(),
    exceptionsConfig: { ...REPO_CONFIG, active: false },
    today: "2026-12-24",
  });
  assert.equal(res.passed, false);
  assert.ok(res.blocking.some((b) => b.ecosystem === "npm"));
  assert.ok(res.blocking.some((b) => b.ecosystem === "pypi"));
});
