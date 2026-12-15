# Security and Privacy Requirements

SchoolOS processes **children's personal data and academic records**. Security is a product requirement, not a later hardening task.

Status legend: **Built** (implemented and tested) · **P2–P4** (required in that phase) · **Deferred** (planned for P1, moved; see HANDOFF) · **Policy** (organisational).

_Updated for the production-readiness audit (2026-12-15); findings are in [PHASE_M2_PRODUCTION_READINESS_REPORT.md](./PHASE_M2_PRODUCTION_READINESS_REPORT.md). Test references are files under `apps/api/tests/`._

## 1. Threat model summary

| Asset | Main threats | Primary controls |
|---|---|---|
| Student and guardian personal data | Cross-tenant leakage, over-broad staff access, bulk exfiltration | RLS + server-side tenancy, scoped permissions, export controls, audit |
| Attendance and marks integrity | Tampering, replayed QR scans, impersonation | Edit windows, audit trail, signed short-lived QR, uniqueness constraints |
| Accounts | Credential stuffing, phishing, session theft | Strong hashing, rate limiting, MFA for admins, secure cookies, session revocation |
| Platform | Injection, SSRF, dependency compromise, misconfiguration | ORM parameterisation, input validation, least privilege, dependency scanning, config validators |

## 2. Tenant isolation

| Requirement | Status |
|---|---|
| Tenant derived from the authenticated membership; client-supplied `school_id` never trusted | **Built and tested** (`test_tenancy_p1.py`): no endpoint accepts a `school_id`; the active context is stored on the server-side session |
| PostgreSQL RLS (`ENABLE` + `FORCE`) on every tenant table; app role is non-owner and `NOBYPASSRLS` | **Built** |
| Fail closed: no tenant context means zero rows | **Built and tested** |
| Cross-tenant writes rejected by `WITH CHECK` | **Built and tested** |
| Tenant context transaction-scoped (no leakage across pooled connections) | **Built and tested** |
| Per-table cross-tenant tests for every new table | **Built** for every P1 tenant table (`test_tenancy_p1.py`); required for every new table |
| Scopes: `app.scope` (`identity` / `platform` / `registration`) limits non-tenant tables (users, platform audit, applications) to the code paths that need them | **Built and tested** |
| A school cannot modify a person shared with another school or the platform: no tenant UPDATE/DELETE on `users`; credentials in `user_credentials` (identity/platform scope only); membership person/role immutable; only the member can accept a membership; schools can't add platform staff; invitations and guardian links bound by composite FKs (migration 0003, TD-028) | **Built and tested** (`test_identity_boundary.py`, 19 tests, non-owner role) |
| Platform support access is time-limited, reason-logged and visible to the school | **Deferred** (P2+). Today platform scope has **no** RLS access to `students` or `guardian_links`; it reads school status/profile, membership rows (for counts and creating the first admin) and audit events only |

## 3. Authentication and sessions (built in P1)

