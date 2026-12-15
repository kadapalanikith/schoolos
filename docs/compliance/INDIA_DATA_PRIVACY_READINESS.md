# India data privacy readiness

**This is an engineering assessment, not legal advice. It does not claim that SchoolOS complies with any law.**
Checked on 2026-12-15 against the texts listed at the end.

## 1. The law and its dates

| Instrument | Status |
|---|---|
| Digital Personal Data Protection Act, 2023 (Act 22 of 2023) | Enacted; sections start on notified dates. Counsel should confirm which are in force |
| Digital Personal Data Protection Rules, 2025 | Notified in November 2025 |
| Rules 1, 2 and 17–21 | In force on publication |
| Rule 4 (consent managers) | One year after publication |
| Rules 3, 5–16, 22 and 23: notice, security, breach, retention, children | Eighteen months after publication, about **13 May 2027** |

Treat these as design requirements now. A school's records will still be held when the rules apply.

## 2. What matters most here

- **A child is anyone under 18** (s. 2(f)), so nearly every student is covered.
- **Verifiable parental consent** is required before processing a child's data (s. 9(1), rule 10).
- **No processing likely to harm a child's well-being** (s. 9(2)), and no tracking, behavioural monitoring or targeted advertising (s. 9(3)).
- **Schools have a limited exemption** from s. 9(1) and 9(3) (rule 12, Fourth Schedule). It covers tracking and behavioural monitoring
  for the school's educational activities or for the safety of enrolled children. Whether it removes the need for consent to keep ordinary records is a question for counsel.
- **Penalties** reach ₹250 crore for failing to take reasonable security safeguards, and ₹200 crore each for breach-notice and children's-data failures.

## 3. Readiness

| Requirement | Today | Gap |
|---|---|---|
| Security safeguards (rule 6) | School isolation in the database, role permissions, administrator MFA, masked contacts, audit trail, encryption enforced to the database and Redis in production | Hosting, encryption at rest, backups and log review do not exist yet |
| Logs kept one year (rules 6 and 8) | Audit trail is append-only; check-in addresses are erased after 400 days | Retention of server logs is undecided |
| Breach notice: people and Board without delay, details to the Board within 72 hours (rule 7) | Audit trail supports an investigation | No procedure, contacts or message templates |
| Parental consent (rule 10) | Guardians are verified by the school before access | **Consent is not recorded anywhere** |
| Notice and contact person (rules 3 and 9) | None | Needs text from the school and counsel |
| Access, correction, erasure | Staff can view and correct; students are deactivated, not erased | No export or erasure process |
| Minimum data | Photos are optional and stripped of location; no government ID, biometrics, advertising or analytics | Review free-text notes and leave reasons, which may contain health details |
| No tracking | No location or device tracking. QR check-in records time and network address | Any location or device check needs a privacy assessment first |
| Processor contracts | None signed | School, hosting, SMS and email agreements |

## 4. Questions for counsel

1. Does the educational exemption cover ordinary records and accounts, or only monitoring?
2. Is the school the data fiduciary and SchoolOS its processor for everything, including sign-in accounts shared between schools?
3. Which way of verifying a parent's consent is acceptable, and is a school's paper form enough?
4. How long must or may a school keep attendance, admission and leave records under state education rules?
5. Rule 8(3) sets a one-year minimum for some data and logs. Does it apply to an abandoned import preview, which expires after 24 hours and is then erased?
6. What should happen to a student's account and consent at 18?
7. Could the operator be named a significant data fiduciary?
8. Which sections of the Act are in force on the pilot's start date?

## 5. Before real data

Counsel's answers to questions 1–4, a signed agreement with the school, an approved notice, a consent record, a breach procedure with named
people, and the technical items in [the readiness report](../PHASE_M2_PRODUCTION_READINESS_REPORT.md) §9.

## Sources

- [DPDP Rules, 2025 (MeitY)](https://www.meity.gov.in/static/uploads/2025/11/53450e6e5dc0bfa85ebd78686cadad39.pdf)
- [DPDP Act, 2023 (MeitY)](https://www.meity.gov.in/static/uploads/2024/06/2bf1f0e9f04e6fb4f8fef35e82c42aa5.pdf)
- [Press Information Bureau note on the Rules](https://static.pib.gov.in/WriteReadData/specificdocs/documents/2025/nov/doc20251117695301.pdf)
- [Legal 500 overview](https://www.legal500.com/intelligence/india/privacy/a-closer-look-at-the-dpdp-rules-2025) (secondary; used only for the May 2027 date)
