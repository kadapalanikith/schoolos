# Security Hardening Report (M5)

**Date:** 2026-12-25 · **Branch:** `feat/m5-intelligence-security-launch`

## 1. Security Controls Added & Verified in M5

1. **Nonce-based Content Security Policy (Workstream B3):**
   - Replaced static `'unsafe-inline'` `script-src` in `apps/web/next.config.ts` with per-request 128-bit cryptographic nonce middleware (`apps/web/src/middleware.ts`) emitting `script-src 'self' 'nonce-<nonce>' 'strict-dynamic'`.
   - Updated `apps/web/src/app/layout.tsx` to read `x-nonce` via `await headers()` and attach `nonce={nonce}` to the inline theme script.
   - Added `includeSubDomains` to HSTS; preserved `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy`, `Permissions-Policy`, and `Cross-Origin-Opener-Policy`.
2. **Step-up Re-authentication & Breached-Password Screening (Workstream B1):**
   - Added `sessions.last_reauth_at` (migration `0008`), `POST /api/v1/auth/reauthenticate` (password or TOTP verification), and `require_recent_auth()` dependency (`apps/api/app/auth/principal.py`).
   - Added `apps/api/app/auth/breached_passwords.py`: always-on offline denylist + opt-in privacy-preserving HIBP k-anonymity range check (5-char SHA-1 prefix only, `Add-Padding: true`).
3. **Multi-Tenant Isolation Verification (Workstream B2):**
   - Migration `0008` enables `FORCE ROW LEVEL SECURITY` and `tenant_isolation` policies on all 4 new tables (`stored_objects`, `file_download_audits`, `guardian_consents`, `privacy_requests`), bringing the platform total to **91/91** tenant tables with `FORCE RLS` (verified post-restore on PostgreSQL 17).
   - `schoolos_app` confirmed `rolsuper = f, rolbypassrls = f`; `file_download_audits` granted `SELECT, INSERT` only (append-only).
   - Adversarial cross-tenant tests verify School B receives `404` on School A's stored objects, download URLs, and privacy requests, and zero cross-school data on intelligence endpoints.
   - **Audit fix (same-school attachment authorization):** Added object-level role/ownership authorization in `apps/api/app/api/v1/attachments.py` so students and parents in the same school cannot view or download admin-uploaded `StoredObject` rows (`403` + `denied_permission` logged to `file_download_audits`), with regression coverage in `test_m5_security_storage_privacy.py`.
4. **Automated Security Scanning & SBOM (Workstream B5):**
   - Added `.github/workflows/security.yml`: Gitleaks secret scanning, Trivy IaC & container image scanning, and CycloneDX SBOM generation via Anchore Syft. Validated `ci.yml`, `codeql.yml`, and `security.yml` locally with `actionlint` (0 errors).
   - Verified live `pnpm audit --json` + `pip-audit --format json` through `scripts/security/evaluate_dependency_audit.mjs`: passes on `2026-12-25` (`blocking=0, excepted=3, moderate_npm=9`) and **fails closed** on `2027-01-06` (`EXIT=1`, `blocking=1` for expired `CVE-2026-137940`).

## 2. Dependency Exception Audit (Workstream B6 — Verified 2026-12-25)

| Advisory | Package | Current Version | Upstream Status (2026-12-25) | Expiry Date | Action |
|---|---|---|---|---|---|
| `CVE-2026-137940` | `pillow` (PyPI) | `13.0.0` | Latest published on PyPI is still `13.0.0` (`13.1.0` not yet released) | `2027-01-05` | Kept unexpired; **NOT extended**. Upgrade immediately upon PyPI release. |
| `GHSA-67qx-9g9r-35qr` | `domutils` (npm via `react-native-svg`) | `3.2.2` | `react-native-svg@15.16.2` still requires `css-select@^5.1.0` | `2027-01-31` | Kept unexpired; **NOT extended**. Upgrade when compatible `react-native-svg` ships. |
| `GHSA-42h4-gpjh-8xhf` | `domutils` (npm via `react-native-svg`) | `3.2.2` | Same transitive chain (`react-native-svg@15.16.2`) | `2027-01-31` | Kept unexpired; **NOT extended**. |

> [!WARNING]
> `CVE-2026-137940` (Pillow) expires on **2027-01-05** (11 days from 2026-12-25). If Pillow `>= 13.1.0` is not published by then, CI will fail closed and require explicit renewed project-owner approval or remediation.
