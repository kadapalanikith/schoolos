import { readFileSync } from "node:fs";
import { pathToFileURL } from "node:url";

const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/;
const ISSUE_URL = /^https:\/\/github\.com\/kadapalanikith\/schoolos\/issues\/\d+$/;
const BLOCKING_NPM_SEVERITIES = new Set(["high", "critical"]);

function isNonEmptyString(v) {
  return typeof v === "string" && v.trim().length > 0;
}

function isValidIsoDate(s) {
  if (!ISO_DATE.test(s)) return false;
  const d = new Date(`${s}T00:00:00Z`);
  return !Number.isNaN(d.getTime()) && d.toISOString().slice(0, 10) === s;
}

/**
 * Validate every exception entry strictly. Missing metadata or expired exceptions
 * always fail closed when `exceptionsConfig.active` is true (and schema errors
 * always fail closed regardless of active state).
 */
export function validateExceptionsConfig(config, today) {
  const errors = [];
  if (!config || typeof config !== "object") {
    return { errors: ["Exceptions config must be a JSON object."], activeExceptions: [] };
  }
  if (typeof config.active !== "boolean") {
    errors.push("Exceptions config must declare boolean 'active'.");
  }
  if (!Array.isArray(config.exceptions)) {
    errors.push("Exceptions config must declare an 'exceptions' array.");
    return { errors, activeExceptions: [] };
  }
  if (!isValidIsoDate(today)) {
    errors.push(`Invalid evaluation date: ${String(today)}`);
    return { errors, activeExceptions: [] };
  }

  const activeExceptions = [];
  const seen = new Set();

  for (const [idx, ex] of config.exceptions.entries()) {
    const tag = `exception[${idx}] (${ex?.advisory_id ?? "unknown"})`;
    if (!ex || typeof ex !== "object") {
      errors.push(`${tag}: must be an object.`);
      continue;
    }
    if (!["npm", "pypi"].includes(ex.ecosystem)) {
      errors.push(`${tag}: ecosystem must be 'npm' or 'pypi'.`);
    }
    for (const field of ["advisory_id", "package", "version", "severity", "exposure_evidence", "why_no_safe_fix"]) {
      if (!isNonEmptyString(ex[field])) {
        errors.push(`${tag}: missing or empty required field '${field}'.`);
      }
    }
    if (!Array.isArray(ex.allowed_paths) || ex.allowed_paths.length === 0 || !ex.allowed_paths.every(isNonEmptyString)) {
      errors.push(`${tag}: 'allowed_paths' must be a non-empty array of strings.`);
    }
    if (!Array.isArray(ex.mitigations) || ex.mitigations.length === 0 || !ex.mitigations.every(isNonEmptyString)) {
      errors.push(`${tag}: 'mitigations' must be a non-empty array of strings.`);
    }
    if (!Array.isArray(ex.removal_conditions) || ex.removal_conditions.length === 0 || !ex.removal_conditions.every(isNonEmptyString)) {
      errors.push(`${tag}: 'removal_conditions' must be a non-empty array of strings.`);
    }
    if (!isNonEmptyString(ex.tracking_issue) || !ISSUE_URL.test(ex.tracking_issue)) {
      errors.push(`${tag}: 'tracking_issue' must be a valid SchoolOS GitHub issue URL.`);
    }
    if (!isNonEmptyString(ex.expires_on) || !isValidIsoDate(ex.expires_on)) {
      errors.push(`${tag}: 'expires_on' must be a valid YYYY-MM-DD date.`);
    }
    if (typeof ex.approved !== "boolean") {
      errors.push(`${tag}: 'approved' must be a boolean.`);
    }

    const dedupeKey = `${ex.ecosystem}:${ex.advisory_id}:${ex.package}:${ex.version}`;
    if (seen.has(dedupeKey)) {
      errors.push(`${tag}: duplicate exception entry for ${dedupeKey}.`);
    }
    seen.add(dedupeKey);

    // When exceptions are active, every approved entry must be non-expired and carry approver metadata.
    if (config.active && ex.approved) {
      if (!isNonEmptyString(ex.approved_by) || !isNonEmptyString(ex.approved_at)) {
        errors.push(`${tag}: active approved exception must record 'approved_by' and 'approved_at'.`);
      } else if (isValidIsoDate(ex.expires_on) && today > ex.expires_on) {
        errors.push(`${tag}: EXPIRED on ${ex.expires_on} (today is ${today}). Remove exception and upgrade package.`);
      } else {
        activeExceptions.push(ex);
      }
    }
  }

  return { errors, activeExceptions };
}

function matchNpmException(advisory, activeExceptions) {
  const findings = advisory.findings ?? [];
  if (findings.length === 0) return null;

  for (const ex of activeExceptions) {
    if (ex.ecosystem !== "npm") continue;
    if (ex.advisory_id !== advisory.github_advisory_id) continue;
    if (ex.package !== advisory.module_name) continue;
    const allowedPaths = new Set(ex.allowed_paths);
    const allMatch = findings.every(
      (f) => f.version === ex.version && Array.isArray(f.paths) && f.paths.length > 0 && f.paths.every((p) => allowedPaths.has(p)),
    );
    if (allMatch) return ex;
  }
  return null;
}

function matchPypiException(pkgName, pkgVersion, vuln, activeExceptions) {
  const ids = new Set([vuln.id, ...(vuln.aliases ?? [])].filter(Boolean));
  for (const ex of activeExceptions) {
    if (ex.ecosystem !== "pypi") continue;
    if (!ids.has(ex.advisory_id)) continue;
    if (ex.package.toLowerCase() !== pkgName.toLowerCase()) continue;
    if (ex.version !== pkgVersion) continue;
    return ex;
  }
  return null;
}