- Passwords hashed with **Argon2id** (t=3, m=64 MiB, p=4); minimum **10** characters, maximum 128; rejected if on a built-in common-password list or made of fewer than 4 distinct characters. No composition rules. Hashes live in `user_credentials`, unreachable from any school transaction (TD-028). _Checking against a full breached-password corpus (k-anonymity API or offline list) is **required before production** (TD-022)._
- Login, OTP, reset, activation and invitation endpoints are rate-limited per IP and per identifier (Redis, fixed windows, keys are keyed hashes). Errors are generic (no account enumeration): `test_auth_sessions.py`.
- **MFA (TOTP) required for platform super admins and school admins.** Enrolment is forced at first sign-in; the TOTP secret is encrypted (AES-GCM, key derived from `SCHOOLOS_SECRET_KEY`); codes are single-use per time step (replay rejected); 10 wrong codes per account in 15 minutes lock further attempts.
- **Web:** opaque random session token in `__Host-schoolos_session` (`HttpOnly; Secure; SameSite=Lax; Path=/`); only its HMAC is stored. Unsafe methods need `X-CSRF-Token` equal to the readable `schoolos_csrf` cookie (an HMAC bound to the session) **and** an allowed `Origin`. Idle timeout 120 min, absolute 12 h.
- **Mobile:** 15-minute bearer access token plus a **rotating** refresh token kept only in `expo-secure-store` (`WHEN_UNLOCKED_THIS_DEVICE_ONLY`). Reusing an already-rotated refresh token revokes the session (theft detection). The client refreshes single-flight so legitimate concurrent requests cannot trigger that. Idle 30 days, absolute 90 days.
- Sessions can be listed and revoked individually, or all at once; password change/reset revokes other sessions. Re-authentication: password change needs the current password; accepting an invitation as an existing user needs that user's password. _General step-up re-authentication (recent password/TOTP) for other sensitive actions — admin-started recovery, granting `school_admin`, platform approve/suspend — is **required before production**. P1 mitigations: MFA at sign-in for every admin, 120-minute idle / 12-hour absolute web sessions, full audit._
- Staff and platform admins sign in with email + password (+ MFA for admins); students with a school-issued login ID (`admission@school-slug`) + password; parents with phone OTP (§3.1). An OTP session can only enter **parent** contexts, never staff or admin ones.
- **No shared or universal accounts.** Every account is created by invitation or operator CLI with a single-use, expiring token (activation 24 h, invitation 7 days, self-service reset 30 min, admin-started recovery 24 h); tokens are stored only as hashes. There is no default super admin.

### 3.1 Parent authentication: phone number + OTP (TD-017; **built and tested** in P1, `test_auth_otp.py`, 18 tests)

**Flow:** the parent enters a phone number. `POST /auth/otp/request` responds the same way whatever the outcome. The parent enters the code. `POST /auth/otp/verify` returns a session. The server then loads the parent's memberships and **verified** guardian links.

| Control | Requirement |
|---|---|
| Phone format | Normalised to E.164 (`+91XXXXXXXXXX`) server-side before any lookup or rate-limit key |
| Code | 6 digits from a CSPRNG (`secrets.randbelow`); **single-use** |
| Expiry | **5 minutes** from issue; a new request invalidates the previous code |
| Storage | Only an **HMAC-SHA256(derived OTP key, challenge_id \| code)** is stored, in Redis with a 5-minute TTL; never the plaintext code. Verify-and-consume is one atomic Lua script |
| Verification attempts | **Max 5 wrong attempts per code**, then the challenge is burned and a new code is required. Comparison is constant-time |
| Resend cooldown | **60 seconds** between codes to the same number |
| Rate limits (Redis, fixed window) | Per phone: 5 code requests per hour, 10 per day. Per IP: 20 requests per hour; 60 verify attempts per hour. Per phone verification failures: 10, then a 30-minute lock. **Built (TD-029):** every SMS passes a guard with a destination country allow-list (default India only) and a global hourly/daily budget (`SCHOOLOS_SMS_HOURLY_BUDGET` 500, `SCHOOLOS_SMS_DAILY_BUDGET` 3000); refusals are audited `denied` and logged `sms_guard_refused`; parents with numbers outside the allow-list can't be added. Tested in `test_sms_guard.py`. MSG91 panel spend alerts are still required |
| Enumeration prevention | `otp/request` **always** returns `202 {"status":"sent_if_eligible","retry_after":60}`, whether or not the number belongs to a parent, and an SMS is sent **only** if it matches an active parent membership. Unknown numbers get a decoy challenge so the server does the same Redis work, and SMS dispatch runs after the response (FastAPI background task), so timing does not depend on the provider call. Verify failures always return the same `invalid_or_expired_code` error. Rate-limit responses are identical for known and unknown numbers |
| Logging | **OTP values are never logged**, traced, put in error reports or sent to analytics. Phone numbers are masked in logs (`+91******3210`); `otp`, `code` and `phone` are on the logger redaction list. The SMS body is never logged |
| Development | SMS goes to the development outbox (see `docs/integrations/SMS_PROVIDER_MSG91.md`); production refuses the development provider |
| Abuse signals | Lockouts and rate-limit denials are audited (`auth.otp.*`). _Alerting on spikes: **deferred** to P4 monitoring_ |
| Session | After a successful verify: a mobile refresh token (keystore) or a web session cookie, per §3. The OTP challenge is deleted |
| Audit | Login success and lockouts are recorded (masked phone, request ID), never the code |

