// What the three E2E runners share: the run's temporary password, the safety checks made before
// anything is written, and the clean-up afterwards.
/* eslint-disable no-console -- a CLI test runner reports progress on stdout */
import { execFileSync } from "node:child_process";
import { randomBytes } from "node:crypto";
import { fileURLToPath } from "node:url";
import { inspect } from "node:util";

const API_DIR = fileURLToPath(new URL("../../apps/api", import.meta.url));
const LOOPBACK = new Set(["localhost", "127.0.0.1", "[::1]"]);

/** New for every run, kept in memory only. Children get it through their environment. */
export const PASSWORD = `E2e-${randomBytes(24).toString("base64url")}`;

/** Errors can quote what was typed into a page, so they are printed through this. */
export const redact = (error) => inspect(error).replaceAll(PASSWORD, "[password]");

/** Runs Python in apps/api. Only the seed scripts are given the password. */
export function python(args, env = {}) {
  return execFileSync("uv", ["run", "--no-sync", "python", ...args], {
    cwd: API_DIR,
    env: { ...process.env, DISABLE_SQLALCHEMY_CEXT_RUNTIME: "1", ...env },
    encoding: "utf8",
  });
}

/** Stops the run unless seeding is switched on and every target is this machine. */
export function requireSafeTargets(...urls) {
  if (process.env.SCHOOLOS_E2E_SEED !== "1")
    throw new Error("This run creates accounts in the local database. Set SCHOOLOS_E2E_SEED=1 to allow it.");
  if (!process.env.SCHOOLOS_SECRET_KEY) throw new Error("Set SCHOOLOS_SECRET_KEY to the same value the API server uses.");
  for (const url of urls)
    if (!LOOPBACK.has(new URL(url).hostname))
      throw new Error("E2E runs are allowed against this machine only. Check the E2E_*_URL settings.");
  python(["../../tests/e2e/seed_guard.py"]);
}

export function runSeed(script) {
  const out = python([`../../tests/e2e/${script}`], { SCHOOLOS_E2E_PASSWORD: PASSWORD });
  return JSON.parse(out.trim().split("\n").at(-1));
}

/** Ends access for every account of the run. A failure here fails the run. */
export function retireAccounts(emails) {
  try {
    console.log(`\n${python(["../../tests/e2e/retire_accounts.py", ...emails]).trim()}`);
    return true;
  } catch (e) {
    console.error("\n✗ The run's accounts could not be retired.\n", redact(e));
    return false;
  }
}
