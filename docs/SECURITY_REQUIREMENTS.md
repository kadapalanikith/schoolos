# Security and Privacy Requirements

SchoolOS processes **children's personal data and academic records**. Security is a product requirement, not a later hardening task.

Status legend: **Built** (implemented and tested in P0) · **P1–P4** (required in that phase) · **Policy** (organisational).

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
| Tenant derived from the authenticated membership; client-supplied `school_id` never trusted | Designed; enforced in P1 |
| PostgreSQL RLS (`ENABLE` + `FORCE`) on every tenant table; app role is non-owner and `NOBYPASSRLS` | **Built** |
| Fail closed: no tenant context means zero rows | **Built and tested** |
| Cross-tenant writes rejected by `WITH CHECK` | **Built and tested** |
| Tenant context transaction-scoped (no leakage across pooled connections) | **Built and tested** |
| Per-table cross-tenant tests for every new table | Required from P1 |
| Platform support access is time-limited, reason-logged and visible to the school | P1 |

## 3. Authentication and sessions (P1)

- Passwords hashed with **Argon2id** (OWASP-recommended parameters); minimum 8 characters; checked against a breached-password list; no composition rules.
- Login, OTP and reset endpoints rate-limited per IP and per account (Redis). Generic error messages (no account enumeration).
- **MFA (TOTP) required for platform admins and school admins.**
- Web sessions use opaque server-side session IDs in `HttpOnly; Secure; SameSite=Lax` cookies with CSRF protection for state-changing requests. Mobile uses short-lived access tokens plus a rotating refresh token in the OS keystore (`expo-secure-store`; storage module **built**).
- Only token **hashes** are stored server-side. Sessions can be revoked individually or all at once. Re-authentication is required for sensitive actions.
- Staff (school admins, teachers) and platform admins sign in with email or phone plus password (and MFA for admins). Parents use phone OTP (§3.1).

### 3.1 Parent authentication: phone number + OTP (decision approved 2026-12-14, TD-017; implementation P1)

**Flow:** the parent enters a phone number. `POST /auth/otp/request` responds the same way whatever the outcome. The parent enters the code. `POST /auth/otp/verify` returns a session. The server then loads the parent's memberships and **verified** guardian links.

| Control | Requirement |
|---|---|
| Phone format | Normalised to E.164 (`+91XXXXXXXXXX`) server-side before any lookup or rate-limit key |
| Code | 6 digits from a CSPRNG (`secrets.randbelow`); **single-use** |
| Expiry | **5 minutes** from issue; a new request invalidates the previous code |
| Storage | Only an **HMAC-SHA256(server_pepper, challenge_id \| code)** is stored, in Redis with a 5-minute TTL; never the plaintext code |
| Verification attempts | **Max 5 wrong attempts per code**, then the challenge is burned and a new code is required. Comparison is constant-time |
| Resend cooldown | **60 seconds** between codes to the same number |
| Rate limits (Redis, sliding window) | Per phone: 5 code requests per hour, 10 per day. Per IP: 20 requests per hour. Per phone verification failures: 10 per hour, then a 30-minute lock. Global circuit breaker on SMS spend |
| Enumeration prevention | `otp/request` **always** returns `202 {"status":"sent_if_eligible","retry_after":60}`, whether or not the number belongs to a parent, and an SMS is sent **only** if it matches an active parent membership. Response timing is equalised (constant minimum duration, SMS dispatch in the background worker). Verify failures always return the same `invalid_or_expired_code` error. Rate-limit responses are identical for known and unknown numbers |
| Logging | **OTP values are never logged**, traced, put in error reports or sent to analytics. Phone numbers are masked in logs (`+91******3210`); `otp`, `code` and `phone` are on the logger redaction list. The SMS body is never logged |
| Development | SMS goes to the development outbox (see `docs/integrations/SMS_PROVIDER_MSG91.md`); production refuses the development provider |
| Abuse signals | Failed-verify spikes and request floods emit security events and alerts |
| Session | After a successful verify: a mobile refresh token (keystore) or a web session cookie, per §3. The OTP challenge is deleted |
| Audit | Login success and lockouts are recorded (masked phone, request ID), never the code |

**Authorization after login:** an authenticated phone number grants **nothing by itself**. Parent data access requires an active `parent` membership in that school **and** a `guardian_links` row with `verified_at` set (verification by school staff during admission or linking). Every parent query is scoped to `student_id IN (verified links)` in the service layer, *and* RLS limits it to the school. Unverified links show the parent "Waiting for the school to confirm your child" with no student data.

## 4. Authorization (P1)

Permission and scope checks happen in the service layer for every endpoint, with deny-by-default routing tests. See [USER_ROLES_AND_PERMISSIONS.md](./USER_ROLES_AND_PERMISSIONS.md). Client-side permission checks shape the UI only.

## 5. Web and API protections

