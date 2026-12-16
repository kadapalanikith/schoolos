# Backup and restore runbook

**Status:** the procedure was rehearsed on 2026-12-15 on a local PostgreSQL 17 with invented data.
**No production environment exists, so no production backup is running.**

## Targets to agree with the school

| | Proposal |
|---|---|
| Most data that may be lost | 5 minutes (point-in-time recovery) |
| Longest outage | 4 hours |
| Backups kept | 35 days, encrypted, in India |

Deleted personal data survives in backups until they expire. Tell the school this when it asks for erasure.

## What must be backed up

1. The PostgreSQL database. It also holds student photos.
2. `SCHOOLOS_SECRET_KEY`, separately, in the secret manager. Without it, administrators' authenticator secrets cannot be decrypted and they must enrol again.

Redis holds only rate limits and short-lived codes. It does not need a backup.

## Restore

1. Create an empty database and the `schoolos_app` role (not a superuser, no `BYPASSRLS`).
2. Restore into the new database, never over the damaged one:
   ```bash
   pg_dump -Fc -U <backup role> <database> > schoolos.dump
   pg_restore --exit-on-error -U <owner> -d <new database> schoolos.dump
   ```
   Forced row-level security hides rows from the owner too, so the dump role needs `BYPASSRLS` (or superuser).
   Without it, `pg_dump` stops with an error. Managed snapshots are not affected.
3. Run `alembic upgrade head` as the owner.
4. Check before reconnecting the application:
   - Row counts match the source.
   - Every table except `alembic_version` has `relforcerowsecurity`.
   - As `schoolos_app`, `SELECT count(*) FROM students` returns 0 without a school context.
   - Updating `audit_events` fails.
5. Point the application at the new database, then run `python -m app.cli purge-expired`.

## Rehearsal result

The dump took under 1 second and the restore under 3 seconds for a small database. Row counts matched in every table. The only schema
differences were how PostgreSQL prints equivalent check constraints. All checks in step 4 passed.
Repeat with realistic volumes in the hosted environment before a pilot, then every quarter.

## Scheduled job

Run `python -m app.cli purge-expired` daily. It erases expired import previews, check-in addresses after 400 days, notices after 180 days and finished jobs after 30 days. No scheduler is set up yet.
