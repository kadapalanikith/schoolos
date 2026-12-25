# Technical Decisions

Lightweight ADR log. Each entry records context, decision, alternatives and consequences. New ADRs are appended; superseded ones are marked, not deleted.

---

## TD-001: Monorepo with pnpm workspaces; Python managed separately with uv
**Status:** Accepted (P0)
**Decision:** One repository. JS/TS apps and packages use pnpm workspaces. `apps/api` is a uv project with its own `pyproject.toml` and `uv.lock`.
**Alternatives:** Turborepo or Nx (extra tooling; plain `pnpm -r` is enough at this size, and Turborepo can be added later for caching); Poetry (slower, less standard for new projects).
**Consequences:** Root scripts orchestrate JS; Python commands run inside `apps/api`. CI has separate JS and API jobs.

## TD-002: Shared-schema multi-tenancy with PostgreSQL Row-Level Security
**Status:** Accepted and implemented (P0)
**Decision:** Each tenant row carries `school_id`. The API sets a transaction-local `app.current_school_id`; RLS policies (`ENABLE` + `FORCE`, `USING` + `WITH CHECK`) enforce isolation. The app connects as a non-owner `NOBYPASSRLS` role.
**Alternatives:** schema-per-tenant (migration fan-out across thousands of schools); database-per-tenant (cost and operational load); application-only filtering (a single missed `WHERE` leaks data).
**Consequences:** Defence in depth; every tenant table needs a policy and a test; platform-wide queries need explicit, audited paths. Verified by 5 integration tests against real PostgreSQL.

## TD-003: Next.js App Router + Tailwind CSS v4 for marketing and web
**Status:** Accepted (P0)
**Decision:** Next.js 16.5 with Turbopack, React 19, Tailwind v4 (CSS-first `@theme`). Separate apps for marketing (static, SEO) and the authenticated product (noindex, different security posture and release cadence).
**Consequences:** Tailwind v4 needs modern engines (Chrome 111+). Very old Android WebViews may degrade, so test on low-end devices in P2.

## TD-004: Expo SDK 58 with Expo Router; pnpm `nodeLinker: hoisted`
**Status:** Accepted (P0)
**Decision:** Expo (managed workflow, CNG), Expo Router, React Native 0.88. pnpm uses a hoisted `node_modules` so Metro and native autolinking resolve reliably. A pnpm override pins `react`/`react-dom` 19.3.0 (the version Expo SDK 58 requires) across the repo so there is exactly one React.
**Consequences:** Expo doctor passes 20/20. When upgrading React on web, Expo's pinned version must be followed.

## TD-005: Radix primitives for web components (shadcn/ui pattern, owned in-repo)
**Status:** Accepted (P0); review in P2
**Context:** shadcn/ui moved its default primitives to Base UI in mid-2026; Radix is still maintained (release 2026-12-07).
**Decision:** Keep Radix via the unified `radix-ui` package; components live in `packages/ui`, so a later move to Base UI is contained.
**Alternatives:** Base UI (newer default, smaller community track record for our needs); MUI or Chakra (heavier, harder to give a distinctive identity).

## TD-006: No Aceternity UI / Magic UI / Motion dependency in P0
**Status:** Accepted (P0)
**Decision:** CSS keyframes and transitions cover current motion needs (pop-in, fade, shimmer) and respect `prefers-reduced-motion` globally. Effect-heavy component collections conflict with the "calm" brand and low-end device budgets.
**Revisit:** if choreographed transitions are needed, add `motion` to the marketing app only.

## TD-007: Mobile styling with StyleSheet + shared tokens (no NativeWind yet)
**Status:** Accepted (P0)
**Decision:** `@schoolos/tokens` exports TypeScript values consumed directly by React Native `StyleSheet`. NativeWind's Tailwind v4 version (v5) is still a release candidate.
**Consequences:** Some duplication of component styling between web (Tailwind classes) and mobile (StyleSheet); tokens keep values identical.

## TD-008: Tokens as TypeScript source of truth, CSS generated and checked
**Status:** Accepted and implemented (P0)
**Decision:** `packages/tokens/src/index.ts` is canonical; `css/tokens.css` is generated and committed; a test fails if it is stale or if any semantic colour pair falls below WCAG AA.

