# Design Decisions

How the research in this folder became concrete SchoolOS design decisions. Each decision names its source, where it is implemented today (P0), and where it still has to be applied (later phases).

Sources: [PRODUCT_RESEARCH.md](./PRODUCT_RESEARCH.md) · [COMPETITOR_ANALYSIS.md](./COMPETITOR_ANALYSIS.md) · [UX_RESEARCH.md](./UX_RESEARCH.md) · [UI_LIBRARY_EVALUATION.md](./UI_LIBRARY_EVALUATION.md) · [RESEARCH_REFERENCES.md](./RESEARCH_REFERENCES.md)

Status legend: **Built** = implemented and verified in P0 · **Specified** = rule set, applied when the feature is built.

---

## 1. Identity: original, not borrowed

| Decision | Rationale | Status |
|---|---|---|
| "Chalkboard & Marigold" palette: deep teal-green primary, marigold accent, warm paper/ink neutrals | Competitors cluster on generic SaaS blue/purple. Chalkboard green is the most recognisable surface of an Indian classroom; marigold is warm and culturally familiar. Together they are distinctive without decoration. | Built (`packages/tokens`) |
| "Day Grid" symbol: three timetable cells plus one marigold circle | A graduation cap is generic. The grid is the system (timetable, register), and the circle is the individual learner, "present". It is geometric, so it reads at 16 px. | Built (`assets/branding`) |
| Ruled "register paper" texture and chalkboard bands on marketing pages only | One recognisable motif, used sparingly, instead of gradients or glassmorphism | Built (`apps/marketing`) |
| Aceternity / Magic UI not installed | Effect-heavy components work against "calm" and add weight on low-end Android. Neither was copied. | Decision recorded (TD-006) |

## 2. Task-first information architecture

| Decision | Source | Status |
|---|---|---|
| Navigation is role-specific and grouped by task ("Today", "Attendance"), not by database entity | Nielsen #2 (match the real world); Cognitive Load Theory (extraneous load) | Built (`packages/types/src/navigation.ts`) |
| Each role has a home called **Today** or **Overview** that answers "what needs me now?" | Recognition over recall; role key tasks (UX_RESEARCH §12) | Specified (P2), IA built |
| At most 5 bottom tabs per role on mobile, enforced by a unit test | Hick's Law: fewer equal-weight choices on the most-used surface | Built and tested |
| Every icon in navigation is paired with a text label | Recognition over recall; low-literacy UX | Built (web and mobile) |
| Parent home shows today's attendance, latest result and newest notice on the first screen, with no menus | "A parent should understand immediately"; PRODUCT_RESEARCH implication on parent comprehension | Specified (P2/P3); preview on marketing site |
| A child switcher sits at the top of parent screens; it never hides behind a menu | Parents may have several children | Specified (P2) |

## 3. Attendance: the signature interaction

| Decision | Source | Status |
|---|---|---|
| Everyone defaults to **Present**; the teacher taps only exceptions | Fitts and Hick (fewest, largest targets); teacher time burden in PRODUCT_RESEARCH | Interaction demonstrated (marketing demo); feature P2 |
| Status is shown by colour, icon and text together; never colour alone | WCAG 1.4.1 | Built (`StatusBadge`, `Segmented`) |
| Segmented control has radio semantics and arrow-key navigation | WCAG 2.1.1 and 4.1.2 | Built (Radix ToggleGroup) |
| Submit once, with a summary ("3 absent, 1 late") in a confirmation | Error prevention (Nielsen #5) | Built (dialog pattern in the design system) |
| Attendance must be markable offline and sync later | About a third of schools lack reliable internet (PRODUCT_RESEARCH) | Specified (P2 offline queue) |
| QR attendance uses short-lived signed tokens, server validation and replay protection; no biometrics or face recognition | Security brief; DPDP data minimisation | Specified (`SECURITY_REQUIREMENTS.md` §7) |

## 4. Readability and accessibility

| Decision | Status |
|---|---|
| Body text is 16 px on every platform with a 24 px line height. Mobile text honours OS font scaling up to 2× | Built |
| Every semantic colour pair meets WCAG AA (4.5:1 for text). An automated test fails the build if a token regresses (39 checks, light and dark) | Built and tested |
| Touch targets are at least 48 dp on mobile and 40 px on web (above the WCAG 2.2 minimum of 24 px) | Built |
| Visible focus rings, skip link and `prefers-reduced-motion` respected globally | Built |
| Form fields have visible labels, a hint before the user errs, and errors linked via `aria-describedby` with `role="alert"` | Built (`Field`) |
| Figtree for UI (open apertures, legible small sizes); Telugu falls back to Noto Sans Telugu until localisation ships | Built; i18n P3 |

## 5. Feedback, loading and failure

| Decision | Status |
|---|---|
| Skeletons mirror the shape of incoming content; spinners only for short waits inside buttons | Built |
| Loading buttons set `aria-busy` and block repeat submission | Built |
| Empty states explain what will appear and offer one next step | Built (`EmptyState`, used across previews) |
| Error copy says what happened and what to do, in plain language, and never shows stack traces. The API error envelope carries a request ID for support | Built (API and client) |
| Offline state wording is defined ("kept on this device and sent when you reconnect") | Copy specified in the design system; behaviour P2 |
| Generous client timeouts (20 s web, 30 s mobile) and retryable-error classification | Built (`@schoolos/api-client`) |

## 6. Ethical engagement, especially for students

- No streaks, points, leaderboards, infinite feeds or variable-reward loops anywhere, and especially not for students.
- Notifications are informational and tied to a real event (absence, new result, fee due). They are batched where possible, with quiet hours (P3).
- Students never see other students' marks or rankings.
- No advertising, no behavioural profiling of children, no data sales (public commitment on the marketing site).
- Marketing copy never claims unfinished features are available. Every module shows its honest status.

## 7. Theming

Light and dark themes come from the same semantic tokens. The web follows the saved preference or the system setting, with an inline bootstrap script that prevents a flash of the wrong theme. Mobile follows the OS appearance. Both themes pass the same contrast tests.

## 8. Library choices (summary — full evaluation in UI_LIBRARY_EVALUATION.md)

- **Web:** Tailwind CSS v4 and in-repo, shadcn/ui-pattern components on **Radix** primitives, with class-variance-authority, tailwind-merge and lucide-react.
- **Mobile:** React Native StyleSheet with the shared token package, lucide-react-native and react-native-svg. NativeWind was deferred because its Tailwind v4 version is still a release candidate.
- **Motion:** CSS keyframes only in P0. The Motion library was evaluated but not installed because CSS covers current needs; revisit if choreographed transitions are needed.
- **Base UI vs Radix:** shadcn's default moved to Base UI in mid-2026. SchoolOS keeps Radix (still actively released, mature accessibility) and records Base UI as the migration candidate (TD-005).