/**
 * Evaluate both `pnpm audit --json` and `pip-audit --format json` reports independently.
 * Always fails closed on schema/config errors, expired exceptions, or unapproved blocking findings.
 */
export function evaluateAudits({ pnpmReport, pipReport, exceptionsConfig, today = new Date().toISOString().slice(0, 10) }) {
  const { errors: configErrors, activeExceptions } = validateExceptionsConfig(exceptionsConfig, today);
  const blocking = [];
  const excepted = [];
  const moderateNpm = [];
  const reportErrors = [];

  // 1. Evaluate pnpm audit report
  if (!pnpmReport || typeof pnpmReport !== "object" || !pnpmReport.metadata) {
    reportErrors.push("Missing or malformed pnpm audit JSON report.");
  } else {
    for (const advisory of Object.values(pnpmReport.advisories ?? {})) {
      const sev = String(advisory.severity ?? "").toLowerCase();
      const versions = [...new Set((advisory.findings ?? []).map((f) => f.version))];
      const paths = [...new Set((advisory.findings ?? []).flatMap((f) => f.paths ?? []))];
      const summary = {
        ecosystem: "npm",
        advisory_id: advisory.github_advisory_id,
        severity: sev,
        package: advisory.module_name,
        versions,
        paths,
        title: advisory.title,
      };
      if (BLOCKING_NPM_SEVERITIES.has(sev)) {
        const matched = matchNpmException(advisory, activeExceptions);
        if (matched) {
          excepted.push({ ...summary, expires_on: matched.expires_on, tracking_issue: matched.tracking_issue });
        } else {
          blocking.push(summary);
        }
      } else if (sev === "moderate") {
        moderateNpm.push(summary);
      }
    }
  }

  // 2. Evaluate pip-audit report (always evaluated even when pnpm audit has blocking findings)
  if (!pipReport || typeof pipReport !== "object" || !Array.isArray(pipReport.dependencies)) {
    reportErrors.push("Missing or malformed pip-audit JSON report.");
  } else {
    for (const dep of pipReport.dependencies) {
      for (const vuln of dep.vulns ?? []) {
        const summary = {
          ecosystem: "pypi",
          advisory_id: vuln.id,
          aliases: vuln.aliases ?? [],
          package: dep.name,
          version: dep.version,
          fix_versions: vuln.fix_versions ?? [],
        };
        const matched = matchPypiException(dep.name, dep.version, vuln, activeExceptions);
        if (matched) {
          excepted.push({ ...summary, expires_on: matched.expires_on, tracking_issue: matched.tracking_issue });
        } else {
          blocking.push(summary);
        }
      }
    }
  }

  const passed = configErrors.length === 0 && reportErrors.length === 0 && blocking.length === 0;
  return {
    passed,
    active: Boolean(exceptionsConfig?.active),
    today,
    configErrors,
    reportErrors,
    blocking,
    excepted,
    moderateNpm,
  };
}

function parseArgs(argv) {
  const out = {};
  for (let i = 0; i < argv.length; i += 2) {
    const key = argv[i];
    const val = argv[i + 1];
    if (!key?.startsWith("--") || !val) {
      throw new Error(`Invalid CLI arguments: ${argv.join(" ")}`);
    }
    out[key.slice(2)] = val;
  }
  return out;
}

function readJson(path, label) {
  try {
    return JSON.parse(readFileSync(path, "utf8"));
  } catch (err) {
    throw new Error(`Failed to read ${label} JSON at ${path}: ${err.message}`);
  }
}

function main() {
  const args = parseArgs(process.argv.slice(2));
  const pnpmReport = readJson(args.pnpm, "pnpm audit");
  const pipReport = readJson(args.pip, "pip-audit");
  const exceptionsConfig = readJson(args.exceptions, "dependency exceptions");
  const result = evaluateAudits({
    pnpmReport,
    pipReport,
    exceptionsConfig,
    today: args.today ?? new Date().toISOString().slice(0, 10),
  });

  console.log(`Dependency audit evaluation (date=${result.today}, exceptions_active=${result.active})`);
  console.log(
    `Summary: blocking=${result.blocking.length}, excepted=${result.excepted.length}, moderate_npm=${result.moderateNpm.length}, config_errors=${result.configErrors.length}, report_errors=${result.reportErrors.length}`,
  );
  if (result.moderateNpm.length > 0) {
    console.log("\nModerate npm advisories (reported for visibility, non-blocking at --audit-level high):");
    for (const m of result.moderateNpm) {
      console.log(`  - [MODERATE] ${m.advisory_id} | ${m.package}@${m.versions.join(",")} | ${m.title}`);
    }
  }
  if (result.excepted.length > 0) {
    console.log("\nActive approved temporary exceptions matched:");
    for (const e of result.excepted) {
      console.log(`  - [${e.ecosystem}] ${e.advisory_id} | ${e.package} | expires ${e.expires_on} | ${e.tracking_issue}`);
    }
  }
  if (result.configErrors.length > 0) {
    console.error("\nException configuration errors:");
    for (const err of result.configErrors) console.error(`  - ${err}`);
  }
  if (result.reportErrors.length > 0) {
    console.error("\nAudit report errors:");
    for (const err of result.reportErrors) console.error(`  - ${err}`);
  }
  if (result.blocking.length > 0) {
    console.error("\nBlocking unapproved vulnerabilities:");
    for (const b of result.blocking) {
      const ver = b.version ?? b.versions?.join(",");
      console.error(`  - [${b.ecosystem}] ${b.advisory_id} | ${b.package}@${ver}`);
    }
  }
  process.exitCode = result.passed ? 0 : 1;
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  main();
}
