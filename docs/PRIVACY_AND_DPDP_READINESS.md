# Privacy & DPDP Act Readiness Assessment (Workstream J)

**Date:** 2026-12-25 · **Status:** Engineering capabilities implemented; **NOT legally certified or DPDP-compliant without independent qualified legal counsel sign-off.**

## 1. Current Indian Legal Framework (Verified December 2026)

Per MeitY official notifications:
- **DPDP Act, 2023** received assent in August 2023.
- **Digital Personal Data Protection Rules, 2025** were officially notified on **November 13–14, 2025** with staggered commencement:
  - **Effective Nov 2025:** Rules 1–2 (definitions) and Rules 17–21 (Data Protection Board of India establishment).
  - **Effective Nov 13, 2026 (in force):** Rule 4 (Consent Managers framework).
  - **Effective May 13, 2027:** Core Data Fiduciary obligations — itemized Consent Notices (Rule 3), reasonable security safeguards, breach notification (Rule 7), retention/erasure (Rule 8), and **verifiable parental consent for children's data (Rule 10)**.

## 2. Role Allocation (Requires Counsel Confirmation in DPA)

- **School (e.g., Sri Balmiki High School):** Primary **Data Fiduciary** determining purposes and means of processing student, parent, and staff records.
- **SchoolOS Platform:** **Data Processor** processing data strictly on documented school instructions under a signed Data Processing Agreement (DPA).

## 3. Technical Capabilities Implemented in M5

| Requirement | Implementation | Status |
|---|---|---|
| Verifiable Parental Consent (Rule 10) | `guardian_consents` table (migration `0008`, `FORCE RLS`) + `GET/POST /api/v1/me/consents` bound to verified guardian-child links & OTP/link verification method, policy version, timestamp, IP, withdrawal support, audit log | ✅ Implemented & tested |
| Data Principal Access Export | `GET /api/v1/me/privacy-export` (structured JSON of account, verified children, consents; audited) | ✅ Implemented & tested |
| Correction, Erasure & Grievance Workflow | `privacy_requests` table (`FORCE RLS`) + `GET/POST /api/v1/me/privacy-requests` + admin queue `GET/PATCH /api/v1/school/privacy-requests` (30-day SLA tracking, step-up re-auth required) | ✅ Implemented & tested |
| Purpose Limitation & Data Minimization | Outbound SMS/WhatsApp templates contain `{school}` only (zero child names/marks/amounts); logs redact all PII/secrets | ✅ Implemented & tested |
| Security Safeguards & Auditability | Encryption in transit & at rest (RDS KMS, S3 KMS, AES-256-GCM), `FORCE RLS`, append-only audit & download logs | ✅ Implemented & tested |
| Child Safety (No Profiling / Ads) | Zero behavioral tracking, zero targeted advertising, zero opaque AI student risk scores | ✅ Enforced by design |

## 4. Legal Questions Requiring Qualified Counsel Sign-Off (Gate B Blockers)

1. Confirm whether school-verified guardian identity (`verified_guardian_link` + phone OTP) satisfies Rule 10 verifiable parental consent for Indian educational institutions, or whether DigiLocker/token-based age-gating is additionally required.
2. Define statutory retention schedules for Indian school admission registers, academic transcripts, and financial/tax ledgers (Income Tax Act / state education board rules) vs DPDP Rule 8 erasure requests.
3. Approve final Privacy Notice text (English + Telugu/regional language), School-Platform DPA, and sub-processor disclosures (AWS, Razorpay, MSG91, Meta).
4. Designate the Data Protection Officer / Grievance Officer contact details published in the notice.
