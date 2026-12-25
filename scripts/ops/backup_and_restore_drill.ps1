<#
.SYNOPSIS
  Automated encrypted PostgreSQL backup & isolated restore drill for SchoolOS (Workstream F).
  Uses .NET AES-256-CBC + PBKDF2-SHA256 encryption and restores into a temporary isolated database.
  NEVER touches or restores over the live development/production database.
#>
param(
  [string]$Container = "schoolos-postgres-1",
  [string]$SourceDb = "schoolos",
  [string]$DrillDb = "schoolos_restore_drill",
  [string]$BackupDir = "C:\Users\NIKITH\.gemini\antigravity\brain\69b693f2-bb32-47a2-9d04-5b2f77c0db5b\scratch\backups"
)

$ErrorActionPreference = "Stop"
New-Item -ItemType Directory -Force -Path $BackupDir | Out-Null
$ts = Get-Date -Format "yyyyMMdd_HHmmss"
$dumpFile = Join-Path $BackupDir "schoolos_$ts.dump"
$encFile = "$dumpFile.enc"
$decFile = "$dumpFile.restored"
$shaFile = "$dumpFile.sha256"

Write-Output "=== 1. Creating PostgreSQL custom-format backup ($SourceDb) ==="
$swBackup = [System.Diagnostics.Stopwatch]::StartNew()
docker exec $Container pg_dump -U schoolos -d $SourceDb -Fc -f "/tmp/backup_$ts.dump"
docker cp "${Container}:/tmp/backup_$ts.dump" $dumpFile
docker exec $Container rm -f "/tmp/backup_$ts.dump"
$swBackup.Stop()
$origHash = (Get-FileHash -Path $dumpFile -Algorithm SHA256).Hash
Set-Content -Path $shaFile -Value "$origHash  schoolos_$ts.dump"
Write-Output "Backup size: $((Get-Item $dumpFile).Length) bytes | SHA256: $origHash | Duration: $($swBackup.Elapsed.TotalSeconds.ToString('F2'))s"

Write-Output "=== 2. Encrypting backup artifact (AES-256-CBC + PBKDF2-SHA256) ==="
$pass = "drill-ephemeral-key-$ts"
$salt = New-Object byte[] 16
[System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($salt)
$kdf = New-Object System.Security.Cryptography.Rfc2898DeriveBytes($pass, $salt, 100000, [System.Security.Cryptography.HashAlgorithmName]::SHA256)
$aes = [System.Security.Cryptography.Aes]::Create()
$aes.KeySize = 256
$aes.Key = $kdf.GetBytes(32)
$aes.GenerateIV()
$plainBytes = [System.IO.File]::ReadAllBytes($dumpFile)
$encBytes = $aes.CreateEncryptor().TransformFinalBlock($plainBytes, 0, $plainBytes.Length)
$outStream = [System.IO.File]::Create($encFile)
$outStream.Write($salt, 0, 16)
$outStream.Write($aes.IV, 0, 16)
$outStream.Write($encBytes, 0, $encBytes.Length)
$outStream.Close()
Write-Output "Encrypted size: $((Get-Item $encFile).Length) bytes"

Write-Output "=== 3. Decrypting & verifying SHA-256 integrity ==="
$swRestore = [System.Diagnostics.Stopwatch]::StartNew()
$allEnc = [System.IO.File]::ReadAllBytes($encFile)
$dSalt = $allEnc[0..15]
$dIv = $allEnc[16..31]
$dCipher = $allEnc[32..($allEnc.Length - 1)]
$dkdf = New-Object System.Security.Cryptography.Rfc2898DeriveBytes($pass, $dSalt, 100000, [System.Security.Cryptography.HashAlgorithmName]::SHA256)
$daes = [System.Security.Cryptography.Aes]::Create()
$daes.KeySize = 256
$daes.Key = $dkdf.GetBytes(32)
$daes.IV = $dIv
$decBytes = $daes.CreateDecryptor().TransformFinalBlock($dCipher, 0, $dCipher.Length)
[System.IO.File]::WriteAllBytes($decFile, $decBytes)
$decHash = (Get-FileHash -Path $decFile -Algorithm SHA256).Hash
if ($decHash -ne $origHash) { throw "SHA-256 mismatch after decryption!" }
Write-Output "Decryption SHA-256 verified: MATCH"

Write-Output "=== 4. Isolated Restore Drill into temporary database ($DrillDb) ==="
docker cp $decFile "${Container}:/tmp/restore_$ts.dump"
docker exec $Container psql -U schoolos -d postgres -c "DROP DATABASE IF EXISTS $DrillDb;"
docker exec $Container psql -U schoolos -d postgres -c "CREATE DATABASE $DrillDb OWNER schoolos;"
docker exec $Container pg_restore -U schoolos -d $DrillDb --no-owner --role=schoolos "/tmp/restore_$ts.dump"
$swRestore.Stop()
Write-Output "Restore duration: $($swRestore.Elapsed.TotalSeconds.ToString('F2'))s"

Write-Output "=== 5. Post-Restore Integrity Verification ==="
docker exec $Container psql -U schoolos -d $DrillDb -v ON_ERROR_STOP=1 -c "
  SELECT version_num AS alembic_head FROM alembic_version;
  SELECT count(*) AS total_tables,
         count(*) FILTER (WHERE relrowsecurity AND relforcerowsecurity) AS force_rls_tables
  FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
  WHERE n.nspname = 'public' AND c.relkind = 'r';
  SELECT rolname, rolsuper, rolbypassrls FROM pg_roles WHERE rolname = 'schoolos_app';
  SELECT count(*) AS ledger_entries, coalesce(sum(amount_minor), 0) AS net_ledger_minor FROM fee_ledger_entries;
  SELECT count(*) AS stored_objects FROM stored_objects;
"

Write-Output "=== 6. Cleaning up isolated drill database & temp files ==="
docker exec $Container psql -U schoolos -d postgres -c "DROP DATABASE IF EXISTS $DrillDb;"
docker exec $Container rm -f "/tmp/restore_$ts.dump"
Remove-Item -Force -ErrorAction SilentlyContinue $decFile, $dumpFile
Write-Output "Restore drill COMPLETED successfully."
