# Testing Report: P0

**Date:** 2026-12-14 · **Machine:** Windows 11, Node 24.18, pnpm 11.22, Python 3.14.7, uv 0.12.5, Docker 29.9
**Rule:** a check is reported as passing only if it actually ran and passed in this session.

## Summary

| # | Check | Command | Result |
|---|---|---|---|
| 1 | Frozen install | `pnpm install --frozen-lockfile` | ✅ |
| 2 | Lint (ESLint, 0 warnings) + format (Prettier) | `pnpm lint` | ✅ (after fixing 2 errors, 2 warnings, and formatting drift found during the run) |
| 3 | Typecheck: 7 projects | `pnpm typecheck` | ✅ tokens, types, api-client, ui, marketing, web, mobile |
| 4 | Design tokens: WCAG AA contrast (light + dark), role parity, CSS in sync | `pnpm --filter @schoolos/tokens test` | ✅ 39/39 |
| 5 | Roles, permissions, navigation invariants | `pnpm --filter @schoolos/types test` | ✅ 17/17 |
| 6 | API client: success, error envelope, network error, timeout | `pnpm --filter @schoolos/api-client test` | ✅ 4/4 |
| 7 | Brand assets: sizes, ICO, iOS opacity, Android safe zone, appiconset, a11y names | `pnpm --filter @schoolos/brand-tools test` | ✅ 17/17 |
| 8 | Marketing production build | `pnpm --filter @schoolos/marketing build` | ✅ 10 static routes |
| 9 | Web production build | `pnpm --filter @schoolos/web build` | ✅ 6 static + 30 SSG routes |
| 10 | API lint / format | `ruff check .` / `ruff format --check .` | ✅ |
| 11 | API types (mypy strict) | `mypy app` | ✅ 18 files, 0 issues |
| 12 | Migrations | `alembic downgrade base` → `alembic upgrade head` → `alembic current` | ✅ `0001 (head)` |
| 13 | API tests incl. **RLS on real PostgreSQL 17** | `pytest -v -rs` | ✅ 14/14, 0 skipped |
| 14 | RLS flags in the database | `pg_class.relrowsecurity/relforcerowsecurity`, `pg_roles.rolbypassrls` | ✅ both tables t/t; `schoolos_app` bypassrls = f |
| 15 | Live readiness (API → Postgres + Redis) | `GET /api/v1/health/ready` | ✅ `{"status":"ok", database ok, redis ok}` |
| 16 | Mobile config and dependency health | `npx expo-doctor` | ✅ 20/20 (after fixing 2 issues) |
| 17 | Mobile Android bundle | `npx expo export --platform android` | ✅ Hermes bytecode 5.3 MB |
| 18 | Mobile iOS bundle | `npx expo export --platform ios` | ✅ Hermes bytecode 5.3 MB |
| 19 | API Docker image | `docker build -f infrastructure/docker/api.Dockerfile` then run | ✅ builds (309 MB), `/health/live` OK, runs as user `schoolos` |
| 20 | Visual QA: rendered UI | Playwright + Chrome (script outside repo) | ✅ see below |
| 21 | Secret hygiene | `git add -A --dry-run` scan; `git check-ignore` | ✅ only `.env.example` files tracked; `.env`, `.venv` ignored |

**Totals:** 77 JS unit tests + 14 API tests = **91 automated tests, all passing.**

## API test detail

```
test_liveness                                          PASSED
test_request_id_and_security_headers                   PASSED
test_unsafe_request_id_is_replaced                     PASSED
test_unknown_route_uses_error_envelope                 PASSED
test_validation_errors_do_not_echo_input               PASSED
test_app_errors_and_unhandled_errors                   PASSED
test_production_rejects_dev_credentials                PASSED
test_production_rejects_wildcard_cors                  PASSED
test_no_tenant_context_sees_nothing                    PASSED   (RLS, real Postgres)
test_tenant_sees_only_own_rows                         PASSED   (RLS)
test_cannot_write_into_another_tenant                  PASSED   (RLS WITH CHECK)
test_audit_events_are_append_only                      PASSED   (grants)
test_tenant_context_does_not_leak_across_transactions  PASSED   (pooled connection)
test_set_tenant_rejects_untrusted_strings              PASSED
```

## Visual QA

Pages: marketing home and register; web home, design system, teacher workspace and parent results. Viewports: 1440×900 and 390×844, in light and dark themes (20 screenshots).

| Check | Result |
|---|---|
| Browser console errors / page errors | ✅ 0 on every page |
| Horizontal overflow at 390 px and 1440 px | ✅ 0 px (after fixes: the hero headline, role tab strip and attendance grid were overflowing by 18 px on mobile; fixed with `min-w-0` on grid children and responsive headline sizing) |
| Attendance demo interaction (mark Absent, then Submit; confirmation shown) | ✅ |
| Theme bootstrap (no flash; dark tokens applied) | ✅ by inspection |
| Mobile badge stretching on web previews | ✅ fixed (`self-start`) |
| Brand assets inspected visually (logo, app icon, dark vertical lockup, OG image) | ✅ OG image recomposed after first review |

Selected screenshots: `docs/assets/screenshots/`.

## Problems found and fixed during validation

1. Token test script passed a directory to `node --test`, so the glob was fixed.
2. Brand generator read a pooled `Buffer`'s whole backing `ArrayBuffer`; fixed by slicing by offset.
3. Brand verifier measured the safe zone with symbol padding; corrected to the visible artwork extent.
4. `@schoolos/tokens` was missing from the web app's dependencies (typecheck caught it).
5. Expo doctor: removed the obsolete `android.edgeToEdgeEnabled`; deduplicated `react-dom` with a pnpm override.
6. A settings test read the developer's `.env`; isolated with `_env_file=None`.
7. Lint: an unused catch binding; a heading-content a11y finding (CardTitle now renders children explicitly).
8. Mobile overflow on the marketing home (three causes, above).

## Skipped or not verified

| Item | Reason |
|---|---|
| Running the mobile app on a device or emulator | No Android emulator or iOS simulator in this environment; config and bundles were verified instead |
| Screen-reader walkthrough (NVDA / TalkBack / VoiceOver) | Not available here; semantic roles and labels were reviewed in code and enforced by jsx-a11y lint |
| GitHub Actions CI run | Nothing pushed (awaiting approval); the workflow mirrors the locally verified commands |
| Lighthouse / Core Web Vitals | Not run in P0; recommended for P4 |
| Docker Compose `full` profile (API container plus deps together) | The image was built and smoke-tested standalone; the compose `api` service was not started |

## Environment-specific notes

Windows Application Control on this machine blocks some unsigned executables (uv's venv launcher, pytest/uvicorn `.exe` shims, SQLAlchemy's Cython extension, `biome.exe`). Workarounds are in HANDOFF.md §Local environment notes. They do not change project configuration for CI or Docker.
