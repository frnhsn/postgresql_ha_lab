# Backup and disaster recovery (`HA-091`–`HA-100`)

Patroni replicas provide availability, not independent backups. Restore tests must use disposable targets and backups outside the failed host.

## HA-091 — No usable base backup
**Inject:** In a disposable recovery exercise, make the database data copy unavailable and attempt restore from the approved backup catalog.
**Observe:** Backup inventory, restore errors, recovery-point age, and whether a clean PostgreSQL instance can be built.
**Assert:** Restore succeeds from a verified base backup or the test explicitly fails because none exists; never use a live data directory.
**Single-host limit:** **Partial** — restore can be rehearsed, but host-loss recovery requires off-host backups.

## HA-092 — No WAL archive or point-in-time recovery path
**Inject:** Create a disposable marker transaction, remove/withhold the required test WAL from the restore path, and request a target time.
**Observe:** Archive configuration, WAL availability, recovery logs, and restored marker boundary.
**Assert:** PITR reaches the requested point only when required WAL exists; missing archive is a failed recovery capability.
**Single-host limit:** **Partial** — capability can be tested locally only if an archive target is configured.

## HA-093 — Backups share the failed host/disk/account
**Inject:** Tabletop host-loss scenario and verify backup access from a clean alternate environment; do not destroy local copies.
**Observe:** Backup location, credentials, network dependencies, and restore access without the host.
**Assert:** Backups on the same host are classified as unavailable for host-loss recovery; require an off-host copy.
**Single-host limit:** **No** — this lab cannot cause independent physical host loss while preserving another local system.

## HA-094 — Backup stale, incomplete, or silently failing
**Inject:** In a backup copy/catalog, withhold a file or use a deliberately stale test backup and attempt validation/restore.
**Observe:** Backup age, manifest/checksum status, job logs, restore errors, and data markers.
**Assert:** Validation detects missing/stale content before an incident; restore success is not inferred from job exit alone.
**Single-host limit:** **Yes** — backup validation can be tested if a backup process exists.

## HA-095 — Restore procedure untested
**Inject:** Restore the latest approved backup and WAL to a fresh disposable database VM/cluster.
**Observe:** Restore duration, recovery point, SQL consistency checks, marker rows, and client readiness.
**Assert:** Recovery meets owner-defined RPO/RTO and data checks; absent targets/backup make the case blocked, not passed.
**Single-host limit:** **Partial** — restore mechanics can be tested, but alternate-host capacity and independence cannot.

## HA-096 — Backup key or credentials lost/compromised
**Inject:** Use a sandbox key/credential copy that is intentionally unavailable or revoked, then test controlled rotation/recovery.
**Observe:** Decryption/authentication outcome, audit log, key custody, and restore path after rotation.
**Assert:** Key loss is detected and documented recovery works; real production keys must never be revoked for this test.
**Single-host limit:** **Partial** — credential workflows are testable, not external key-provider disaster behavior.

## HA-097 — Retention, immutability, or deletion protection fails
**Inject:** Attempt to delete/overwrite a protected test backup with a low-privilege identity.
**Observe:** Object/file permissions, immutability response, audit logs, retention expiry, and alerts.
**Assert:** Unauthorized deletion is denied or alerted and at least one protected recovery copy remains.
**Single-host limit:** **Partial** — depends on a representative backup storage target outside the host.

## HA-098 — RPO/RTO and recovery runbook undefined
**Inject:** Conduct a timed tabletop exercise using a selected failure scenario and ask operators to identify objectives and steps.
**Observe:** Decisions, escalation time, target values, runbook gaps, and estimated recovery duration.
**Assert:** Owners provide measurable RPO/RTO and an unambiguous recovery sequence; unresolved targets are recorded as blockers.
**Single-host limit:** **Yes** — tabletop and runbook validation need no additional failure domain.

## HA-099 — No cross-region/site standby or restore capacity
**Inject:** Tabletop loss of the host/site and attempt to identify an alternate restore target and network cutover path.
**Observe:** Alternate compute/storage availability, backup access, credentials, DNS/client switch, and capacity.
**Assert:** A real alternate target is demonstrated or the absence is explicitly recorded; local VMs do not count as DR capacity.
**Single-host limit:** **No** — there is no alternate site in the lab.

## HA-100 — etcd restore and PostgreSQL restore are out of sync
**Inject:** In a disposable drill, pair a deliberately older etcd snapshot with a selected PostgreSQL backup and execute the recovery runbook.
**Observe:** Snapshot and backup times/revisions, Patroni DCS keys, database timeline/LSN, and role selection.
**Assert:** Inconsistent state is detected and reconciled before clients are allowed to write.
**Single-host limit:** **Partial** — coordinated restore logic is testable, but independent backup-domain recovery is not.