## TD-009: ESLint + Prettier instead of Biome
**Status:** Accepted (P0); supersedes the initial Biome choice
**Context:** Biome was first chosen for speed. On the primary development machine, Windows Application Control blocks unsigned native executables (`biome.exe`), so Biome cannot run locally.
**Decision:** ESLint 9 flat config (typescript-eslint, react-hooks, jsx-a11y, @next/next core-web-vitals) plus Prettier, all pure JavaScript. ESLint 9 rather than 10 because `eslint-plugin-jsx-a11y` does not yet declare ESLint 10 support.
**Consequences:** Slower than Biome, but adds Next.js- and a11y-specific rules. `pnpm lint` runs both with `--max-warnings=0`.

## TD-010: TypeScript 6.0 (not 7.0)
**Status:** Accepted (P0)
**Context:** `typescript@latest` resolved to 7.0 (the native Go port), which has no JS compiler API yet. Next.js and Expo tooling depend on that API, and its native binary would also be blocked by Application Control on the dev machine.
**Decision:** Pin `typescript ~6.0.3` everywhere; revisit when the frameworks support TS 7.

## TD-011: FastAPI + SQLAlchemy 2 async + asyncpg + Alembic; stdlib JSON logging
**Status:** Accepted (P0)
**Decision:** Async stack end to end. Structured logging uses a small stdlib JSON formatter (no extra dependency) with request-ID context and sensitive-key redaction. A single error envelope across the API.
**Consequences:** Alembic env uses the async engine; migrations run as the owner role (`SCHOOLOS_MIGRATION_DATABASE_URL`).

## TD-012: Local workaround: SQLAlchemy without C extensions on the dev machine
**Status:** Accepted (local only)
**Context:** Windows Application Control blocks SQLAlchemy's compiled Cython extension and uv-generated `.exe` launchers on the primary dev machine. Other compiled extensions (pydantic-core, asyncpg) load fine.
**Decision:** The venv is created with `python -m venv` (signed launcher). SQLAlchemy is reinstalled as pure Python (`DISABLE_SQLALCHEMY_CEXT=1 uv pip install --reinstall --no-binary sqlalchemy "sqlalchemy[asyncio]"`). Tools are invoked via `uv run --no-sync python -m <tool>`. CI and Docker are unaffected and use normal wheels. Documented in HANDOFF.md.

## TD-013: Background jobs library deferred to P2
**Status:** Closed by TD-046 (M3)
**Decision:** no library was needed. Jobs are kept in PostgreSQL and run by a small worker from the same codebase.

## TD-014: Deterministic, code-generated brand assets
**Status:** Accepted (P0)
**Decision:** The logo and icons are vector geometry in code (`scripts/brand`), with the wordmark outlined from Bricolage Grotesque (OFL) via opentype.js and rasterised with resvg. No image-generation skill was available. The code approach is reproducible, reviewable and verifiable (17 automated checks).

## TD-015: Non-default local ports
**Status:** Accepted (P0)
**Decision:** Marketing on 3100, web on 3200, API on 8000, PostgreSQL on 5442, Redis on 6389 (all overridable) to avoid collisions with other local projects on the standard ports.

## TD-016: Honest P0 surfaces
**Status:** Accepted (P0)
**Decision:** The registration-interest form opens the visitor's email app (`mailto:`) rather than pretending to submit to a backend. Workspace previews are labelled and show the phase in which each area becomes functional. The marketing attendance demo is labelled as a demonstration with fictional names.

## TD-017: Parent authentication by phone number + OTP
**Status:** Accepted 2026-12-14 (product decision); implementation P1
**Decision:** Parents sign in with phone number + 6-digit OTP (5-minute expiry, single-use, 60 s resend cooldown, max 5 attempts per code, per-phone/IP rate limits, enumeration-safe responses, hashed storage, never logged). Access to child data requires a **verified** guardian link. Full specification: SECURITY_REQUIREMENTS.md §3.1.
**Alternatives:** password (high reset burden for low-tech-literacy parents); WhatsApp OTP (possible later channel through the same abstraction).
**Consequences:** SMS cost per login, which is mitigated by long-lived mobile refresh tokens. DLT registration is a prerequisite for production.

## TD-018: MSG91 as initial SMS provider behind a provider abstraction
**Status:** Accepted 2026-12-14; implementation P1
**Decision:** `SmsProvider` protocol with `DevelopmentSmsProvider` (default, no real sends) and `Msg91SmsProvider` (Flow/template API with DLT-mapped templates). SchoolOS generates and verifies OTPs itself; the provider only delivers. Credentials only from environment or Secrets Manager; production refuses the development provider. Details and DLT requirements: `docs/integrations/SMS_PROVIDER_MSG91.md`.
**Consequences:** Switching or adding providers needs only a new adapter and a template mapping.

