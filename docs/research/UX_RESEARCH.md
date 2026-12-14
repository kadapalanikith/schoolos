# SchoolOS UX Research: Principles and Design Rules

Status: Research baseline, v1 (2026-12-14)
Scope: Web (Next.js App Router + Tailwind CSS v4) and mobile (Expo / React Native + Expo Router)
Users: Platform Admin, School Admin, Teacher, Student, Parent
Context: Most users are on Android phones in India, connectivity comes and goes, the setting is bilingual Telugu/English, and many users have limited technical literacy.

This is a working synthesis and does not survey the whole literature. Every claim that cites a source uses one listed in `RESEARCH_REFERENCES.md`. Where a rule is our own product judgement and no source backs it, the text says so ("SchoolOS decision").

---

## 0. Global rules (apply everywhere)

These rules are short so they are easy to check in design and code review.

| # | Rule | Source principle |
|---|------|------------------|
| G1 | Every touch target is **at least 48x48dp on mobile and 44x44 CSS px on web**, with **8dp or more** between adjacent targets. WCAG 2.2 AA only requires 24x24 CSS px (2.5.8). We deliberately aim higher. | Fitts; WCAG 2.5.8; Android a11y guidance |
| G2 | Each screen has **one primary action**, placed in the bottom thumb zone on mobile. | Hick; Fitts; CLT |
| G3 | **Icons always have a text label.** An icon on its own is allowed only for universally known glyphs (close, back) and must still have an accessible name. | Recognition over recall; low-literacy research |
| G4 | Every mutation is **optimistic, queued offline, and reversible** (undo toast, at least 5 s) where the domain allows it. Destructive or financial actions use confirmation instead of optimism. | Nielsen #1, #3, #5; low-bandwidth UX |
| G5 | Every screen has visible **sync status**: Saved / Saving / Waiting for network (n). | Nielsen #1 (visibility of system status) |
| G6 | Body text is **16sp/px or larger**, with 1.5 line-height for English and 1.6 or more for Telugu. Text contrast is 4.5:1 or better, and large text and UI component contrast is 3:1 or better. | WCAG 1.4.3, 1.4.11; multilingual typography |
| G7 | **No dark patterns**: no confirmshaming, no hidden costs, no preselected opt-ins, no fake urgency, no streaks or loss-framed nudges aimed at students. | Mathur 2019; Gray 2018; ICO Children's Code; Radesky 2022 |
| G8 | Language is switchable **from every screen in two taps or fewer**, and the choice persists per user and device. | Multilingual UX |
| G9 | Animation is decorative only, lasts **200 ms or less** in product UI, and is **turned off** when `prefers-reduced-motion` (web) or the OS reduce-motion setting (mobile) is on. | WCAG 2.3.3 (AAA, adopted); CLT |
| G10 | Error messages say **what happened, why, and how to fix it**, in the user's language, next to the field they refer to. They never show an error code alone. | Nielsen #9; WCAG 3.3.1/3.3.3 |

---

## 1. Nielsen's 10 Usability Heuristics

**Summary.** Jakob Nielsen's ten heuristics (1994, updated by NN/g in 2020 and later) are broad rules of thumb for interaction design: visibility of system status; match between system and real world; user control and freedom; consistency and standards; error prevention; recognition rather than recall; flexibility and efficiency of use; aesthetic and minimalist design; help users recognize, diagnose, and recover from errors; and help and documentation. They are used for expert review (heuristic evaluation), not as a replacement for testing with users.

**SchoolOS application.**