**Authorization after login:** an authenticated phone number grants **nothing by itself**. Parent data access requires an active `parent` membership in that school **and** a `guardian_links` row with `verified_at` set (verification by school staff during admission or linking). Every parent query is scoped to `student_id IN (verified links)` in the service layer, *and* RLS limits it to the school. Unverified links show the parent "Waiting for the school to confirm your child" with no student data.

## 4. Authorization (built in P1)

Every protected endpoint declares its permissions with `require(...)` (central registry `app/core/rbac.py`, mirrored and checked against `packages/types`). Permissions come from the server-side active context, not the client. A route-enumeration test fails if any non-public route answers without authentication (`test_rbac.py`). School admins cannot grant `platform_super_admin` or any role outside their permission (`can_grant`). A school in `approved` (setup pending) status grants its admins only `school.settings.manage`; suspended or archived schools deny every member. See [USER_ROLES_AND_PERMISSIONS.md](./USER_ROLES_AND_PERMISSIONS.md). Client-side permission checks shape the UI only.

## 5. Web and API protections

| Control | Status |
|---|---|
| Central error handler; no stack traces or internals in responses | **Built and tested** |
| Validation errors never echo submitted values (prevents PII leaking into logs and clients) | **Built and tested** |
| Request IDs (sanitised if client-supplied) on every response | **Built and tested** |
| Security headers: API `nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Cache-Control: no-store`; web `nosniff`, frame deny, referrer policy, `Permissions-Policy` | **Built** |
| Content-Security-Policy | **Baseline built** (TD-032): web + marketing same-origin script/connect/img/form, `object-src 'none'`, `base-uri 'self'`, `frame-ancestors 'none'`; API `default-src 'none'`. Verified: 0 CSP violations on key pages, E2E 20/20 under the production policy. **Nonce-based policy (no `'unsafe-inline'`) and violation reporting: required before production** |
| CORS allow-list from configuration; wildcard refused in production | **Built and tested** |
| Development credentials refused in production configuration | **Built and tested** |
| OpenAPI and docs disabled in production | **Built** |
| SQL only through SQLAlchemy parameter binding; raw SQL reviewed | Standard |
| HSTS from the API (staging and production), web and marketing; production refuses plain-http URLs | **Built** |
| Request size limits: 1 MiB, or 8 MiB for import preview | **Built and tested** |
| HTTPS termination at the load balancer | P4 |
| WAF and rate limiting at the edge | P4 |
| Authenticated web app marked `noindex` | **Built** |

## 6. Secure file handling (P2–P3)

> **M2 status:** student photos are stored in PostgreSQL (RLS), type-sniffed, ≤ 512 KB, with EXIF/XMP metadata stripped before storage and served `private, no-store` (TD-039). The S3 design below applies when object storage is introduced.

> **M3 status:** assignment files follow the same approach (TD-047). **They aren't scanned for malware**; see [M3_SECURITY_REVIEW.md](./academics/M3_SECURITY_REVIEW.md) §3.

Uploads go directly to S3 via short-lived pre-signed URLs, with server-side validation of content type, size limits and magic bytes. Objects are private with tenant-prefixed keys. Downloads use short-lived signed URLs after a permission check. Malware scanning runs before files are available. Image metadata (EXIF/GPS) is stripped. Student photos are **optional**.

## 7. QR attendance (P2)

> **Built in M2** as designed below, with these refinements: the token rotates every `qr_token_seconds` (default 30 s) and is derived from a per-session nonce (not stored); denials are audited; check-ins are rate-limited. Full design and residual risks: [security/ATTENDANCE_QR_SECURITY.md](./security/ATTENDANCE_QR_SECURITY.md), TD-037.

1. A teacher or admin starts a QR session for a specific attendance session. The server issues a token: `HMAC-SHA256(server_secret, school_id | session_id | nonce | expires_at)`, valid for **≤ 30 seconds**, rotating continuously on the displayed screen.
2. A student scans in the authenticated app. The request carries the token plus the student's session. The server verifies the signature, expiry, school, session state, that the student is enrolled in that section, and that the session is open.
3. **Replay protection:** nonces are short-lived and bound to the session; expired tokens are rejected.
4. **Duplicate prevention:** the `uq(school_id, session_id, student_id)` constraint on `attendance_records`, with idempotent handling.
5. Proxy-scanning mitigation: the teacher sees live scan counts against the roster and can override. Optional device binding is evaluated in P2. **No biometrics or location tracking.**
6. Every QR session start/stop and every manual override is written to `audit_events`.