---

_P1 decisions (identity, tenancy and onboarding). Recorded 2026-12-14; all are pending the P1 review._

## TD-019: Global users with per-school memberships
**Status:** Accepted (P1)
**Decision:** A person is one global `users` row (email, phone or school-issued login ID). All school access comes from `memberships` (school × user × role); one person may hold memberships in several schools and switches between them through a server-side session context. Platform roles live separately in `platform_role_assignments`.
**Alternatives:** per-school user rows (duplicate accounts and passwords for teachers who work at two schools; parents with children at two schools would need two logins).
**Consequences:** global identity must be protected from every individual school. See TD-028 for how the database enforces that.

## TD-020: Transaction-local database scopes, FORCE RLS on every table, no DELETE
**Status:** Accepted (P1)
**Decision:** Each request transaction sets `app.current_school_id`, `app.current_user_id` and `app.scope` (`identity` | `platform` | `registration`) with `set_config(..., true)`. Every P1 table has `ENABLE` + `FORCE` RLS. The runtime role `schoolos_app` owns nothing, is `NOBYPASSRLS` and has no `DELETE`/`TRUNCATE` grant on any P1 table (records are revoked or suspended, never deleted). No context means no rows.
**Consequences:** application bugs that build the wrong query still cannot cross a school boundary. Inserts from scopes that cannot read the row back use client-side UUIDs (no `RETURNING`).

## TD-021: Session model: opaque web cookie + CSRF; mobile rotating refresh tokens
**Status:** Accepted (P1)
**Decision:** Web: random token in `__Host-schoolos_session` (HttpOnly, Secure, SameSite=Lax), only its HMAC stored; unsafe requests need an `X-CSRF-Token` bound to the session plus an allowed `Origin`; the web app proxies `/api/v1` same-origin. Idle 120 min, absolute 12 h. Mobile: 15-minute bearer access token plus a rotating refresh token in SecureStore; reuse of a rotated token revokes the session. Idle 30 days, absolute 90 days.
**Alternatives:** JWTs (no server-side revocation without a deny-list).

## TD-022: Password storage and policy
**Status:** Accepted (P1)
**Decision:** Argon2id (t=3, m=64 MiB, p=4), rehash on login when parameters change. New passwords: **minimum 10, maximum 128 characters**; rejected if on the built-in common-password list or made of fewer than 4 distinct characters; **no composition rules** (NIST SP 800-63B). Verification always performs one Argon2 computation (dummy hash for unknown users) to equalise timing.
**Open item:** checking new passwords against a full breached-password corpus (HIBP k-anonymity range API or an offline list) is **required before production**, not built in P1.

## TD-023: TOTP MFA required for platform super admins and school admins
**Status:** Accepted (P1)
**Decision:** RFC 6238 TOTP, enrolment forced at first sign-in, secret encrypted with AES-GCM (key derived from `SCHOOLOS_SECRET_KEY`), each time step usable once. Teachers and students: optional later; parents use OTP (TD-017) and can never enter staff contexts.

## TD-024: School lifecycle: applications first, school row only on approval
**Status:** Accepted (P1)
**Decision:** Public registration creates a `school_applications` row (`pending`) only. Approval by a platform super admin atomically creates the school (`approved`), the first school-admin membership (`invited`) and a single-use invitation. Setup completion moves the school to `active`; platform can suspend/reactivate. Duplicate applications are prevented by partial unique indexes. Submitting an application grants no access.

## TD-025: Invitation and account-link delivery without a production email provider
**Status:** Accepted (P1), temporary
**Decision:** `SCHOOLOS_EMAIL_PROVIDER` is `development` (Redis outbox, dev/test only) or `disabled`. When nothing can be delivered, the one-time activation/invitation/recovery link is returned **once** to the authorised administrator who created it, to hand over in person. Tokens are stored only as hashes and live in the URL fragment (never sent to servers or logs).
**Consequences:** a production email provider (with SPF/DKIM/DMARC) is required before production.

