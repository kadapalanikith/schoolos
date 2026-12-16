# CodeQL alert triage before the M3 merge

**Date:** 2026-12-16 · **Scope:** the three alerts open on `main` at `4db8369`, all opened on 2026-12-15 and rated high. None came from M3.

| Alert | Rule | Place | Outcome | State on GitHub when this was written |
|---|---|---|---|---|
| [#1](https://github.com/kadapalanikith/schoolos/security/code-scanning/1) | `py/clear-text-logging-sensitive-data` | `tests/e2e/m2_seed.py:86` | Fixed | Open until the fix reaches `main` |
| [#2](https://github.com/kadapalanikith/schoolos/security/code-scanning/2) | `py/weak-sensitive-data-hashing` | `apps/api/app/core/security.py:117` | Verified false positive | Dismissed |
| [#3](https://github.com/kadapalanikith/schoolos/security/code-scanning/3) | `js/polynomial-redos` | `packages/api-client/src/index.ts:99` | Fixed | Open until the fix reaches `main` |

GitHub closes a fixed alert when it scans `main` after the merge. **Check then that #1 and #3 are closed.** A pull request scan reports only on changed lines, so "no new alerts" on a pull request doesn't describe `main`. The CodeQL results for the triage commit are in [PR #7](https://github.com/kadapalanikith/schoolos/pull/7).

## Alert 1: password printed by the E2E seed

- **Path:** the constant `PASSWORD` (line 28) → `out["password"]` (line 33) → `print(json.dumps(out))` (line 86).
- **Cause:** the seed chose a fixed password and returned it to the browser runner on stdout. Run by hand, it showed the password. Every seeded account, in any database, had the same one.
- **Also found:** `m3_seed.py` printed a fixed password in the same way, and `p1-flow.mjs` had one in its source. CodeQL reported neither. Both are fixed.

**Change**

| Control | Where |
|---|---|
| A random password (192 bits) for each run, held in memory and passed to the seed in `SCHOOLOS_E2E_PASSWORD` | `tests/e2e/e2e-env.mjs` |
| The password is never in the seed's output. The runners remove it from any error they print | seeds, `e2e-env.mjs` |
| Nothing runs without `SCHOOLOS_E2E_SEED=1` | `tests/e2e/seed_guard.py`, `e2e-env.mjs` |
| Refused unless the environment is explicitly `development` or `test`, SMS is the development outbox, and PostgreSQL and Redis are on this machine | `seed_guard.py` |
| Approved databases only: `schoolos` on the compose port 5442 (or with the `test` environment), `schoolos_e2e…`, `schoolos_test…`. URL parameters are refused because they can redirect a connection | `seed_guard.py` |
| After each run, passed or failed, its accounts are suspended, their passwords and authenticator secrets erased, and their sessions and links ended | `tests/e2e/retire_accounts.py` |

The seeds still print authenticator secrets, because the runner needs them to sign in with MFA. They refuse to run in a terminal, and the secrets are erased at the end. If a run is killed before its clean-up, its accounts remain, with a password nobody has.

**Older runs:** accounts seeded before this change keep the old fixed password, which is public in the Git history. Don't expose a database that has them.

**Tests:** `apps/api/tests/test_e2e_seed_safety.py` covers allowed and refused targets, both seeds run as real processes, output without the password, clean-up limited to the run's schools, and no fixed password in `tests/e2e`.

## Alert 2: "weak hashing of a password"

**Not a password.** CodeQL lists eight sources. All are `body.mfa_token` in `apps/api/app/api/v1/auth.py` (lines 120, 143, 148, 163, 172, 179, 185 and 192), and all reach `keyed_hash` through `mfa._key` and `token_hash`. The rule treats the name as password-like. The value is `secrets.token_urlsafe(32)`: 256 random bits, kept for 10 minutes, and hashed only to make a Redis key.

Every use of `keyed_hash`:

| Caller | Input |
|---|---|
| `token_hash` | Random tokens: sessions, refresh and access tokens, invitations, account links, pending MFA |
| `auth/cookies.py` | The session token's hash, to derive the CSRF token |
| `auth/otp.py` | Phone number as a lookup key; challenge, phone and one-time code as a MAC |
| `core/ratelimit.py` | Rate-limit identity |
| Development email and SMS outboxes | Address, as a lookup key |

- **Passwords** go only through `hash_password` and `verify_password` (Argon2id, 64 MiB, 3 passes), at sign-in, invitation, activation, reset and change.
- **HMAC-SHA256 stays.** A slow hash protects guessable secrets. It adds nothing to 256 random bits, and it can't serve as a lookup key because its output is salted. One-time codes are short, so what protects them is the server key, the short life and the attempt limit.

**Test:** `test_passwords_never_reach_the_fast_keyed_hash` records every input of the HMAC while people sign in (with and without MFA), change a password and mistype one. No password appears, and the stored hash is Argon2id.

**Change:** a docstring on `keyed_hash` saying it is never for passwords. No cryptography changed.

## Alert 3: slow regular expression in the API client

- **Path:** `options.baseUrl` → `replace(/\/+$/, "")`.
- **Cause:** on a long run of slashes that isn't at the end, the expression retries from each slash, so time grows with the square of the length. The value is the app's own configuration, not user input, so the practical risk was low.
- **Change:** `stripTrailingSlashes` scans back from the end with `charCodeAt` and slices once.
- **Tests:** `packages/api-client/test/client.test.ts` compares it with the old expression on eight inputs (empty, only slashes, none, one, several, inside), runs it on a million slashes, and checks the request address for each form of base URL.

The same expression remains in `apps/web/next.config.ts`, `apps/marketing/next.config.ts` and `apps/mobile/src/lib/config.ts`. CodeQL doesn't report those: they read a build-time setting.
