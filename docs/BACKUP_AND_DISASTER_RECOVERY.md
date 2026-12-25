# Backup & Disaster Recovery (Workstream F)

**Automation:** `scripts/ops/backup_and_restore_drill.ps1`

## 1. Recovery Objectives & Honest Assessment

| Objective | Pilot Target | Cloud Design Capability (Not Yet Provisioned) | Local Drill Measured (Verified) |
|---|---|---|---|
| **RPO** | 15 minutes | **≤ 5 minutes** (RDS PostgreSQL automated backups + WAL archiving for PITR — **not externally verified yet**) | N/A (single logical dump; no WAL streaming locally) |
| **RTO** | 4 hours | **~20–45 minutes** (RDS PITR / snapshot restore + ECS cutover — **not externally verified yet**) | **12.18 seconds** (10.35 MB DB restored into isolated local DB) |

> [!NOTE]
> Local restore testing proves backup encryption, SHA-256 integrity, schema/migration restoration, `FORCE RLS` preservation, and ledger consistency. Cloud RPO/RTO verification (RDS PITR, cross-AZ failover, S3 backup replication) remains a **Gate B external blocker** until AWS staging/production infrastructure is provisioned.

## 2. Backup Architecture

- **Production (RDS PostgreSQL 17):** KMS-encrypted automated daily snapshots (30-day retention in production, 7-day in staging) + continuous WAL archiving to S3 for PITR, plus weekly logical `pg_dump -Fc` encrypted with AES-256 and stored in a separate S3 bucket with Object Lock/versioning.
- **Pre-Migration Rule:** Always take a verified `pg_dump -Fc` backup before applying any Alembic migration. Never restore over a live database.

## 3. Verified Isolated Restore Drill Evidence (2026-12-25)

Executed `scripts/ops/backup_and_restore_drill.ps1` against real PostgreSQL 17 (`schoolos` → encrypted AES-256-CBC + PBKDF2-SHA256 → decrypted & SHA-256 verified → restored into isolated `schoolos_restore_drill` → verified → dropped):

- **Backup size:** `10,350,479` bytes (`2.30s`) · **SHA-256:** `697C86880E8918BEE056622E8BCCD70BC4DAB3A788FEC3F9D80AB7DC296688BE`
- **Encryption:** AES-256-CBC + PBKDF2-SHA256 (100,000 iterations), decrypted SHA-256 **MATCH**
- **Isolated restore time:** **12.18 seconds**
- **Post-restore integrity checks:**
  - `alembic_version`: `0008`
  - `total_tables`: `92`, `force_rls_tables`: `91` (every tenant table has `FORCE ROW LEVEL SECURITY`)
  - `schoolos_app`: `rolsuper = f`, `rolbypassrls = f`
  - `fee_ledger_entries`: `571` rows, net minor balance `134,675,880` (intact)
  - `stored_objects`: present & queryable
- **Cleanup:** Temporary `schoolos_restore_drill` database dropped cleanly; live development database untouched.
