# SchoolOS Threat Model (M0–M5 Fresh Assessment)

**Date:** 2026-12-25 · **Scope:** Complete M0–M5 platform (API, Web, Marketing, Mobile, Worker, PostgreSQL, Redis, Object Storage, Integrations).

## 1. Critical Assets

1. **Children's personal & academic records** (profiles, attendance, marks, report cards, photos, guardian links).
2. **Financial integrity** (append-only `fee_ledger_entries`, issued invoices, payments, refunds, daily close reconciliations).
3. **Authentication & session material** (Argon2id password hashes, TOTP secrets, session cookies, mobile rotating refresh tokens, CSRF tokens).
4. **Tenant isolation boundary** (strict zero cross-school visibility across all 91 RLS-enforced tables).
5. **Communication & payment provider credentials** (MSG91, Meta WhatsApp, Amazon SES, Razorpay merchant keys).

## 2. STRIDE Threat Matrix & Controls

| Threat | Attack Vector | Implemented Control | Status |
|---|---|---|---|
| **Spoofing** | Credential stuffing / breached passwords | Argon2id hashing, rate limiting, MFA enforced for `platform_super_admin`, `school_admin`, `accountant`, local breached-password denylist + HIBP k-anonymity check (`breached_passwords.py`), step-up re-auth (`require_recent_auth`) | ✅ Implemented & tested |
| **Tampering** | Ledger / invoice / published result alteration | Append-only DB grants (`schoolos_app` lacks UPDATE/DELETE on ledger, allocations, receipts, audit, download audits) + PostgreSQL immutability triggers | ✅ Implemented & tested |
| **Tampering (Web)** | Stored/Reflected XSS stealing session or invoking actions | HttpOnly cookies, per-request 128-bit cryptographic nonce CSP (`script-src 'self' 'nonce-...' 'strict-dynamic'`), `X-Content-Type-Options: nosniff` | ✅ Implemented & built |
| **Repudiation** | Disputed fee approvals, data exports, or file downloads | Append-only `audit_events`, `platform_audit_events`, `file_download_audits`, `announcement_events`, `marks_history` with actor, role, IP, request/correlation ID | ✅ Implemented & tested |
| **Info Disclosure** | Cross-school data leak via ID guessing or ORM bug | `FORCE ROW LEVEL SECURITY` on all 91 tenant tables, non-owner `schoolos_app` (`NOSUPERUSER NOBYPASSRLS`), composite `(school_id, ...)` FKs, server-side Principal school binding | ✅ Verified via adversarial tests |
| **Info Disclosure** | Sensitive PII/secrets in logs or error tracebacks | `JsonFormatter` redacts sensitive keys (`password`, `token`, `secret`, `phone`, `email`, `otp`, `aadhaar`, etc.) and scrubs PostgreSQL `DETAIL` & Pydantic `input_value` | ✅ Implemented & tested |
| **Malicious Uploads** | Malware, polyglots, path traversal, EXIF GPS leaks | Magic-byte MIME sniffing, EXIF stripping, AES-256-GCM encrypted object storage, path-traversal validation, quarantine lifecycle (`uploaded -> quarantined -> scanning -> clean`), fail-closed ClamAV/signature scanning, short-lived HMAC signed download URLs | ✅ Implemented; ClamAV daemon deployment pending hosted infra |
| **Denial of Service** | Upload bombs, SMS wallet draining, slow queries | Strict body size limits (`RequestContextMiddleware`), Redis rate limiters, global + notice-separated SMS/WhatsApp budgets, `db_statement_timeout_ms=15000`, M5 analytical indexes | ✅ Implemented & tested |
| **SSRF** | Malicious webhook certificate URLs (SNS) | Strict HTTPS + AWS `sns.<region>.amazonaws.com` hostname allow-list in SNS verifier | ✅ Verified in M4/M5 |

## 3. Residual Risks & External Blockers

1. **ClamAV daemon in production:** Local dev/CI uses `SignatureScanner` (catches EICAR, PE/ELF/Mach-O, scripts); production requires deploying a managed/sidecar `clamd` service with fresh virus definitions (`SCHOOLOS_MALWARE_SCANNER=clamav`).
2. **Independent Penetration Test:** No external third-party penetration test has been performed yet (mandatory Gate B blocker).
3. **Temporary Dependency Exceptions:** 3 narrowly scoped, owner-approved exceptions remain active (`CVE-2026-137940` Pillow 13.0.0 expiring `2027-01-05`; `GHSA-67qx-9g9r-35qr` & `GHSA-42h4-gpjh-8xhf` domutils 3.2.2 expiring `2027-01-31`). Upstream fixes are not yet released as of `2026-12-25`.