## TD-026: Central RBAC registry, deny by default
**Status:** Accepted (P1)
**Decision:** Roles: `platform_super_admin` (platform only) and the school roles `school_admin`, `teacher`, `student`, `parent`. Permissions are defined once in `app/core/rbac.py`, mirrored in `packages/types` and checked for parity by a test. Every route declares `require(...)`; a route-enumeration test fails if any non-public route answers unauthenticated. School admins can grant only school roles within their permission (`can_grant`).
**Role changes (P1):** a membership's role is **immutable** (TD-028). To change someone's role, revoke the membership and invite them with the new role; this keeps the audit trail unambiguous and prevents in-place escalation.

## TD-027: Append-only audit enforced by the database
**Status:** Accepted (P1)
**Decision:** `audit_events` (per school, tenant RLS) and `platform_audit_events` (platform and sign-in events). The app role has SELECT + INSERT only, and triggers reject UPDATE/DELETE/TRUNCATE for every role, including the owner. Denials and failed sign-ins are written in their own transaction. Metadata is filtered to exclude secrets.

## TD-028: Database-enforced boundary between a school and global identity (migration 0003)
**Status:** Accepted (P1 security review, 2026-12-14)
**Context:** migration 0002 let any school with a membership for a user UPDATE that user's whole row (email, phone, password hash, TOTP secret, status) and read its credential columns. Because users are global (TD-019), school A could take over an account that a teacher also uses at school B, or a platform account it had linked by membership. Memberships could also be repointed at another person, have their role changed in place, or be marked accepted by the school on the person's behalf. Reactivation trusted the person's *global* "has a password" flag rather than acceptance in *this* school.
**Decision (all enforced in PostgreSQL for the runtime role):**
1. **Credentials split** into `user_credentials` (password hash, TOTP secret, enrolment time, last TOTP step), readable and writable **only** in the `identity` and `platform` scopes. No tenant transaction can see or change a credential.
2. **`users` written only from identity/platform scopes.** A tenant may INSERT a new person only as an un-activated invitee (`status='invited'`, never signed in) and may never UPDATE or DELETE a person. Tenant SELECT stays limited to people with a membership in the current school (profile columns only).
3. **Membership guard trigger** (`app.guard_membership`, every scope): `school_id`, `user_id`, `role`, `created_by`, `created_at` are immutable; `accepted_at` can be set only by the member themself (`app.current_user_id() = user_id`) or the platform scope, and never changes once set; a non-parent membership can be `active` only after acceptance; outside the platform scope a membership cannot be created for a platform staff account (`app.user_has_platform_role`, SECURITY DEFINER, boolean only).
4. **Composite foreign keys:** an invitation must match its membership's school, person **and role**; a guardian link can only reference a membership whose role is `parent` (constant `guardian_links.parent_role`).
5. **Per-school acceptance:** reactivation and admin-started recovery use `memberships.accepted_at`, not the global credential state.
**Alternatives considered:** per-column grants on `users` (impossible with one runtime role that also needs the identity paths); separate runtime roles per scope (two connection pools; larger change, still possible later); per-school user profile tables (more joins, no extra protection once secrets are separate).
**Multi-school support preserved:** any school may invite an existing person; their membership stays `invited` until that person accepts with their existing password. Proven by `tests/test_identity_boundary.py` (19 tests against real PostgreSQL as `schoolos_app`) and by demonstrating the attack succeeds at revision 0002 and fails at 0003.
**Residual:** a school chooses the display name when it *creates* a brand-new invitee; it cannot rename an existing person. Platform staff can still deliberately be made school members from the platform scope.

## TD-029: SMS spend guard in front of every provider
**Status:** Accepted (P1 security review)
**Context:** OTP SMS goes only to eligible parents, but parents are added by school admins. A compromised admin could add many numbers (international numbers passed validation) and trigger up to 10 SMS per number per day: an SMS-pumping / toll-fraud risk that per-phone and per-IP limits do not bound.
**Decision:** `GuardedSmsProvider` wraps every provider (`app/integrations/sms/guard.py`): destination allow-list of country calling codes (`SCHOOLOS_SMS_ALLOWED_COUNTRY_CODES`, default `["91"]`) and a global budget (`SCHOOLOS_SMS_HOURLY_BUDGET` default 500, `SCHOOLOS_SMS_DAILY_BUDGET` default 3000) counted in Redis. Refusals are audited as `auth.otp.delivery` with outcome `denied` and logged as `sms_guard_refused` for alerting. The response to the requester is unchanged (no enumeration). Adding a parent with a number outside the allow-list is refused at invite time (`phone_not_supported`).
**Consequences:** when the budget is exhausted, parents cannot receive codes until the window rolls over; tune the budgets to the pilot size and alert on refusals. MSG91 panel spend alerts remain a second line of defence.

