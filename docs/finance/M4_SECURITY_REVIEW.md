# M4 Security, Privacy & Compliance Review

**Date:** 2026-12-24 · **Scope:** M4 Finance & Communication OS (`feat/m4-finance-communications`, migration `0007`)  
**Continues from:** [M2 Production Readiness Report](../PHASE_M2_PRODUCTION_READINESS_REPORT.md) · [M3 Security Review](../academics/M3_SECURITY_REVIEW.md) · [India Data Privacy Readiness](../compliance/INDIA_DATA_PRIVACY_READINESS.md)

> [!CAUTION]
> **Verdict: NOT safe for real student, parent, or financial data yet.**  
> M4 enforces strong application- and database-level tenant isolation, financial immutability, webhook authentication, and notification privacy. However, this is an internal engineering review — not an independent penetration test or legal audit — and the production blockers in §4 remain open.

## 1. Security Verification Summary

| Domain | Controls Verified | Evidence |
|---|---|---|
| **Tenant isolation (32 new tables)** | `FORCE ROW LEVEL SECURITY` + composite `(school_id, ...)` foreign keys on all 32 tables; runtime role `schoolos_app` cannot bypass RLS; School B receives `404` on School A invoices, payments, receipts, statements, announcements, conversations, and files | `test_m4_isolation.py`; E2E step 22 |
| **Role & scope authorization** | New `accountant` role requires TOTP MFA; cannot activate plans or approve concessions/credits/refunds (`403`); optional `second_approver` four-eyes check; teachers blocked from all finance endpoints (`403`); students have no direct messaging and see fees only if `students_see_fees=true`; parents see only verified linked children | `test_rbac.py`, `test_m4_isolation.py`; E2E steps 3, 5, 7, 13, 18, 21 |
| **Financial integrity** | Integer minor units only; `fee_accounts` row lock serializes mutations; append-only triggers on ledger/allocations/receipts/lines/reconciliations; immutable issued invoices & confirmed payments; idempotency keys & unique provider payment IDs | `test_m4_billing.py`, `test_m4_ledger.py`; E2E steps 6–14 |
| **Payment & webhook security** | Hosted checkout only (no card/CVV/UPI PIN ever touches SchoolOS); raw-body HMAC-SHA256 verification; `payment_events` replay/duplicate table; 256 KB body cap & rate limits; browser redirect never confirms payment; `SCHOOLOS_PAYMENTS_LIVE_ENABLED=false` refused outside production | `test_m4_gateway.py`; E2E steps 8–11 |
| **Communication safety** | Teachers can only message verified guardians of students in their assigned classes; students cannot privately message adults; attachments type-sniffed, size-limited, metadata-stripped, access-controlled (`404` cross-tenant/unauthorized) | `test_m4_communication.py`; E2E steps 15–18 |
| **Export safety** | CSV formula-injection neutralization (`= + - @ \t \r`); PDFs served `private, no-store`, `nosniff`, `401` when signed out | `test_m4_isolation.py`; E2E steps 14, 22 |

## 2. Privacy & Compliance Evaluation (DPDP Act 2023 & Financial Regulations)

| Area | Current State in M4 | Remaining Operational / Legal Requirement |
|---|---|---|
| **Children's data minimization** | Student portal hides family financial history unless school explicitly enables `students_see_fees`; students are excluded from parent–staff messaging threads; payment provider notes contain only opaque UUIDs (no student names/classes). | Legal review of verifiable parental consent under DPDP Act §9 before onboarding any minor's real data. |
| **Parent consent & communication preferences** | `contact_preferences` records explicit per-channel opt-in/opt-out (`email`, `sms`, `whatsapp`) with `consent_version` (`2026-12`) and timestamp; WhatsApp requires explicit opt-in and uses approved templates only. | Legal sign-off on consent notice wording, regional language availability, and withdrawal workflows. |
| **Payment data handling** | Zero storage of PAN/card numbers, CVV, UPI PINs, or bank credentials. Gateway API secrets encrypted at rest using `SCHOOLOS_SECRET_KEY`. | Secret manager integration (KMS/Vault), key rotation runbook, and PCI-DSS SAQ-A attestation with the chosen gateway. |
| **Financial record retention** | Ledger entries, invoices, receipts, adjustments, refunds, and reconciliations are immutable and append-only. | Define statutory retention schedule with Indian chartered accountant / legal counsel (typically 8 financial years under Income Tax Act / GST rules) and reconcile with DPDP erasure requests. |
| **Notification privacy** | Outbound SMS, WhatsApp, and email templates (`TEMPLATES`) allow **only** `{school}` — never student names, marks, fee amounts, phone numbers, or sensitive details. Recipients are directed to sign into the authenticated portal. | Periodic audit of any future templates added to DLT/Meta to preserve this invariant. |
| **Attachment security & malware scanning** | Files are type-sniffed from magic bytes, size-capped, stripped of image EXIF/XMP metadata, stored in PostgreSQL under RLS, and served as `attachment` with `nosniff`. | **Medium finding (carried from M3):** No antivirus/malware scanning pipeline and files are stored in PostgreSQL rather than encrypted object storage. Required before production pilot. |
| **Vendor & payment-provider data access** | Provider adapters (Razorpay, MSG91, Meta WhatsApp Cloud, Amazon SES) transmit only minimal required fields (order ID, amount, destination phone/email, approved template ID). | Execute Data Processing Agreements (DPAs) with each production vendor prior to live use. |
| **Auditability & breach handling** | Every financial approval, manual payment, refund, announcement publication, and permission denial writes an append-only audit log entry. | Production SIEM/log shipping, alerting, and CERT-In 6-hour incident reporting runbook remain P4 work. |

## 3. Open Findings Summary

- **Critical / High:** 0 known unresolved.
- **Medium (pre-production blockers):**
  1. No malware scanning on uploaded communication/academic attachments; stored in PostgreSQL rather than object storage.
  2. Live payment gateway (Razorpay), SMS (MSG91), WhatsApp (Meta Cloud), and Email (Amazon SES) are contract-tested against mocks only — not verified against live vendor accounts.
  3. Mobile app flows have not been executed on a physical device or emulator.
  4. Nonce-based CSP, KMS secret management, DPDP legal sign-off, statutory financial retention policy, and external penetration testing remain open before real data.
