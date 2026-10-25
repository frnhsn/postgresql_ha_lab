# PostgreSQL, replication, and data integrity (`HA-057`–`HA-076`)

Data-damaging cases require disposable databases and a verified restore path. Preserve a timestamped test-write ledger outside the database being tested.

## HA-057 — Primary PostgreSQL crash
**Inject:** Abruptly stop PostgreSQL on the current primary VM.
**Observe:** Client write/read probe, promotion time, Patroni roles, replica lag, and committed test markers.
**Assert:** Exactly one replacement primary is available through the VIP and marker loss is within the declared RPO.
**Single-host limit:** **Yes** — guest/process failure is testable; asynchronous replication may lose recent acknowledged writes.

## HA-058 — Replica PostgreSQL crash
**Inject:** Stop PostgreSQL on one replica VM while the primary and other replica stay available.
**Observe:** Replica count, Patroni state, primary writes, remaining replica lag, and rejoin/rebuild time.
**Assert:** Primary service continues; reduced redundancy is visible and the failed replica safely catches up or rebuilds.
**Single-host limit:** **Yes** — replica service failure is directly testable.

## HA-059 — PostgreSQL OOM kill or memory pressure
**Inject:** Apply bounded memory pressure or a cgroup memory limit to one disposable database VM.
**Observe:** Memory/swap, OOM events, PostgreSQL/Patroni process state, query latency, and client failures.
**Assert:** OOM is detected, failover remains safe, and the test cannot exhaust host memory.
**Single-host limit:** **Partial** — guest limits can be tested, but host memory is shared by all VMs.

## HA-060 — Connection exhaustion
**Inject:** Open bounded concurrent sessions until the test connection limit is reached.
**Observe:** Active/idle connections, `max_connections`, memory, HAProxy sessions, SQL errors, and client latency.
**Assert:** Capacity behavior is observable, clients receive bounded failures, and sessions drain/recover after load stops.
**Single-host limit:** **Yes** — connection limits are testable on the lab nodes.

## HA-061 — CPU saturation, long queries, or lock contention
**Inject:** Run bounded CPU-intensive queries, a controlled lock holder, or query load on a disposable database.
**Observe:** CPU/load, query and lock waits, connection count, Patroni loop, etcd latency, and client p95/p99 latency.
**Assert:** Alert/timeout behavior is captured and the workload is stopped before impacting the host beyond limits.
**Single-host limit:** **Partial** — host contention couples all guests and may not match production workload capacity.

## HA-062 — WAL volume exhaustion
**Inject:** On a disposable VM with a capped test filesystem, generate writes until the test WAL capacity is low; never fill host storage.
**Observe:** `pg_wal`/filesystem free space, WAL generation rate, commit errors, replication, and alerts.
**Assert:** Capacity alert fires before write outage; after cleanup/rebuild, PostgreSQL and replicas recover.
**Single-host limit:** **Partial** — guest-level exhaustion is possible but all backing storage is on the same host.

## HA-063 — Replication slot retains WAL
**Inject:** Pause/disconnect a replica that has a replication slot while primary writes continue at a bounded rate.
**Observe:** Slot `restart_lsn`, retained WAL bytes, disk free space, lag, and alerts.
**Assert:** Retention is detected and bounded; reconnecting or safely removing the test slot restores capacity without losing required WAL.
**Single-host limit:** **Yes** — PostgreSQL slot behavior is testable on a disposable cluster.

## HA-064 — Replication credentials, HBA, or sender limits are wrong
**Inject:** In a disposable run, use an invalid replication password/HBA rule or lower sender capacity.
**Observe:** Replication connection errors, `pg_stat_replication`, WAL sender use, logs, lag, and alert delivery.
**Assert:** Replication failure is detected promptly and configuration correction restores streaming without unsafe promotion.
**Single-host limit:** **Yes** — these PostgreSQL configuration paths are testable.

## HA-065 — Replication lag grows beyond recovery capacity
**Inject:** Pause a replica or add bounded write load until lag crosses a configured threshold.
**Observe:** Write/replay LSNs, lag duration/bytes, retained WAL, candidate eligibility, and catch-up time.
**Assert:** Lag alerts fire and promotion eligibility follows policy; the replica catches up or is rebuilt safely.
**Single-host limit:** **Yes** — lag and recovery can be measured locally.

## HA-066 — Replication stops without timely alerting
**Inject:** Block replication traffic while leaving the primary available.
**Observe:** Replica state/lag, alert timestamps, monitoring delivery, and client write success.
**Assert:** A replication alert fires within the configured detection target; if monitoring is absent, record the scenario as failed/unimplemented.
**Single-host limit:** **Yes** — failure and alert path can be exercised; current lab alerting may not exist.