## TD-030: Admin-assisted recovery only for people exclusive to the school
**Status:** Accepted (P1)
**Decision:** A school admin may start a password reset only for an active, accepted teacher or student who belongs to no other school and holds no platform role (`app.user_is_exclusive_to_school`). Everyone else uses self-service "Forgot password". Recovery revokes all of the person's sessions.

## TD-031: Dependency scanning in CI
**Status:** Accepted (P1)
**Decision:** A `dependency-audit` CI job runs `pnpm audit --audit-level high` and `pip-audit` over the exported API lockfile, failing on high/critical findings. Moderate findings are reviewed and recorded in TESTING_REPORT.md. Automated update PRs (Dependabot/Renovate) remain before-production work.

## TD-032: Baseline Content-Security-Policy in P1; nonce-based policy before production
**Status:** Accepted (P1)
**Decision:** Web and marketing send `default-src 'self'`, same-origin `script-src`/`connect-src`/`img-src`/`form-action`, `object-src 'none'`, `base-uri 'self'`, `frame-ancestors 'none'` and (production) `upgrade-insecure-requests`. `'unsafe-inline'` scripts remain for Next.js's inline bootstrap and the theme script (`'unsafe-eval'` and websocket connections only in development). The API sends `default-src 'none'; frame-ancestors 'none'` on JSON responses.
**Why now:** invitation and reset tokens sit in the URL fragment; same-origin `connect-src`/`img-src` stop an injected script from sending them to another origin.
**Before production:** replace `'unsafe-inline'` with per-request nonces (Next.js middleware) and add CSP violation reporting.

## TD-033: Year-scoped academic structure; history is never rewritten
**Status:** Accepted (M2)
**Decision:**
- **Permanent catalogue:** classes, subjects and rooms are permanent school-level rows.
- **Year-scoped rows:** sections, class-subject links, teaching assignments, periods and timetable versions belong to an **academic year**. Next year's "6-A" is a new section, so last year's registers, timetables and reports still resolve to what was true then.
- **No deletion of structure:** structural rows are deactivated or ended, never deleted. The runtime role has no `DELETE` on M2 tables except draft timetable slots.
- **Student life story:** recorded in append-only `student_status_events`.
- **Years:** cannot overlap (GiST exclusion constraint), and only one is active at a time. Closing a year ends its remaining enrollments.

**Alternatives considered:**
- Mutable sections with a separate history table. Every report would need to reconstruct the past.
- Soft-delete flags everywhere. Easy to forget in queries.

## TD-034: Enrollments are date ranges with an exclusive end
**Status:** Accepted (M2)
**Decision:**
- **Placement:** a student is placed in a section by an `enrollments` row, with `enrolled_on` inclusive and `ended_on` **exclusive**.
- **Roster:** the register for date *d* is every enrollment with `enrolled_on ≤ d < ended_on` (or no end).
- **Section moves:** a move effective on *d* ends the old row on *d* and starts the new one on *d*, so the student is on exactly one register that day.
- **Promotion and year close:** both end on `min(today, year end) + 1`, so the student stays on the register through the last day.
- **Transfer or withdrawal:** effective on *d*, removes the student from registers from *d*.
- **New admissions:** enrolled from `max(admission date, year start)`, capped at today.

**Why exclusive:** the first E2E run found a student moved to another section that day listed on both registers, which double-counted the dashboard (7 instead of 6 students). An inclusive end can't represent a same-day move. Regression test: `test_section_change_and_roll_numbers_keep_history`.

## TD-035: CSV import is preview → re-validated, all-or-nothing commit
**Status:** Accepted (M2)
**Decision:**
- **Preview:** validates every row (types, references, duplicates in the file and in the school) and stores a batch for 24 h without writing students.
- **Commit:** locks the batch, **re-validates against current data**, allocates automatic admission numbers in the same transaction, and inserts all valid rows in one transaction. Rows that became invalid are reported, not written.
- **No retained copy:** the batch's stored rows are cleared on commit, so no second copy of personal data remains.
- **Limits:** 2,000 rows and 2 MB per file.
- **Formula injection:** handled on export (cells starting `= + - @` are prefixed with `'`). Input is stored as typed.

Guide: `docs/guides/STUDENT_IMPORT_GUIDE.md`.