## 8. Audit trail

Append-only `audit_events` (per school) and `platform_audit_events` with RLS, INSERT/SELECT-only grants **and** triggers that reject UPDATE/DELETE for every role including the owner (**built and tested**, `test_audit.py`). Requests refused for missing permission are recorded as `authz.denied`, at most once a minute per person and route. Failed sign-ins and denials are written in their own transaction so a rolled-back request cannot erase them. Entries carry outcome (`success`/`denied`/`failure`), actor role and request ID; metadata is filtered so passwords, codes and tokens can never be stored. It records who, what, when, from where (IP, request ID) and which entity, but never raw personal data. The audited actions are listed in USER_ROLES_AND_PERMISSIONS.md §5.

## 9. Privacy and DPDP Act 2023 alignment (Policy + P1–P3)

> This is an engineering interpretation, not legal advice. A legal review is required before the pilot holds real data.

- **Roles:** each school is the **Data Fiduciary**; SchoolOS acts as **Data Processor** under a written data processing agreement.
- **Verifiable parental consent** for processing children's data: **not built**. A consent record is required before real data. See [compliance/INDIA_DATA_PRIVACY_READINESS.md](./compliance/INDIA_DATA_PRIVACY_READINESS.md).
- **No tracking, behavioural monitoring or targeted advertising** directed at children. No ad SDKs or third-party analytics in student or parent surfaces.
- **Purpose limitation and data minimisation:** Aadhaar and other government identifiers are optional and collected only when a defined purpose requires them.
- **Data principal rights:** access, correction and erasure requests are handled through the school, with tooling in P4.
- **Breach notification:** an incident runbook with notification to affected schools and the Data Protection Board within prescribed timelines (P4).
- **Retention:** per-school configurable retention with sensible defaults (for example, operational records for the academic year plus N years, and longer where board or legal record-keeping requires). Deletion jobs are audited.
- **Data residency:** primary storage in AWS ap-south-1 (Mumbai).

## 10. Notifications

> **M3 status:** in-app academic notices are built, without marks or student names. Email is off by default. Push and quiet hours aren't built.

Notification content is minimised. Lock-screen pushes say "New update from <School>", not "<Child> was absent". Details are shown after unlocking the app. No marketing notifications. Quiet hours apply. SMS/WhatsApp providers are bound by data processing agreements. Phone numbers are never exposed to other parents.

## 11. Logging

JSON logs carry request IDs and **redact sensitive keys** (password, token, authorization, cookie, phone, email, aadhaar, otp) — **built**. No request bodies or query strings are logged. Log retention is limited and access-controlled.

## 12. Secrets and supply chain

- `SCHOOLOS_SECRET_KEY` (≥ 32 characters, not the development placeholder) is required in production; all token hashes, OTP MACs, CSRF values and TOTP encryption keys are derived from it with HMAC-based key separation. Rotating it invalidates sessions and outstanding links.
- No credentials in the repository. `.env*` files are gitignored; examples contain only development placeholders, which the API rejects in production.
- Production secrets live in AWS Secrets Manager and are injected at runtime.
- Lockfiles are committed (`pnpm-lock.yaml`, `uv.lock`); CI installs with frozen lockfiles; pnpm 11 supply-chain policy is on. `pnpm audit --audit-level high` and `pip-audit` run in CI (**built**, TD-031; passing on GitHub since PR #2). Local run 2026-12-14: pip-audit 0 known vulnerabilities; pnpm 5 moderate, all transitive in mobile build tooling. Dependabot and CodeQL are configured; actions are pinned to release commits.
- Containers run as a non-root user (**built** in `api.Dockerfile`).

## 13. Verification plan

Unit and integration tests for every control above; per-table RLS tests; authorization matrix tests (P1); OWASP ASVS L2 self-assessment and an external penetration test before production (P4).