## HA-067 — Data-page, filesystem, or hardware corruption
**Inject:** Use a known-corrupt disposable backup/page fixture and run integrity checks; never flip bits in live VM disks.
**Observe:** PostgreSQL checksum/amcheck errors, startup/recovery logs, replica behavior, and restore result.
**Assert:** Corruption is detected and a verified recovery source is selected; do not count a replicated corrupt copy as protection.
**Single-host limit:** **Partial** — fixtures can test detection but not physical hardware corruption or independent replicas.

## HA-068 — WAL corruption or missing WAL
**Inject:** In a disposable clone, make a required WAL segment unavailable/corrupt and attempt recovery or replica catch-up.
**Observe:** Recovery logs, requested WAL, archive lookup, replica state, and restore outcome.
**Assert:** Missing/corrupt WAL is detected and recovery follows the documented archive/rebuild path.
**Single-host limit:** **Partial** — copy-based recovery tests do not emulate physical WAL-device failures.

## HA-069 — Bad PostgreSQL parameter change
**Inject:** Apply an invalid or unsafe test parameter in a disposable config and perform reload/restart as appropriate.
**Observe:** Config validation, startup/reload logs, node readiness, Patroni roles, and client access.
**Assert:** Invalid config is rejected or causes an observable contained failure; service recovers after rollback.
**Single-host limit:** **Yes** — configuration behavior is directly testable.

## HA-070 — Extension, library, or OS package incompatibility
**Inject:** On a disposable clone, test a mismatched extension/library/package version during restart or upgrade.
**Observe:** Package versions, extension availability, PostgreSQL startup, logs, and replication compatibility.
**Assert:** Incompatibility is caught before rollout or the node is safely rolled back/rebuilt.
**Single-host limit:** **Partial** — package behavior can be tested, but not the production repository/supply chain.

## HA-071 — Major PostgreSQL upgrade failure
**Inject:** Rehearse an interrupted or failed major-version upgrade on a disposable data copy.
**Observe:** Upgrade logs, data/catalog state, service startup, replica compatibility, rollback/restore duration.
**Assert:** No production data is modified; recovery follows a tested rollback or restore plan within defined objectives.
**Single-host limit:** **Partial** — upgrade tooling can be exercised, but only a disposable copy is safe.

## HA-072 — Vacuum, wraparound, bloat, or long-transaction pressure
**Inject:** Generate bounded table bloat/long transactions and inspect vacuum thresholds; do not deliberately approach wraparound danger.
**Observe:** Dead tuples, transaction age, vacuum progress, table/index size, locks, latency, and alerts.
**Assert:** Operational thresholds are visible and maintenance restores health; wraparound is tested by policy/config review, not dangerous exhaustion.
**Single-host limit:** **Partial** — bounded workload is testable, but meaningful scale and time horizons differ.

## HA-073 — Incorrect schema migration or application release
**Inject:** Apply a deliberately faulty migration or incompatible release to a disposable database/application probe.
**Observe:** Migration outcome, SQL errors, replicated schema state, application probe, and rollback behavior.
**Assert:** Release checks detect the failure and the documented rollback/forward-fix restores service; HA is not counted as protection from bad writes.
**Single-host limit:** **Yes** — migration behavior can be tested with disposable data.

## HA-074 — Accidental DROP, TRUNCATE, or mass UPDATE
**Inject:** Execute a controlled destructive SQL statement against a disposable database, then rehearse PITR/restore.
**Observe:** Statement audit/log, replica propagation, backup/WAL recovery point, and restored data markers.
**Assert:** All replicas reflecting the mistake is expected; recovery restores the pre-error state within declared RPO/RTO.
**Single-host limit:** **Partial** — bad-write replication is testable; dependable recovery needs valid off-host backup/WAL.

## HA-075 — Malicious write or ransomware-like event
**Inject:** Use a harmless test table to simulate unauthorized writes and backup deletion attempts; never run real ransomware.
**Observe:** Authentication/audit events, replicated changes, backup immutability/access logs, and alerting.
**Assert:** Unauthorized action is denied/detected and protected recovery points remain available.
**Single-host limit:** **Partial** — safe access-control drills are possible; host-wide encryption/destruction must not be simulated here.

## HA-076 — Sequence, extension, or external-side-effect assumptions
**Inject:** Fail over around a transaction that writes a test marker and triggers a controlled external callback/sequence use.
**Observe:** Database marker, sequence value, callback count, retry behavior, and transaction outcome ambiguity.
**Assert:** Application behavior is idempotent or detects/reconciles duplicate/missing side effects after reconnect.
**Single-host limit:** **Partial** — an external test service can be used, but its production failure domain is not represented.