## TD-036: Timetable conflicts are explained in the app and made impossible in the database
**Status:** Accepted (M2)
**Decision:**
- **Uniqueness:** within a version, unique constraints on (weekday, period, section), (weekday, period, teacher) and (weekday, period, room) make double-booking impossible, even for concurrent requests.
- **Explanations:** the API pre-checks the same rules and explains each clash in words (who, what, when). If a concurrent write wins, the API maps the constraint violation to the same explanation.
- **Assignment mismatch:** a teacher not assigned that subject for the section produces a warning, not an error, because substitutions are legitimate.
- **Immutability:** published and archived versions can't be changed (trigger `app.guard_timetable_slot`, applied to every role). Edits go into a draft copy, and publishing archives the previous version.

**Tests:** `test_conflicts_are_explained_before_saving`, `test_concurrent_double_booking_is_impossible`, `test_published_versions_are_immutable_history`; E2E step 13.

## TD-037: QR attendance tokens are rotating HMACs bound to school and session; never identity
**Status:** Accepted (M2)
**Decision:**
- **Token:** `SOSQR1.<session>.<window>.<HMAC>`, with a window of `qr_token_seconds` (default 30 s). The current and previous windows are accepted.
- **Key:** derived from the server secret plus a per-session random nonce. **Restart** issues a new nonce, which revokes every earlier token.
- **What is signed:** the school id, so a token is useless in another tenant.
- **Not identity:** attendance is recorded for the authenticated **student** whose enrollment covers the date.
- **Duplicates:** prevented by `uq(session, student)` and `ON CONFLICT DO NOTHING`.
- **Audit and abuse control:** denials are audited in their own transaction, and check-ins are rate-limited to 12 per user per minute.
- **No token table:** tokens are derived from the nonce and are not stored. This replaces the `qr_attendance_tokens` table sketched in P0.

**Residual risks** (proxy scanning with a borrowed phone; live relay within one window): accepted for M2. Device binding and proximity checks are future options, subject to privacy review. Details: `docs/security/ATTENDANCE_QR_SECURITY.md`.

## TD-038: Attendance percentage excludes excused days
**Status:** Accepted (M2)
**Decision:**
- **Formula:** `(present + late) / (present + late + absent)`. Excused days (approved leave) are excluded from the denominator. With nothing counted yet, the result is "no classes yet", not 0% or 100%.
- **Flagging:** students below the school's `min_attendance_percent` are flagged in section summaries and in the class-summary and absence reports.

**Alternative:** counting excused as absent. This penalises approved medical leave, which schools commonly do not.

## TD-039: Student photos stored in PostgreSQL, metadata stripped
**Status:** Accepted (M2), deviation from SECURITY_REQUIREMENTS §6 (S3 + signed URLs)
**Decision:**
- **Storage:** photos (JPEG/PNG/WebP, ≤ 512 KB, type sniffed from the bytes) are stored in `student_photos` under the same RLS as every tenant row.
- **Delivery:** served through a permission-checked endpoint with `Cache-Control: private, no-store` and `nosniff`.
- **Metadata stripping:** EXIF/XMP/text metadata (GPS position, device, time) is **stripped before storing**, by walking the container structure (`app/services/images.py`) without decoding pixels. Malformed files are rejected.

**Why:** no object storage exists yet. At 512 KB per student, a 1,000-student school is under 0.5 GB. This keeps tenant isolation in one enforced place.

**Before scale:** move to object storage with tenant-prefixed keys and short-lived signed URLs. Add a malware-scan step if other file types are accepted.

## TD-040: M2 contract types generated from the API schemas
**Status:** Accepted (M2)
**Decision:**
- **Generation:** `apps/api/scripts/gen_ops_types.py` generates `packages/types/src/operations.ts` from the Pydantic models in `app/schemas/ops.py`. Inputs use validation mode (optional fields stay optional); outputs have every field required.
- **Staleness check:** `tests/test_m2_types_sync.py` fails if the committed file differs from a fresh generation.
- **Formatting:** the file is excluded from Prettier.

This partly closes the P1 gap "OpenAPI → generated TS client" for M2's surface. P1 types remain hand-written.

## TD-041: Every date rule uses the school's own timezone; no school is special-cased
**Status:** Accepted (M2)
**Decision:**
- **Local dates:** "today", working days, holidays, the late threshold, register dates and dashboard periods are all computed in `schools.timezone` (an IANA zone, validated).
- **Configuration, not code:** every operational rule is a per-school setting edited in the UI. These include working days and hours, attendance mode, late minutes, minimum attendance, numbering formats, QR timings and the leave approver.
- **No hard-coding:** nothing about any specific school, including the planned pilot, is hard-coded.

