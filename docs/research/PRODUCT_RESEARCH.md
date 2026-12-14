# SchoolOS — Product Research

**Date:** 2026-12-14
**Scope:** Indian K-12 school operations, starting with a private high school pilot in Andhra Pradesh (Telugu/English, State Board AP SSC).
**Method note:** This is desk research. Most of it comes from web-search result summaries. One page was read in full, an SCC Online summary of the DPDP Rules. Figures marked *(secondary)* come from news, blog or vendor pages rather than primary sources. Check those before using them in contracts, compliance documents or marketing. Where a source could not be found, this document says so.

---

## 1. School-management software landscape

- **Global incumbents are built around a student information system (SIS)** and sell modules on top: enrollment, grades, attendance and parent portals. PowerSchool (US districts) and Veracross (private and independent schools) are typical. Reviewers' main complaints about both are a steep learning curve and complexity ([G2 PowerSchool SIS](https://g2.com/products/powerschool-sis/reviews); [G2 Veracross](https://www.g2.com/products/Veracross/reviews)).
- **Communication-first tools** such as ClassDojo, and **classroom tools** such as Google Classroom (free with Google Workspace for Education Fundamentals), compete for teacher and parent attention without being school ERPs ([Google Classroom editions](https://edu.google.com/intl/en_in/workspace-for-education/products/classroom/editions/); [Google support](https://support.google.com/edu/classroom/answer/6025224)).
- **The Indian market is crowded with ERP vendors**: Entab CampusCare, Fedena, MyClassboard, Teachmint, Edunext and many smaller ones. Public reviews are sparse (often fewer than 25 per product), so independent quality signals are weak ([SourceForge India school ERP list](https://sourceforge.net/software/school-erp/india/)). See `COMPETITOR_ANALYSIS.md`.
- **Security incidents shape what buyers trust.** In the December 2024 PowerSchool breach, attackers used stolen credentials and a support export tool to take student and teacher tables ([TechTarget](https://www.techtarget.com/whatis/feature/PowerSchool-data-breach-Explaining-how-it-happened); [TechCrunch](https://techcrunch.com/2025/01/08/edtech-giant-powerschool-says-hackers-accessed-personal-data-of-students-and-teachers/)). In Blackbaud's 2020 ransomware incident, which affected more than 13,000 customers, the FTC said a lack of encryption and retention of unnecessary data made the breach worse ([FTC](https://ftc.gov/news-events/news/press-releases/2024/05/ftc-finalizes-order-blackbaud-related-allegations-firms-security-failures-led-data-breach); [The Register](https://www.theregister.com/security/2024/02/02/ftc-to-blackbaud-were-not-gonna-fine-you-but-do-better/563257)).

## 2. Administrative workflows in Indian K-12 schools

### 2.1 Admissions and the student master record
- **UDISE+** is the national school data system. Since 2022-23 it has collected **individual student-wise data** instead of school-level aggregates ([UDISE+ 2024-25 analysis, Arun C. Mehta](https://educationforallinindia.com/analysis-of-udise-2024-25-data-by-prof-arun-c-mehta/)). Schools maintain student records in its Student Database Management System (SDMS).
- **Aadhaar:** one commentary on the 2024-25 cycle says new-student entry required Aadhaar, and that a separate form was introduced for students without one ([educationforallinindia](https://educationforallinindia.com/udiseplus-2024-25-form-for-adding-new-students-without-aadhaar/)) *(secondary)*. Another describes Aadhaar seeding as voluntary ([educationforallinindia](https://educationforallinindia.com/aadhaar-seeding-in-udise-2025-26-what-90-2-coverage-means-for-governance/)). The rule is unclear and needs checking with the district MIS coordinator.
- **APAAR ID** (the "One Nation One Student ID"): schools generate it through an APAAR module in UDISE+ after verifying details and collecting **parental consent** ([NCERT/CIET training deck](https://ciet.ncert.gov.in/storage/app/public/files/17/Workshop_and_training_files/dith/day1.pdf)). NCERT has reportedly clarified that APAAR is **not mandatory for admission** ([educationforallinindia](https://educationforallinindia.com/apaar-id-not-mandatory-for-school-admissions-ncert-clarification-parental-hardships-court-victory-revised-consent-form/)) *(secondary)*.
- **Implication:** SchoolOS should store PEN, APAAR ID and UDISE-aligned fields as optional, validated fields, and export them in a UDISE-friendly format. It should **not** make Aadhaar mandatory.

### 2.2 Board requirements (AP SSC and CBSE)
- **AP SSC (BSE AP):** headmasters submit Class 10 **nominal rolls** online. Guides describe pulling student data verified in UDISE+ and paying exam fees only through the school login on bse.ap.gov.in ([apteacher.net](https://www.apteacher.net/?p=6052); [Careers360](https://news.careers360.com/bseap-releases-ap-ssc-2027-fee-schedule-late-fee-up-rs-500-board-exams)) *(secondary; check the official circular)*. Private-school login procedure was not found.
- **CBSE:** a 2018 circular required affiliated schools to **publish issued TCs on their websites** so admitting schools can verify them ([amarujala report](https://results.amarujala.com/admission/admission-diary/now-get-online-tc-on-board-s-official-website)). A CBSE circular dated 31 Oct 2025 covers countersigning TCs and TC registers ([CBSE PDF](https://www.cbse.gov.in/cbsenew/documents/Subject_Reminder_practice_countersigning_Transfer_Certificates_03112025_HINDI.pdf)). Only the title was seen; the contents were not read.
- **Implication:** the data model must be board-agnostic (configurable grading schemes, subject combinations and report-card templates per board). It needs exports for nominal-roll preparation rather than direct integration, since no public APIs were found.

### 2.3 Transfer certificates (TC)
- A TC (with APAAR ID or PEN) follows the student to the new school's UDISE+ coordinator ([educationforallinindia guidance](https://educationforallinindia.com/guidance-note-for-udise-2025-26-addressing-school-closures-mergers-and-upgrades/)).
- **Implication:** generate TCs from the student record with a serial-numbered **TC register**, a verification QR or URL, and a fee and library clearance checklist. The format must be configurable per board and state because templates differ. No official AP template was found.

### 2.4 Attendance registers
- Andhra Pradesh's own government-school systems show how hard app-based attendance is in practice. Teacher face-recognition attendance met **network glitches** and union opposition ([Hans India](https://www.thehansindia.com/andhra-pradesh/andhra-pradesh-network-glitches-mar-teachers-attendance-758199); [ThePrint](https://theprint.in/india/governance/efficiency-vs-privacy-threat-andhra-govt-employees-spar-over-facial-recognition-attendance-app/1352076)). The department later **enabled offline attendance** ([inkl/The Hindu](https://inkl.com/news/andhra-pradesh-school-education-department-enables-provision-for-offline-attendance-of-teachers-on-app)).
- **Implication:** attendance must work offline first. Biometric or face attendance should stay out of the MVP for privacy, union and connectivity reasons. QR attendance should be optional and must never be the only path.

### 2.5 Fee collection, including UPI
- In October 2025 the Ministry of Education wrote to States and UTs urging **UPI-based school fee collection**, citing transparency and audit trails ([Business Today](https://www.businesstoday.in/india/story/upi-to-simplify-school-fee-payments-education-ministry-pushes-digital-transformation-drive-497842-2025-10-11); [Tribune](https://www.tribuneindia.com/news/india/education-ministry-urges-states-to-adopt-upi-to-modernise-school-fee-collection-boost-transparency)).
- Claims about education-specific UPI limits (₹5 lakh) and AutoPay for fees come from a non-primary blog ([Billcut](https://www.billcut.com/blogs/upi-for-schools-and-fees-whats-changing)). They are **unverified**.
- **AP fee regulation:** the AP School Education Regulatory and Monitoring Commission (2019 Act) has fixed private-school fee structures. It also told schools not to demand full fees at once, not to bar students from class over dues, and not to withhold results ([inkl](https://www.inkl.com/news/schools-told-to-follow-court-order-on-fees); [Careers360](https://news.careers360.com/andhra-pradesh-government-fixes-school-intermediate-college-fee/amp)). These reports date from 2019–2023, so the commission's current status is unconfirmed.
- **Implication:** support instalments and partial payments, UPI (intent or QR through a payment gateway) plus cash and cheque receipts, and printable and WhatsApp-shareable receipts. Fee dues must never be technically linked to blocking attendance, report cards or results.

## 3. Teacher pain points
- **Non-teaching load is real but unevenly measured.** An Accountability Initiative study across four states found about 38% of teacher time going to school management and departmental activities ([Accountability India](https://accountabilityindia.in/blog/relooking-non-teaching-roles-of-government-school-teachers/)). A survey of about 200 Delhi teachers found they could teach for less than half their school time ([ThePrint](https://theprint.in/opinion/why-delhis-government-school-teachers-feel-they-are-not-doing-the-job-they-were-hired-for/254061)).
- **Fragmentation hurts as much as volume.** The Delhi work notes that admin tasks are scattered through the day, which is a key driver of feeling "bogged down" ([Scroll](https://scroll.in/article/1083340/policy-scholar-yamini-aiyars-new-book-shows-what-it-means-to-be-a-delhi-government-school-teacher)).
- These studies cover **government** teachers. No comparable data was found for private-school teachers, and no study was found quantifying minutes per attendance roll call or marks entry. Those should be measured in the pilot.
- **Data re-entry.** The same student data goes into UDISE+, board portals and school registers. Reviewers of Indian ERPs complain about confusing navigation across modules ([Capterra Teachmint](https://capterra.com/p/163105/Teachmint/reviews/)).
- **Implication:** take attendance in one screen, mark by exception ("all present, tap absentees") in under 60 seconds. Marks entry should be a grid with keyboard and numeric-pad flow, offline drafts and validation against maximum marks. Each record should be entered once and exported many times.

## 4. Parent communication
- **WhatsApp is the default channel.** WhatsApp has over 3 billion monthly users globally (reported from Meta's Q1 2025 earnings call; [gcn.com](https://gcn.com/?p=20683), secondary). India estimates range from about 530 to 850 million depending on the source and metric ([Statista](https://www.statista.com/statistics/1146773/whatsapp-users-in-india/); [Search Engine Land](https://searchengineland.com/guide/whatsapp-users)). No official Meta India figure was found.
- A startup survey of more than 10,000 parents reported that **90% of schools relied on SMS or WhatsApp even where they had an ERP** ([YourStory](https://yourstory.com/2020/07/delhi-startup-whatsapp-parent-teacher-communication-edtech)) *(vendor survey)*. Critics note that school WhatsApp groups **expose every parent's phone number** and are hard to moderate ([Medium/Illumine](https://medium.com/illumine/are-parents-whatsapp-groups-harming-your-school-f8ef905f8f74); [Daily Pioneer](https://dailypioneer.com/opinion/how-school-groups-are-fueling-parenting-anxiety)).
- **Language:** Google–KPMG (2017) found that 68% of Indian-language internet users consider local-language content more reliable than English. It also found that limited language support was the top barrier to adopting online services ([KPMG](https://assets.kpmg.com/content/dam/kpmg/in/pdf/2017/04/Indian-languages-Defining-Indias-Internet.pdf)). The data is old and no Telugu-specific figure was found, but the direction is clear.
- **Implication:** in-app notices are the system of record. Delivery goes over WhatsApp (Business API templates), SMS fallback and push notifications, with one-tap acknowledgement. The Telugu/English toggle covers the UI and notice templates. Parents' numbers are never shown to other parents, and there are quiet hours.

## 5. Student usability
- Students in this segment often share a parent's phone. Google Classroom accounts and logins assume one device per person ([Google support](https://support.google.com/edu/classroom/answer/6025224)).
- **Implication:** support **multiple children and roles on one phone** with quick profile switching. Student views should be read-mostly (timetable, homework, marks, notices) and readable on 5-inch screens. Use large tap targets, icons alongside text, and no dense tables.

## 6. Mobile-first operations
- **Android holds roughly 92–94% of India's mobile OS share** in 2026 StatCounter snapshots ([StatCounter](https://gs.statcounter.com/os-market-share/mobile/india)).
- **Entry-level phones are a growing share.** IDC reports that the sub-US$100 segment grew to 16% of 152 million shipments in 2025 ([IDC](https://www.idc.com/resource-center/press-releases/india-smartphone-market-2025-2026/)). Counterpoint reports premiumisation in parallel ([GSMArena/Counterpoint](https://www.gsmarena.com/counterpoint_1_in_5_smartphones_shipped_in_india_in_2025_were_premium_models-news-71366.php)). The installed base, especially among parents, includes many low-RAM, older-OS devices. No reliable RAM-distribution data was found.
- **Implication:** Android first, on Expo, with a small APK or AAB and a cold start under about 3 s on a low-end device. Support reasonably old Android versions (exact floor to be set from pilot device survey). Provide a PWA or web fallback for parents who will not install apps.

## 7. Low bandwidth and intermittent connectivity
- **School internet:** UDISE+ 2024-25 reports 63.5% of schools with internet, 58.6% of government schools against 77.1% of private schools. 2025-26 reports 67.4% ([PIB](https://pib.gov.in/PressReleasePage.aspx?PRID=2161543); [educationforallinindia](https://educationforallinindia.com/school-infrastructure-insights-from-udise-2024-25/); [Onmanorama](https://www.onmanorama.com/upsc/current-affairs/2026/08/18/udise-report-education.amp.html)). So roughly one in three schools still lacks a connection.
- AP's attendance experience above shows real-world network failure in classrooms.
- **Implication:** use an offline queue with idempotent sync and conflict rules (last-writer-wins is not acceptable for marks; flag conflicts instead). Keep payloads compressed and paginated, and images optional and downscaled. SMS fallback covers critical notices such as absence alerts and fee dues.

## 8. DPDP Act 2023 and DPDP Rules 2025: children's data

**Status.** MeitY notified the DPDP Rules on 13/14 November 2025. Board-related rules took effect immediately. Most operational obligations, including notice, security safeguards, breach reporting, retention and children's data (Rules 3, 5–16, 22, 23), commence **18 months after publication**, which is around May 2027 by our calculation ([SCC Online](https://www.scconline.com/blog/post/2025/12/26/digital-personal-data-protection-rules-2025-key-highlights/); [LiveLaw](https://www.livelaw.in/amp/top-stories/digital-personal-data-protection-rules-2025-notified-309928); [Baker Botts](https://ourtake.bakerbotts.com/post/102lund/india-notifies-final-rules-for-digital-data-protection-act)). SchoolOS should be compliant **at launch**, not retrofitted.

**Key obligations relevant to SchoolOS:**
- **Children** are persons under 18. Section 9 requires **verifiable parental consent** and bars tracking, behavioural monitoring and targeted advertising directed at children ([dpdpa.com s.9](https://dpdpa.com/dpdpa2023/chapter-2/section9.html)).
- **Rule 10:** the fiduciary must verify the identity and adulthood of the parent or guardian through reliable means. Verification may use **DigiLocker and other authorised government platforms** ([SCC Online](https://www.scconline.com/blog/post/2025/12/26/digital-personal-data-protection-rules-2025-key-highlights/)). Some commentary also mentions reliance on details already held or on virtual tokens. That was *not verified* against the gazette text ([Taxmann](https://www.taxmann.com/post/blog/childrens-data-verifiable-parental-consent-dpdp), not read in full).
- **Fourth Schedule (via Rule 12):** educational institutions are exempt from s.9(1) (parental consent) and s.9(3) (tracking and monitoring), **but only for tracking and behavioural monitoring** for their educational activities or children's safety. School-engaged transport gets a narrower location-tracking exemption ([dpdpa.com Schedule 4](https://www.dpdpa.com/schedule/schedule4.html); [S.S. Rana](https://ssrana.in/articles/schools-coaching-centres-platforms-processing-childrens-data-are-you-compliant/); [Deloitte draft analysis](https://www2.deloitte.com/content/dam/Deloitte/in/Documents/tax/in-tax-gbt-draft-digital-personal-data-protection-rules-2025-noexp.pdf)). Commentators warn that the exemption does not cover reuse for analytics or marketing ([Tsaaro](https://tsaaro.com/blogs/teaching-in-the-age-of-dpdpa-when-child-safety-becomes-edtech%E2%80%99s-competitive-advantage)). *The exact gazette wording was not read and needs legal review.*
- **Roles:** the **school is the Data Fiduciary** and SchoolOS is a **Data Processor** that follows the school's instructions, including deletion ([SCC Online, Rule 8](https://www.scconline.com/blog/post/2025/12/26/digital-personal-data-protection-rules-2025-key-highlights/)). SchoolOS also acts as a fiduciary for its own platform data, such as school registration and admin accounts.
- **Breach:** affected people must be told "without delay", and the Board within a short window with a detailed follow-up. **Retention:** delete data once its purpose is served unless the law requires keeping it, give 48 hours' notice before erasure where applicable, and keep processing logs for at least one year (Rule 8, per [SCC Online](https://www.scconline.com/blog/post/2025/12/26/digital-personal-data-protection-rules-2025-key-highlights/)).
- **Penalties (Schedule to the Act):** up to ₹250 crore for failing reasonable security safeguards, and up to ₹200 crore each for breach-notification and children's-data failures ([dpdpa.com Schedule](https://dpdpa.com/theschedule.html); [Konfirmity](https://www.konfirmity.com/blog/dpdp-penalties)).

## Implications for SchoolOS (product requirements)

1. **Offline-first teacher app.** Attendance and marks entry work fully offline with a durable local queue, idempotent sync and visible sync status. Conflicting marks edits are flagged, not silently overwritten.
2. **Exception-based attendance under 60 seconds.** Default everyone to present, tap absentees, submit. Period-wise is optional. QR attendance is an optional accelerator, and face or biometric attendance is excluded.
3. **Grid-based marks entry** with numeric keypad flow, per-board grading schemes, validation against maximum marks, a lock/approve workflow (teacher, then class teacher, then admin) and a full audit trail.
4. **Board-agnostic academic configuration** with AP SSC first and CBSE second: subjects, exam terms, grading, report-card templates, plus a co-scholastic area where the board needs it.
5. **UDISE+/APAAR-ready student master.** Optional PEN, APAAR and Aadhaar fields, with Aadhaar never mandatory, masked and stored encrypted. Includes CSV/Excel exports aligned to UDISE+ SDMS and BSE AP nominal-roll preparation.
6. **TC module** with a serial-numbered TC register, clearance checklist, configurable template, PDF output and verification QR/URL.
7. **Fee module** for Indian realities: instalments, concessions and scholarships, partial payments, UPI through an RBI-authorised gateway plus cash and cheque, auto-reconciliation, and WhatsApp/printable receipts. **No coupling of dues to attendance, report cards or results.**
8. **Communication hub.** In-app notices are the source of truth, delivered over WhatsApp Business templates, SMS fallback and push. Read receipts, one-tap acknowledgement, quiet hours, and **no exposure of parent phone numbers** to other parents.
9. **Telugu + English from day one** across UI, notices, SMS templates and report cards. Use an i18n architecture that can add Hindi, Tamil and others. Parents choose their language per account.
10. **Low-end Android target.** Small app size, lazy-loaded modules, compressed and paginated APIs, optional images, and a PWA/web fallback. Test on a low-RAM reference device in CI and in the pilot.
11. **Shared-device model.** One parent login sees multiple children across schools if needed. Use fast PIN or biometric unlock rather than repeated OTP, and keep student profiles read-mostly.
12. **DPDP-by-design.** The school is fiduciary and SchoolOS is processor (a DPA in the school contract). Required pieces:
    - per-purpose consent records, with a **verifiable parental consent** flow (OTP to the registered parent plus school-verified identity; DigiLocker option later)
    - a parent-facing privacy notice in Telugu and English
    - data-principal request handling (access, correction, erasure, grievance)
    - retention schedules with deletion jobs, and at least one year of access logs
    - **no behavioural analytics, profiling or ads on children**
13. **Security baseline.** Lessons from PowerSchool and Blackbaud:
    - strict tenant isolation, enforced with PostgreSQL row-level security plus app-level checks
    - MFA for admin roles
    - no unrestricted "export all" support tools; exports are audited and rate-limited
    - encryption at rest for sensitive fields
    - least-privilege support access with approval by the school
    - a breach runbook that meets DPDP notification duties
14. **Platform-approval onboarding.** Schools self-register; platform admins verify (UDISE code, board affiliation or recognition, authorised signatory) before activation, and then a data-processing agreement is accepted.
15. **Pilot measurement plan.** Pilot teachers will measure minutes per attendance roll call and per class marks entry, notice read rates, and fee collection turnaround. Published data does not quantify these.

## Sources

- https://www.scconline.com/blog/post/2025/12/26/digital-personal-data-protection-rules-2025-key-highlights/
- https://www.livelaw.in/amp/top-stories/digital-personal-data-protection-rules-2025-notified-309928
- https://ourtake.bakerbotts.com/post/102lund/india-notifies-final-rules-for-digital-data-protection-act
- https://dpdpa.com/dpdpa2023/chapter-2/section9.html
- https://www.dpdpa.com/schedule/schedule4.html
- https://dpdpa.com/theschedule.html
- https://ssrana.in/articles/schools-coaching-centres-platforms-processing-childrens-data-are-you-compliant/
- https://www2.deloitte.com/content/dam/Deloitte/in/Documents/tax/in-tax-gbt-draft-digital-personal-data-protection-rules-2025-noexp.pdf
- https://tsaaro.com/blogs/teaching-in-the-age-of-dpdpa-when-child-safety-becomes-edtech%E2%80%99s-competitive-advantage
- https://www.taxmann.com/post/blog/childrens-data-verifiable-parental-consent-dpdp
- https://www.konfirmity.com/blog/dpdp-penalties
- https://gs.statcounter.com/os-market-share/mobile/india
- https://www.idc.com/resource-center/press-releases/india-smartphone-market-2025-2026/
- https://www.gsmarena.com/counterpoint_1_in_5_smartphones_shipped_in_india_in_2025_were_premium_models-news-71366.php
- https://pib.gov.in/PressReleasePage.aspx?PRID=2161543
- https://educationforallinindia.com/school-infrastructure-insights-from-udise-2024-25/
- https://www.onmanorama.com/upsc/current-affairs/2026/08/18/udise-report-education.amp.html
- https://educationforallinindia.com/analysis-of-udise-2024-25-data-by-prof-arun-c-mehta/
- https://educationforallinindia.com/udiseplus-2024-25-form-for-adding-new-students-without-aadhaar/
- https://educationforallinindia.com/aadhaar-seeding-in-udise-2025-26-what-90-2-coverage-means-for-governance/
- https://educationforallinindia.com/apaar-id-not-mandatory-for-school-admissions-ncert-clarification-parental-hardships-court-victory-revised-consent-form/
- https://educationforallinindia.com/guidance-note-for-udise-2025-26-addressing-school-closures-mergers-and-upgrades/
- https://ciet.ncert.gov.in/storage/app/public/files/17/Workshop_and_training_files/dith/day1.pdf
- https://www.apteacher.net/?p=6052
- https://news.careers360.com/bseap-releases-ap-ssc-2027-fee-schedule-late-fee-up-rs-500-board-exams
- https://results.amarujala.com/admission/admission-diary/now-get-online-tc-on-board-s-official-website
- https://www.cbse.gov.in/cbsenew/documents/Subject_Reminder_practice_countersigning_Transfer_Certificates_03112025_HINDI.pdf
- https://www.thehansindia.com/andhra-pradesh/andhra-pradesh-network-glitches-mar-teachers-attendance-758199
- https://theprint.in/india/governance/efficiency-vs-privacy-threat-andhra-govt-employees-spar-over-facial-recognition-attendance-app/1352076
- https://inkl.com/news/andhra-pradesh-school-education-department-enables-provision-for-offline-attendance-of-teachers-on-app
- https://www.businesstoday.in/india/story/upi-to-simplify-school-fee-payments-education-ministry-pushes-digital-transformation-drive-497842-2025-10-11
- https://www.tribuneindia.com/news/india/education-ministry-urges-states-to-adopt-upi-to-modernise-school-fee-collection-boost-transparency
- https://www.billcut.com/blogs/upi-for-schools-and-fees-whats-changing
- https://www.inkl.com/news/schools-told-to-follow-court-order-on-fees
- https://news.careers360.com/andhra-pradesh-government-fixes-school-intermediate-college-fee/amp
- https://accountabilityindia.in/blog/relooking-non-teaching-roles-of-government-school-teachers/
- https://theprint.in/opinion/why-delhis-government-school-teachers-feel-they-are-not-doing-the-job-they-were-hired-for/254061
- https://scroll.in/article/1083340/policy-scholar-yamini-aiyars-new-book-shows-what-it-means-to-be-a-delhi-government-school-teacher
- https://yourstory.com/2020/07/delhi-startup-whatsapp-parent-teacher-communication-edtech
- https://medium.com/illumine/are-parents-whatsapp-groups-harming-your-school-f8ef905f8f74
- https://dailypioneer.com/opinion/how-school-groups-are-fueling-parenting-anxiety
- https://www.statista.com/statistics/1146773/whatsapp-users-in-india/
- https://searchengineland.com/guide/whatsapp-users
- https://gcn.com/?p=20683
- https://assets.kpmg.com/content/dam/kpmg/in/pdf/2017/04/Indian-languages-Defining-Indias-Internet.pdf
- https://support.google.com/edu/classroom/answer/6025224
- https://edu.google.com/intl/en_in/workspace-for-education/products/classroom/editions/
- https://www.techtarget.com/whatis/feature/PowerSchool-data-breach-Explaining-how-it-happened
- https://techcrunch.com/2025/01/08/edtech-giant-powerschool-says-hackers-accessed-personal-data-of-students-and-teachers/
- https://ftc.gov/news-events/news/press-releases/2024/05/ftc-finalizes-order-blackbaud-related-allegations-firms-security-failures-led-data-breach
- https://www.theregister.com/security/2024/02/02/ftc-to-blackbaud-were-not-gonna-fine-you-but-do-better/563257
- https://g2.com/products/powerschool-sis/reviews
- https://www.g2.com/products/Veracross/reviews
- https://capterra.com/p/163105/Teachmint/reviews/
- https://sourceforge.net/software/school-erp/india/