| Control | Status |
|---|---|
| Central error handler; no stack traces or internals in responses | **Built and tested** |
| Validation errors never echo submitted values (prevents PII leaking into logs and clients) | **Built and tested** |
| Request IDs (sanitised if client-supplied) on every response | **Built and tested** |
| Security headers: API `nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Cache-Control: no-store`; web `nosniff`, frame deny, referrer policy, `Permissions-Policy` | **Built** |
| Content-Security-Policy with nonces for the web app | P1 |
| CORS allow-list from configuration; wildcard refused in production | **Built and tested** |
| Development credentials refused in production configuration | **Built and tested** |
| OpenAPI and docs disabled in production | **Built** |
| SQL only through SQLAlchemy parameter binding; raw SQL reviewed | Standard |
| HTTPS everywhere, HSTS at the load balancer | P4 |
| WAF and rate limiting at the edge | P4 |
| Authenticated web app marked `noindex` | **Built** |

## 6. Secure file handling (P2–P3)

Uploads go directly to S3 via short-lived pre-signed URLs, with server-side validation of content type, size limits and magic bytes. Objects are private with tenant-prefixed keys. Downloads use short-lived signed URLs after a permission check. Malware scanning runs before files are available. Image metadata (EXIF/GPS) is stripped. Student photos are **optional**.

## 7. QR attendance (P2)

1. A teacher or admin starts a QR session for a specific attendance session. The server issues a token: `HMAC-SHA256(server_secret, school_id | session_id | nonce | expires_at)`, valid for **≤ 30 seconds**, rotating continuously on the displayed screen.
2. A student scans in the authenticated app. The request carries the token plus the student's session. The server verifies the signature, expiry, school, session state, that the student is enrolled in that section, and that the session is open.
3. **Replay protection:** nonces are short-lived and bound to the session; expired tokens are rejected.
4. **Duplicate prevention:** the `uq(school_id, session_id, student_id)` constraint on `attendance_records`, with idempotent handling.
5. Proxy-scanning mitigation: the teacher sees live scan counts against the roster and can override. Optional device binding is evaluated in P2. **No biometrics or location tracking.**
6. Every QR session start/stop and every manual override is written to `audit_events`.

## 8. Audit trail

Append-only `audit_events` with RLS and an INSERT/SELECT-only grant (**built and tested**). It records who, what, when, from where (IP, request ID) and which entity, but never raw personal data. The audited actions are listed in USER_ROLES_AND_PERMISSIONS.md §5.

## 9. Privacy and DPDP Act 2023 alignment (Policy + P1–P3)

> This is an engineering interpretation, not legal advice. A legal review is required before the pilot holds real data.

- **Roles:** each school is the **Data Fiduciary**; SchoolOS acts as **Data Processor** under a written data processing agreement.
- **Verifiable parental consent** for processing children's data: the `consents` table records purpose, timestamp, method and evidence; withdrawal is honoured.
- **No tracking, behavioural monitoring or targeted advertising** directed at children. No ad SDKs or third-party analytics in student or parent surfaces.
- **Purpose limitation and data minimisation:** Aadhaar and other government identifiers are optional and collected only when a defined purpose requires them.
- **Data principal rights:** access, correction and erasure requests are handled through the school, with tooling in P4.
- **Breach notification:** an incident runbook with notification to affected schools and the Data Protection Board within prescribed timelines (P4).
- **Retention:** per-school configurable retention with sensible defaults (for example, operational records for the academic year plus N years, and longer where board or legal record-keeping requires). Deletion jobs are audited.
- **Data residency:** primary storage in AWS ap-south-1 (Mumbai).

## 10. Notifications

Notification content is minimised. Lock-screen pushes say "New update from <School>", not "<Child> was absent". Details are shown after unlocking the app. No marketing notifications. Quiet hours apply. SMS/WhatsApp providers are bound by data processing agreements. Phone numbers are never exposed to other parents.

## 11. Logging

JSON logs carry request IDs and **redact sensitive keys** (password, token, authorization, cookie, phone, email, aadhaar, otp) — **built**. No request bodies or query strings are logged. Log retention is limited and access-controlled.

## 12. Secrets and supply chain

- No credentials in the repository. `.env*` files are gitignored; examples contain only development placeholders, which the API rejects in production.
- Production secrets live in AWS Secrets Manager and are injected at runtime.
- Lockfiles are committed (`pnpm-lock.yaml`, `uv.lock`); CI installs with frozen lockfiles; pnpm 11 supply-chain policy is on. Dependabot or Renovate and `pip-audit`/`pnpm audit` run in CI (P1).
- Containers run as a non-root user (**built** in `api.Dockerfile`).

## 13. Verification plan

Unit and integration tests for every control above; per-table RLS tests; authorization matrix tests (P1); OWASP ASVS L2 self-assessment and an external penetration test before production (P4).