## TD-042: Migrations must not need a superuser
**Status:** Accepted (production readiness)
**Decision:** functions set and restore `app.scope` in their bodies, and Alembic runs in platform scope. 0002 and 0003 were corrected in place because they had run only on development databases; 0005 brings those databases to the same state.
**Why:** managed PostgreSQL gives no superuser. Forced row-level security would otherwise make data copies match no rows, without an error.

## TD-043: Address limits count failures, not people
**Status:** Accepted (production readiness)
**Decision:** a successful sign-in, refresh or code check gives back its count against the address limit. Limits per account are unchanged.
**Why:** a whole school often shares one internet address.

## TD-044: Retention starts with the data nobody needs
**Status:** Accepted (production readiness)
**Decision:** `python -m app.cli purge-expired` erases expired import previews, and check-in addresses after 400 days. Other periods wait for legal advice.

## TD-045: CI actions are pinned to commits
**Status:** Accepted (production readiness)
**Decision:** every action is pinned to the commit of an official release, with the version in a comment. Dependabot proposes updates. CodeQL runs in its own workflow, so the three required check names stay the same.

## TD-046: Background jobs use a PostgreSQL outbox
**Status:** Accepted (M3); closes TD-013
**Decision:** a job is written in the same transaction as the change it belongs to. `python -m app.cli run-worker` claims jobs with `SKIP LOCKED`, retries five times with growing delays, then leaves them visible as failed.
**Why:** a notice can't exist for a change that was rolled back, and no extra service or library is needed at this scale. A queue service can replace it behind `enqueue` later.

## TD-047: Assignment files stay in PostgreSQL for now
**Status:** Accepted (M3)
**Decision:** files are at most 5 MB, typed from their bytes, cleaned of image metadata, and only ever sent as downloads. There is no malware scanner.
**Why:** row-level security and backups cover them without new infrastructure. Object storage and scanning are needed before scale (TD-039).

## TD-048: Nobody both enters and approves marks
**Status:** Accepted (M3)
**Decision:** only the assigned teacher enters marks; administrators approve, reopen and publish, but can't enter. A school can turn approval off. Publication is always a separate step.

## TD-049: Results and report cards are snapshots
**Status:** Accepted (M3)
**Decision:** publishing stores every figure and the rules behind it. A correction is a new version with a reason. Families see the earlier version until the new one is published or the school withdraws it.
**Why:** a card given to a family must match the record years later. Database triggers enforce it.

## TD-050: No grading policy is built in
**Status:** Accepted (M3)
**Decision:** grades, pass rules, absence handling and ranks are set by each school. Without a scheme no grade is shown, and ranks are off until turned on. An undecidable result is left blank.

## TD-051: One owner for each academic scope
**Status:** Accepted (M3)
**Decision:** a teacher's access follows active teaching assignments (section and subject). The class teacher also sees the section's published results and writes report card remarks. Administrators read assignments but don't set or mark them.

## TD-052: Parents see progress, not the child's work
**Status:** Accepted (M3)
**Decision:** a parent sees status, and feedback and marks if the teacher allows it. Answers and files stay between student and teacher.

## TD-053: The agenda is computed, never copied
**Status:** Accepted (M3)
**Decision:** the calendar shows assignments and papers from their own records on each request.

## TD-054: Academic notices don't use SMS
**Status:** Accepted (M3)
**Decision:** notices are in the app, with optional email. Each SMS type needs its own approved DLT template and costs money. Notices never contain marks or student names.

## TD-055: PDFs are drawn on request from the stored card
**Status:** Accepted (M3)
**Decision:** fpdf2 with bundled Noto fonts and HarfBuzz shaping. Output is repeatable byte for byte, so files aren't stored. Opened documents are cleared from the phone on sign-out.

## TD-056: All money is integer minor units; no floating-point arithmetic
**Status:** Accepted (M4)
**Decision:** Every monetary column in PostgreSQL is `bigint` (minor units, e.g., paise), bounded at `100_000_000_000` (₹100 crore, well within JS `Number.MAX_SAFE_INTEGER`). Percentages are stored in basis points (`1% = 100 bp`). Only `share(amount, bp) = (amount * bp + 5000) // 10000` rounds (half up, once per line). Currency is per school (ISO 4217, default `INR`).

