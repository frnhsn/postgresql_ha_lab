# etcd DCS (`HA-028`–`HA-040`)

Quorum-loss, corruption, and membership-recovery tests are disposable-cluster scenarios. Never delete or rewrite live etcd data to simulate a fault.

## HA-028 — One etcd member fails
**Inject:** Stop etcd on one member VM.
**Observe:** Health of the remaining endpoints, quorum/leader, Patroni DCS access, and database writes.
**Assert:** The two remaining members retain quorum and the database remains coordinated; restarting the member restores three healthy endpoints.
**Single-host limit:** **Yes** — one guest/service failure is directly testable.

## HA-029 — Two etcd members fail
**Inject:** Stop two etcd members in a disposable cluster, one at a time, and leave the third running.
**Observe:** Quorum, DCS write errors, Patroni leader-lock renewal/demotion, roles, and client write results.
**Assert:** No new leader is elected without quorum and no split-brain occurs; recovery follows the documented member restart procedure.
**Single-host limit:** **Yes** — member/quorum behavior is testable; it does not simulate shared-host loss.

## HA-030 — etcd process crash or guest reboot
**Inject:** Crash or restart one etcd process/VM while the other members remain healthy.
**Observe:** Restart time, member health, quorum continuity, DCS latency, and Patroni events.
**Assert:** Quorum survives one member loss and the restarted member rejoins without manual data replacement.
**Single-host limit:** **Yes** — process and VM lifecycle are testable.

## HA-031 — etcd disk full, slow, or unhealthy
**Inject:** Use a capped disposable etcd data volume or bounded I/O pressure; do not fill a guest root or host disk.
**Observe:** Free bytes/inodes, fsync/commit latency, etcd alarms/errors, quorum, and Patroni lease state.
**Assert:** Storage degradation is detected before unsafe behavior; recover by freeing/replacing test storage and verify quorum.
**Single-host limit:** **Partial** — guest storage symptoms are testable but share host capacity and I/O.

## HA-032 — etcd data, WAL, or snapshot corruption
**Inject:** Corrupt a copy of an etcd data directory or snapshot in an isolated restore exercise; never alter live data.
**Observe:** Startup/restore errors, endpoint health, member consistency, and recovered DCS keys.
**Assert:** Corruption is detected and recovery uses a validated snapshot/rebuild procedure, not an unsafe in-place guess.
**Single-host limit:** **Partial** — fixtures exercise recovery paths, not hardware-induced corruption.

## HA-033 — etcd quota or excessive key growth
**Inject:** In a disposable cluster, configure a low test quota or generate bounded test keys until the quota alarm is reached.
**Observe:** etcd quota alarms, write failures, compaction/defrag state, Patroni DCS errors, and logs.
**Assert:** Capacity alerts fire before cluster coordination is impaired; cleanup/compaction restores writes.
**Single-host limit:** **Yes** — quota behavior is software-level and testable.

## HA-034 — Bad membership change or stale member record
**Inject:** In an isolated etcd cluster, execute a documented add/remove/replacement sequence with one intentionally stale member record.
**Observe:** Member list, peer URLs, quorum, endpoint health, and Patroni DCS operations.
**Assert:** The procedure detects incorrect membership and restores the intended three-member configuration without losing quorum.
**Single-host limit:** **Yes** — membership workflows are testable with disposable members.

## HA-035 — etcd data directory deleted or reused
**Inject:** On a disposable member only, move aside or replace its data directory and follow the official rejoin/rebuild procedure.
**Observe:** Member identity, cluster ID, logs, quorum, and restored member health.
**Assert:** A blank/stale member is not allowed to form an unintended cluster; it rejoins the existing cluster safely.
**Single-host limit:** **Yes** — but only with disposable etcd data and tested recovery instructions.

## HA-036 — Wrong cluster token, endpoints, or Patroni scope
**Inject:** Render an intentionally mismatched config in a disposable cluster, then run preflight/deployment validation.
**Observe:** Rendered endpoint/scope values, etcd keys, Patroni membership, and startup errors.
**Assert:** Configuration mismatch is rejected or clearly diagnosed before it can create a second logical cluster.
**Single-host limit:** **Yes** — configuration validation is testable locally.

## HA-037 — Unsafe recovery after losing etcd majority
**Inject:** In a disposable environment, lose quorum and rehearse snapshot restore/member reset using a deliberately stale snapshot.
**Observe:** Snapshot revision/time, restored DCS keys, Patroni cluster state, database timelines, and role transitions.
**Assert:** Recovery procedure detects stale/inconsistent DCS state and requires an explicit safe reconciliation before promotion.
**Single-host limit:** **Partial** — recovery logic is testable, but not true independent majority loss.

## HA-038 — etcd snapshot/restore procedure missing or untested
**Inject:** Restore a known etcd snapshot to a clean disposable cluster or record that no valid snapshot is available.
**Observe:** Snapshot freshness, restore duration, key consistency, endpoint health, and Patroni recovery.
**Assert:** A documented restore completes and matches the expected DCS state; absence of backup is a failed recovery test.
**Single-host limit:** **Partial** — local restore can be tested; independent backup survival requires off-host storage.

## HA-039 — Unauthorized etcd access or tampering
**Inject:** From an untrusted test VM/network, attempt unauthenticated reads and controlled writes against the lab etcd endpoint.
**Observe:** Access outcome, packet capture, etcd audit/service logs, DCS key changes, and alerts.
**Assert:** Untrusted access is denied and tampering is detected; do not modify production keys.
**Single-host limit:** **Yes** — endpoint exposure can be assessed on this virtual network.

## HA-040 — etcd transport has no TLS/authentication
**Inject:** Capture test-network etcd traffic and attempt a non-destructive connection from an unauthorized guest.
**Observe:** Whether traffic is plaintext, endpoint access controls, and credential/data exposure.
**Assert:** Record whether transport is encrypted and access authenticated; this lab's shown HTTP configuration should be reported as a finding, not a passing control.
**Single-host limit:** **Yes** — configuration and packet behavior can be verified in the lab.