1. **Visibility of system status.** A global sync pill shows "Saved", "Saving…", or "Offline: 3 changes waiting". An attendance submission shows a per-class state (Not taken / Draft / Submitted / Synced). Fee payment shows a step indicator and a final receipt screen with a receipt number. A spinner never runs longer than 1 s without text. Past 10 s, show progress plus "You can leave this screen; we'll finish in the background" (based on Nielsen's 0.1 s / 1 s / 10 s response-time limits).
2. **Match with the real world.** Use school vocabulary in Indian usage: "Section", "Class 7-B", "Term", "Fee challan", "Hall ticket", "Progress report", "PTM". Dates are DD/MM/YYYY. Currency is ₹ with Indian digit grouping (₹1,25,000). The academic year runs June to April by default and is configurable per school.
3. **User control and freedom.** Every bulk action (mark attendance, publish marks, send notice) has Undo for at least 5 s and an "Edit after submit" window. School Admins configure that window, defaulting to the same day. Drafts are auto-saved.
4. **Consistency and standards.** One design-token set is shared by web and mobile. A given action has the same icon and label everywhere ("Send" always uses the same glyph). Platform conventions are followed: Android back button and gesture, bottom tabs on mobile, left sidebar on web admin.
5. **Error prevention.** Out-of-range input is constrained, not validated afterwards (marks cannot exceed max marks, and the field uses a numeric keypad). Destructive actions ask for confirmation and name the object ("Delete Class 7-B? 42 students will be unassigned."). Notices to all parents get a preview step showing the recipient count.
6. **Recognition rather than recall.** See section 5.
7. **Flexibility and efficiency.** Power-user accelerators are added for School Admin on web: keyboard shortcuts, bulk CSV import, saved filters. These must never be the only way to do something. Teachers get "Same as yesterday" for attendance and timetable-aware defaults (the current period's class is preselected).
8. **Aesthetic and minimalist design.** Show at most one primary and two secondary actions per screen. No decorative imagery on task screens. Marketing pages may use more visual expression (see UI_LIBRARY_EVALUATION.md).
9. **Error recovery.** Errors are inline, in plain bilingual language, and suggest a fix ("No internet. Your attendance is saved on this phone and will send automatically."). Network failures never discard user input.
10. **Help and documentation.** Contextual "?" sheets carry 1-3 short steps and optional pictures. Each role gets a first-run checklist of no more than 5 items. Help content is localized, and there are no long manuals.

---

## 2. Cognitive Load Theory (Sweller)

**Summary.** Cognitive Load Theory (Sweller, 1988) holds that working memory is very limited. Instruction and interfaces should cut **extraneous** load (load caused by poor presentation) so that capacity goes to the task's **intrinsic** load. Practitioner guidance (NN/g) turns this into: avoid visual clutter, build on existing mental models, and offload tasks such as remembering, computing, and choosing.

**SchoolOS application.**
- **Offload computation.** The app computes totals, percentages, grades, fee dues, and late fines. Users never do arithmetic. The marks entry screen shows the running total and grade live.
- **Offload memory.** Defaults come from context. The teacher's current timetable period preselects class and subject. Last-used filters persist.
- **Progressive disclosure.** Admin forms such as Student admission are split into short steps (Basic info, then Guardian, then Documents, then Fees) with no more than 7 fields per step. Optional fields sit behind "Add more details".
- **One task per screen on mobile.** No combined dashboards on the phone for Teacher, Parent, or Student. The home screen is a task list ("Today: Take attendance for 7-B (Period 1)").
- **Chunking.** Long lists (students, fee items) are grouped by section or roll range, with sticky headers.
- **Students specifically.** Homework view shows due-today first, one item per card, and plain-language instructions. No gamified counters competing for attention.

---

## 3. Hick's Law (Hick-Hyman)

**Summary.** Hick (1952) showed that choice reaction time grows roughly with the logarithm of the number of equally likely alternatives. In practice, more options mean slower decisions. The effect is strongest for unfamiliar choices and weaker for options users scan sequentially or know well.

**SchoolOS application.**
- **Role-scoped navigation.** Each role sees only its own modules. Mobile bottom tabs: Teacher has at most 4 (Today, Classes, Messages, More), Parent has at most 4 (Home, Fees, Messages, More), Student has at most 4 (Today, Homework, Results, More). Web admin sidebar has no more than 7 top-level groups.
- **Smart defaults reduce choices to confirmations.** Attendance defaults to Present, the fee screen defaults to "Pay full due", and notice audience defaults to "My class parents" for teachers.
- **Parent with multiple children.** A child switcher appears only when there is more than one child. Show photo plus name, never only the name.
- **Settings.** School Admin settings are grouped and searchable. Rarely changed settings (grading scheme, academic year) sit behind "Advanced".

---

## 4. Fitts's Law

**Summary.** Fitts (1954) modelled pointing time as a function of distance to and size of the target: large, near targets are faster and less error-prone. On touchscreens, comfortable one-handed reach is limited to roughly the lower-middle area of the screen. Android guidance recommends touch targets of at least 48x48dp with about 8dp of spacing.

**SchoolOS application.**
- **Attendance screen.** The roster defaults every student to Present, so the teacher taps only exceptions (Absent / Late / Leave). Each row is at least 56dp tall and the whole row is the toggle target. The primary "Submit (38 P / 2 A)" button is a full-width bottom bar of 56dp, reachable with one thumb.
- **Marks entry.** Rows are at least 56dp. A large numeric keypad and "Next student" are pinned above the keyboard, so the teacher does not have to reach up to the next field.
- **Primary actions at the bottom** on mobile (sticky bottom bar). Top-right is only for low-frequency actions (filter, overflow).
- **Destructive actions** are kept away from primary actions, so a mis-tap cannot delete.
- **Web.** Hit areas are at least 44x44 CSS px. The full table row is clickable to open, and checkboxes have a padded hit area.

---

## 5. Recognition over Recall

**Summary.** Recognition (judging that something is familiar) is easier than recall (retrieving it from memory) because the interface supplies retrieval cues. Interfaces should keep options, prior inputs, and needed information visible or easy to retrieve.

**SchoolOS application.**
- **Photos and avatars** appear beside every student name (attendance, marks, fees). Teachers recognize faces faster than they recall roll numbers. Where no photo exists, use initials on a colour, keeping contrast at 3:1 or better.
- **Pickers, not typing.** Class, section, subject, and exam are chips or lists. Search shows recent items and suggestions first.
- **Labels on icons** (rule G3). The bottom tabs always show text.
- **Visible history.** "Last marked: Today 9:05 by Mrs. Lakshmi" and "Last payment: ₹12,000 on 05/11/2026".
- **Login.** Phone number plus OTP, with OTP autofill on Android (SMS Retriever API or equivalent). No passwords to recall for Parent and Student by default, which also matches WCAG 2.2 SC 3.3.8 Accessible Authentication (Minimum).

---

## 6. Gestalt Principles

**Summary.** Gestalt principles (proximity, similarity, common region, continuity, closure, figure/ground) describe how people perceive grouped elements. Items placed close together, styled alike, or enclosed together are read as related. Interfaces can communicate structure through layout rather than extra text.

**SchoolOS application.**
- **Proximity.** A label sits within 4-8dp of its field, and groups are separated by 24dp or more. Spacing is strictly on a 4dp scale from tokens.
- **Common region.** Each student, fee item, or homework is one card or row with a single tappable region. Fee summary cards group Due / Paid / Overdue.
- **Similarity.** Status uses a consistent **colour plus icon plus text** triad, never colour alone (WCAG 1.4.1). Present uses a green check and "P"; Absent uses a red cross and "A"; Late uses an amber clock and "L".
- **Figure/ground.** Modals use a dimmed scrim. Primary buttons have a filled style and secondary buttons are outlined. There is only one filled button per view.
- **Continuity.** Step indicators run horizontally in a single line for multi-step forms.

---

## 7. Human-Centred Design (ISO 9241-210:2019)

**Summary.** ISO 9241-210 sets requirements and recommendations for human-centred design across the lifecycle of interactive systems. It requires an explicit understanding of users, tasks, and environments; involvement of users throughout design and development; refinement driven by user-centred evaluation; iteration; attention to the whole user experience; and multidisciplinary teams. The 2019 edition is current and was confirmed in 2025.

**SchoolOS application.**
- **Context of use is documented per role**: device (low-end Android, 2-4 GB RAM, 720p screens), network (2G/3G fallback, data caps), environment (classroom with 40+ students, noisy, standing, one hand), language.
- **Evaluate with real users before each release train.** At least 5 participants per role per major flow (moderated, in Telugu and English), plus hallway tests with teachers in the pilot school. SchoolOS decision, informed by common NN/g small-sample guidance.
- **Measured acceptance criteria** for key tasks (section 12): task success of 90% or more, plus the time and interaction-count targets.
- **Iterate.** Each release includes a usability-findings log, with an owner and a fix version for every issue of severity 3 or higher.
- **Co-design** the parent notification content and fee flows with parents who have limited literacy (see section 10).

---

## 8. WCAG 2.2 (Level AA target)

**Summary.** WCAG 2.2 (W3C Recommendation, 2023; updated 2024) adds nine success criteria to 2.1. The ones most relevant here are: **2.4.11 Focus Not Obscured (Minimum)** (AA), where the focused item must not be fully hidden by sticky headers or footers; **2.4.13 Focus Appearance** (AAA), which sets minimum focus-indicator area and contrast; **2.5.7 Dragging Movements** (AA), where any drag must have a single-pointer alternative; **2.5.8 Target Size (Minimum)** (AA), which requires 24x24 CSS px or sufficient spacing; **3.2.6 Consistent Help** (A); **3.3.7 Redundant Entry** (A); and **3.3.8 Accessible Authentication (Minimum)** (AA). 4.1.1 Parsing is obsolete in 2.2.

**SchoolOS application.**
- **Conformance target**: WCAG 2.2 AA for the web app. The same criteria are applied by analogy to mobile, using React Native `accessibilityLabel`, `accessibilityRole`, and `accessibilityState`.
- **2.5.8 Target size.** We exceed it: 44 CSS px on web and 48dp on mobile (G1).
- **2.4.11 Focus not obscured.** Sticky bottom bars and headers apply `scroll-padding-bottom` and `scroll-padding-top` (web) equal to their height, so focused inputs are never hidden. This matters especially for the attendance submit bar.
- **2.4.13 Focus appearance (adopted although AAA).** Focus rings are at least 2px solid, have 3:1 contrast against adjacent colours, and use a 2px offset. Never `outline: none` without a replacement. Use the `:focus-visible` token `--ring`.
- **2.5.7 Dragging.** The timetable builder and any reorderable lists also offer "Move up / Move down" buttons or a "Move to…" picker.
- **3.2.6 Consistent help.** The "Help" entry is in the same place on every screen (More tab on mobile, header on web).
- **3.3.7 Redundant entry.** Admission forms prefill guardian address from the student address, and multi-step forms keep their state.
- **3.3.8 Accessible authentication.** OTP with autofill and paste allowed, no CAPTCHAs with puzzles, and password managers supported (`autocomplete="one-time-code"`, `autocomplete="current-password"`).
- **1.4.1 / 1.4.3 / 1.4.11.** Status is never shown by colour alone. Contrast tokens are checked in CI. Charts use patterns or labels as well as colour.
- **1.4.4 / 1.4.10 Resize and reflow.** Layouts work at 200% text size and 320 CSS px width. On mobile, respect OS font scale up to 1.3x without truncating critical text. Above that, allow wrapping.
- **Language of page and parts (3.1.1 / 3.1.2).** Set `lang="te"` or `lang="en"` on the document and on mixed-language spans, so screen readers such as TalkBack pick the right voice.
- **Testing.** Run axe-core in CI for web, use Android Accessibility Scanner plus manual TalkBack passes for mobile, and do keyboard-only passes for admin flows.

---

## 9. Ethical and Behavioural Design (dark patterns, children)

**Summary.** Gray et al. (2018) categorized dark patterns that practitioners identified as nagging, obstruction, sneaking, interface interference, and forced action. Mathur et al. (2019) crawled about 11K shopping sites and found 1,818 dark-pattern instances across 15 types, including urgency, scarcity, and confirmshaming. Radesky et al. (2022) found manipulative design in most apps used by 3-5-year-olds, and children from lower-SES families were exposed to more of it. The UK ICO Age Appropriate Design Code sets 15 standards, including best interests of the child, high-privacy defaults, and no nudge techniques that lead children to weaken privacy.

**SchoolOS application.**
- **Students: no engagement-maximizing mechanics.** No streaks, no loss-framed reminders ("You'll lose your streak!"), no public leaderboards, no variable-reward badges, and no infinite feeds. Positive feedback is tied to the learning task ("Homework submitted ✓"), not to time in app.
- **Notifications are purposeful and bounded.** Students get only teacher-originated items (homework assigned or due tomorrow, results published), with no promotional or re-engagement pushes. Quiet hours run 21:00-07:00 by default for Students and Parents. Urgent safety and school-closure messages are the only override, and only School Admins can send them. Notifications are batched into a daily digest by default for non-urgent items.
- **High-privacy defaults for minors.** Student profiles are visible only to their school staff and linked guardians. Location and contacts are never requested. Analytics on student accounts are minimal and contain no third-party ad SDKs. (India's DPDP Act 2023 also requires verifiable parental consent for children's data. Legal detail belongs in the security and compliance docs.)
- **Fees: no fake urgency.** Use real due dates only, show late-fee rules up front, never preselect optional add-ons (transport, uniform), and show the total including convenience fees before payment. Cancelling a payment is as easy as starting it.
- **Consent.** Opt-ins (SMS, WhatsApp, marketing) are unchecked by default, and declining is not shamed ("No thanks" in neutral styling, never "No, I don't care about my child").
- **Teacher and parent communication.** Read receipts for parents are off by default (SchoolOS decision, to avoid social pressure). Teachers see aggregate "delivered/read" counts per notice, not per-parent surveillance.
- **Design review gate.** Every new notification type and every growth feature goes through a checklist based on the Gray/Mathur taxonomies before merge.

---

## 10. Low-literacy and multilingual (Telugu/English) UX

**Summary.** Medhi, Sagar & Toyama (2007) found that for illiterate and semi-literate users in Bangalore, text-free designs that use semi-abstracted graphics and voice feedback were strongly preferred over text-based interfaces. More broadly, interfaces for low-literacy users benefit from consistent iconography paired with short text, audio support, and minimal hierarchy depth.

**SchoolOS application.**
- **Language.** First launch shows a language picker with both scripts visible ("తెలుగు" / "English"), before login. Language can be switched from every screen (G8). Strings are externalized from day one using ICU MessageFormat with plural and gender rules. Machine translation is never shipped without review by a native speaker.
- **Mixed-language reality.** Teachers often type in English while parents read Telugu. Notices store the language they were authored in, and parents can tap "Show in Telugu/English". Translation support (if added) is clearly labelled as machine-translated.
- **Typography.** Use Noto Sans Telugu alongside the Latin UI font (subset, `font-display: swap`). Telugu glyphs have tall ascenders and descenders, so use line-height of 1.6 or more and never clip with a fixed height. Allow at least 30-40% text expansion in buttons (SchoolOS estimate; verify with real strings). Labels wrap and are never truncated with an ellipsis on primary buttons.
- **Numerals and dates.** Use Western Arabic digits by default (common in Indian schooling), DD/MM/YYYY, ₹ with Indian grouping, and 12-hour time with AM/PM localized.
- **Icon plus text plus colour** for every status, and a picture-led layout for the parent home: child photo, attendance today (✓/✗), fee due (₹ amount), new messages.
- **Voice and audio (phase 2).** A "Listen" button on notices for parents, using TTS in Telugu. Voice notes from teacher to parent where the school allows. Medhi et al. found voice feedback was valued.
- **Plain language.** Write at a reading level of about grade 6. Use short sentences. Avoid jargon ("sync" becomes "Sending…"). Error messages give an action.
- **Shallow hierarchy.** Parent and Student flows go no more than 2 levels deep from the home tab.
- **Onboarding for parents** is assisted: the school can onboard a parent with a single SMS or WhatsApp link (deep link, then OTP, then home). No account-creation form.

---

## 11. Low-bandwidth and intermittent-connectivity UX

**Summary.** Offline-first apps read from and write to local storage first and sync when a connection is available. Writes are applied optimistically and reconciled or rolled back on server rejection. On the web, service workers provide caching strategies and background sync (web.dev Offline Cookbook; MDN). On React Native, there is no browser background sync, so an app-level persistent queue (for example on expo-sqlite) is required. Skeleton screens communicate structure during loads but do not replace performance work (NN/g).

**SchoolOS application.**
- **Offline queue (mobile, required for Teacher).** Attendance, marks, and homework are written to expo-sqlite first. A persistent outbox holds idempotent operations (client-generated UUIDs plus `Idempotency-Key` header to FastAPI). It retries with exponential backoff and jitter on reconnect and on app foreground. Conflicts are resolved server-side using last-writer-wins per field plus an audit log. Rejected operations show a clear "Needs your attention" item and are never dropped silently.
- **Optimistic UI.** Toggles and submissions update instantly with a pending indicator, then go to confirmed or to an error with retry. No optimism for payments: payments are always server-confirmed.
- **Read caching.** Cache today's timetable, class rosters with thumbnails, and the last 30 days of notices and homework for offline reading. Show "Last updated 10:42" when stale.
- **Skeletons over spinners** for list and detail screens taking over 300 ms. Skeletons match the final layout to avoid layout shift. No shimmer animation when reduce-motion is on.
- **Performance budgets (SchoolOS targets; validate on a low-end reference device).**
  - Web: route JS of 170 KB gzipped or less for parent and teacher routes. LCP under 2.5 s, INP under 200 ms, and CLS under 0.1 on throttled "Slow 4G" (Core Web Vitals "good" thresholds).
  - Images: student avatars are 96px WebP/AVIF at 8 KB or less. Notice attachments are compressed client-side before upload (max 1600px long edge, about 300 KB or less). Never auto-download attachments on cellular. Show size first ("PDF, 1.2 MB, Download").
  - Mobile: cold start under 3 s on the reference device. Lists use virtualization (FlatList or FlashList), with no animated list items.
- **Data-saver mode** (auto-enabled when the OS reports metered or slow connections): no images except avatars, no prefetch, text-only notices.
- **SMS and WhatsApp fallbacks** for critical parent information (absence alert, fee receipt) for parents who rarely open the app.
- **Web PWA (later).** Service worker with stale-while-revalidate for the app shell and network-first for data. Background Sync is used where supported, with a manual retry fallback.

---

## 12. Role-by-role key tasks and interaction targets

"Interactions" counts taps or clicks plus distinct text entries, measured from the role's home screen when logged in. The targets are SchoolOS acceptance criteria and should be validated in usability testing.

### Teacher (mobile-first)
| Job | Target | Design notes |
|---|---|---|
| Take attendance for the current period | **2 taps + 1 per absentee** (open "Take attendance" card, then Submit) | Defaults to all Present, current-period class preselected, works offline |
| Enter marks for an exam | **3 taps to reach the sheet**, then number entry per student with auto-advance | Numeric keypad, max-marks constraint, offline draft |
| Assign homework | **4 interactions or fewer** (New, then text or voice/photo, then due date with default tomorrow, then Send) | Class preselected, photo of whiteboard allowed |
| Message a parent or class | **3 interactions or fewer** (pick class or student, type, Send) | Templates ("Absent today", "PTM reminder") |
| See today's timetable | **0 taps** (it is on the home screen) | Cached offline |

### Parent (mobile-first, low literacy)
| Job | Target | Design notes |
|---|---|---|
| Check whether the child is in school today | **0 taps** (home card) | Photo, ✓/✗ plus text, push alert on absence |
| Pay fees | **4 taps or fewer** to the payment provider (Fees, then Pay ₹X, then method, then confirm) | Total upfront, receipt saved and shareable |
| Read a notice or homework | **1 tap** | "Listen" (phase 2), language toggle |
| View results or progress report | **2 taps or fewer** | Simple grades plus teacher remarks, PDF optional |
| Reply to or contact the teacher | **3 interactions or fewer** | Respect teacher office hours, no read receipts by default |

### Student (mobile, minors)
| Job | Target | Design notes |
|---|---|---|
| See homework due | **0-1 taps** | Sorted by due date, no streaks or gamification |
| Submit homework (photo/text) | **4 interactions or fewer** | Offline queue, compression |
| See timetable | **0-1 taps** | Cached |
| See results | **2 taps or fewer** | Neutral, private, no class rankings shown by default |

### School Admin (web-first, desktop and tablet)
| Job | Target | Design notes |
|---|---|---|
| Admit or enrol a student | **4 steps or fewer**, about 7 fields per step | Progressive disclosure, duplicate detection, redundant entry avoided |
| Bulk import students and staff | **3 steps** (upload, map and validate preview, confirm) | Row-level errors, downloadable template |
| Track fee collection and send reminders | Dashboard, then filter "Overdue", then "Send reminder": **3 clicks or fewer** | Preview recipient count, no shaming copy |
| Publish a school-wide notice | **4 interactions or fewer** plus preview | Audience picker with count, scheduled send |
| Manage timetable | Grid editor with non-drag alternative | WCAG 2.5.7 |

### Platform Admin (web, internal)
| Job | Target | Design notes |
|---|---|---|
| Onboard a new school (tenant) | Guided wizard, **5 steps or fewer** | Defaults for academic year, grading, language |
| Monitor tenant health and usage | **1 click** from home | Tables first, charts second, no vanity metrics |
| Impersonate or support a school user | **2 clicks or fewer**, with audit banner and reason prompt | Always-visible "Viewing as…" banner, logged |
| Manage plans and feature flags | **3 clicks or fewer** | Confirmation for plan downgrades |

---

## 13. Validation plan (summary)

1. Heuristic evaluation of each major flow against section 1 before user testing.
2. Moderated tests with at least 5 participants per role in Telugu and English, on low-end Android, using real 3G throttling.
3. Instrument task completion time and error rates (privacy-preserving, no third-party trackers on student accounts).
4. Accessibility: axe-core in CI, a manual WCAG 2.2 AA audit per release, and TalkBack walkthroughs of the top 5 tasks per role.
5. Ethics checklist (section 9) as a PR template item for any notification, engagement, or payment change.