## TD-057: Ledger-first accounting with per-student row locking
**Status:** Accepted (M4)
**Decision:** Every student has a single `fee_accounts(school_id, student_id)` row locked with `SELECT ... FOR UPDATE` before any invoice, payment, allocation, credit, or refund write. Balances are derived from append-only `fee_ledger_entries` and `fee_allocations`; mutable balance columns are never trusted as truth. Database triggers prevent editing issued invoices, confirmed payments, approved credits, or processed refunds.

## TD-058: Accountant role separates preparation from approval
**Status:** Accepted (M4)
**Decision:** Added `accountant` to `memberships.role` with TOTP MFA required (`MFA_REQUIRED_ROLES`). Accountants draft plans, issue invoices, request concessions/credits/refunds, record offline payments, and run reports (`fees.manage`, `fees.record_payments`, `fees.reports.read`). Only `school_admin` (`fees.approve`, `fees.gateway.manage`) activates plans, approves concessions/credits/refunds, and configures payment gateways. Optional `finance_settings.second_approver` enforces four-eyes approval even between admins.

## TD-059: Hosted payment links only; never trust browser redirects
**Status:** Accepted (M4)
**Decision:** Online payments use a provider-neutral `PaymentProvider` abstraction (`simulator` built in; `razorpay` Payment Links adapter contract-tested). Payers complete checkout on the provider's hosted page so card numbers, CVVs, and UPI PINs never touch SchoolOS. Browser/app return URLs never mark an order paid; confirmation occurs strictly via raw-body HMAC-SHA256 verified webhooks (deduplicated in `payment_events`) or authenticated server-side provider polling. Live payments default to disabled (`SCHOOLOS_PAYMENTS_LIVE_ENABLED=false`) and are refused outside `production`.

## TD-060: External notifications carry school name only; domain events never depend on delivery
**Status:** Accepted (M4)
**Decision:** External SMS, WhatsApp, and email templates (`outbound.TEMPLATES`) permit only `{school}` — never student names, amounts, marks, or phone numbers. Outbound rows are marked `sending` and committed before calling a provider so crashes become `unknown` rather than duplicate sends. Delivery failures never roll back or alter financial transactions. WhatsApp uses Meta's official Cloud API with approved templates and explicit parent opt-in only.

## TD-061: Controlled parent–school conversations; no child–adult direct messaging
**Status:** Accepted (M4)
**Decision:** Conversations are bound to a verified guardian–student relationship. Teachers can message only verified guardians of students in their actively assigned sections; administrators can oversee, escalate, and close threads; students have no direct-messaging access (`403`).

### TD-062: Institutional Intelligence & Explainable Rules (M5)
**Decision:** All institutional analytics (`GET /api/v1/intelligence/*`) query authoritative operational, published academic, and financial ledger tables directly with migration `0008` composite indexes. Operational insights use deterministic, explainable rules with supporting data and comparison windows; opaque AI student risk scores and automated disciplinary decisions are prohibited.

### TD-063: Per-Request Nonce Content Security Policy (M5)
**Decision:** `apps/web/src/middleware.ts` generates a 128-bit cryptographic nonce per request (`script-src 'self' 'nonce-<nonce>' 'strict-dynamic'`), removing `'unsafe-inline'` from production `script-src`, and passes `x-nonce` to `apps/web/src/app/layout.tsx` for the inline theme bootstrap script.

### TD-064: Encrypted Object Storage & Fail-Closed Malware Scanning (M5)
**Decision:** Attachments use a backend-agnostic `ObjectStorageBackend` (`LocalEncryptedStorage` AES-256-GCM for dev/CI; `S3ObjectStorage` with SSE-KMS for production) and fail-closed `MalwareScanner` (`ClamAVScanner` TCP `INSTREAM` for production; `SignatureScanner` for dev/CI). Downloads require `scan_status == 'clean'`, valid short-lived HMAC signed tokens, active tenant session, and append-only `file_download_audits` logging. Existing BYTEA columns in `academic_files`/`communication_files` remain intact during additive migration `0008`.

### TD-065: Step-Up Re-Authentication & DPDP Consent/Rights Tables (M5)
**Decision:** High-risk actions (such as privacy request resolution) enforce `require_recent_auth()` backed by `sessions.last_reauth_at` and `POST /api/v1/auth/reauthenticate`. Verifiable parental consents (`guardian_consents`) and Data Principal requests (`privacy_requests`) are tenant-isolated with `FORCE ROW LEVEL SECURITY` and audited in `audit_events`.
