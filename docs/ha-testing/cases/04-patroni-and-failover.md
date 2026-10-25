# Patroni and failover (`HA-041`–`HA-056`)

Promotion tests can cause real data loss in an asynchronous cluster. Use disposable data, a known workload, and explicit RPO expectations.

## HA-041 — Patroni process crash or stuck loop
**Inject:** Stop or suspend Patroni on one database VM while observing PostgreSQL and DCS behavior.
**Observe:** Patroni process/loop health, leader key, PostgreSQL state, role checks, and client writes.
**Assert:** No second writable primary appears; the node is recovered or rejoined according to policy.
**Single-host limit:** **Yes** — guest-level process failure is testable.

## HA-042 — PostgreSQL up but Patroni REST/API down
**Inject:** Block or stop the REST endpoint while leaving PostgreSQL reachable on a disposable node.
**Observe:** Direct SQL health, REST status, HAProxy backend state, API alerts, and client routing.
**Assert:** The control/health path failure is visible and the LB does not route writes based solely on a live PostgreSQL port.
**Single-host limit:** **Yes** — REST and SQL paths can be separated between guests.

## HA-043 — Patroni cannot reach etcd
**Inject:** Block etcd client traffic from one Patroni node, then restore it after observing the lease behavior.
**Observe:** DCS request errors, leader-lock renewal, node role, replica state, and client write continuity.
**Assert:** Leadership behavior follows lease policy; no split-brain occurs and restored DCS access returns the node to a safe state.
**Single-host limit:** **Partial** — guest filtering tests DCS isolation, not independent network loss.

## HA-044 — DCS latency or scheduler pause exceeds timing budget
**Inject:** Add bounded DCS network delay or controlled CPU pressure in a disposable run.
**Observe:** Patroni loop duration, etcd request latency, lock-renewal timing, failover events, and client outage.
**Assert:** Record false demotion/failover thresholds and verify no concurrent writable primaries.
**Single-host limit:** **Partial** — induced delay is possible, but shared-host scheduling differs from production.

## HA-045 — No eligible replica during primary failure
**Inject:** Make replicas unavailable or ineligible (for example, stop them or apply a test lag/tag condition), then stop the primary.
**Observe:** Candidate eligibility, Patroni state, DCS lock, and client outage.
**Assert:** Patroni does not promote an ineligible node; availability remains down until safe recovery or operator action.
**Single-host limit:** **Yes** — candidate selection can be tested in a disposable cluster.

## HA-046 — Stale replica promotion and possible transaction loss
**Inject:** Generate committed test markers, pause a replica to create lag, then abruptly stop the primary in a disposable cluster.
**Observe:** Candidate LSN/lag, promoted timeline, client-visible outage, and presence of acknowledged markers after promotion.
**Assert:** Compare missing markers with the declared RPO; never claim zero loss unless the test and replication policy prove it.
**Single-host limit:** **Yes** — asynchronous failover/data comparison is testable locally.

## HA-047 — No synchronous-replication policy
**Inject:** Run acknowledged writes and fail the primary at controlled points; inspect effective synchronous settings before the test.
**Observe:** `synchronous_standby_names`, commit outcomes, replica replay LSN, and marker survival after promotion.
**Assert:** Report whether the configuration provides the desired RPO; do not assume asynchronous replication preserves every acknowledged write.
**Single-host limit:** **Partial** — the policy can be tested, but the single-host setup cannot prove independent synchronous failure domains.

## HA-048 — Failover blocked by configured lag threshold
**Inject:** Create replica lag greater than the configured `maximum_lag_on_failover`, then stop the primary.
**Observe:** Replica lag, candidate eligibility, Patroni logs, DCS leader state, and client outage.
**Assert:** No over-threshold candidate is promoted; the resulting availability impact is recorded and recovery is safe.
**Single-host limit:** **Yes** — the lab's 1 MiB threshold can be exercised with disposable data.

## HA-049 — Old primary not fenced or demoted promptly
**Inject:** Isolate the old primary from DCS while keeping a controlled direct client path; observe behavior through lease expiration.
**Observe:** Patroni role, PostgreSQL read-only/writable state, direct write probe, DCS lock owner, and promotion timing.
**Assert:** Never permit two writable nodes; if fencing cannot be demonstrated, record the safety gap and do not force promotion.
**Single-host limit:** **Partial** — software isolation tests demotion logic but not hardware fencing or severe host stalls.

## HA-050 — No watchdog/fencing protection
**Inject:** Inspect effective Patroni watchdog/fencing configuration; do not cause an unbounded kernel or host stall.
**Observe:** Patroni configuration/status, watchdog device availability, demotion evidence, and operator fencing procedure.
**Assert:** A required fencing control must be present and testable or the risk is explicitly accepted; absence is not a passing fault-injection result.
**Single-host limit:** **No** — physical fencing and hard-stall safety require target hardware/platform support.

## HA-051 — Incorrect manual failover, switchover, or DCS edit
**Inject:** In a disposable cluster, request a controlled failover to a lagging candidate or apply a rehearsed invalid operator action.
**Observe:** Confirmation/guardrails, selected candidate, timeline, role uniqueness, and client results.
**Assert:** Unsafe action is rejected or clearly warned; any forced action is auditable and leaves one writable primary.
**Single-host limit:** **Yes** — operator commands and guardrails can be exercised locally.

## HA-052 — Patroni pause/maintenance state left enabled
**Inject:** Enable pause/maintenance mode, trigger a bounded node fault, then clear pause mode.
**Observe:** Pause state, automatic failover behavior, alerts, roles, and client availability.
**Assert:** The mode's effect is explicit and alerted; clearing it restores expected automation without unsafe promotion.
**Single-host limit:** **Yes** — Patroni control state can be tested with VMs.

## HA-053 — Former primary cannot rejoin via `pg_rewind`
**Inject:** Create a divergent former-primary data copy and remove required rewind WAL in a disposable environment; attempt the documented rejoin.
**Observe:** Rewind exit/logs, WAL availability, timeline, Patroni state, and rebuild duration.
**Assert:** A failed rewind never rejoins as a writable primary; the node is rebuilt from a valid source when required.
**Single-host limit:** **Yes** — rewind/rebuild logic is testable on disposable data.

## HA-054 — Bootstrap race or wrong cluster identity
**Inject:** Start disposable empty nodes with intentionally mismatched scope or DCS identity under controlled conditions.
**Observe:** Bootstrap logs, DCS keys, node identities, data directories, and role counts.
**Assert:** Only the intended cluster bootstraps; mismatched nodes fail clearly rather than silently forming a second cluster.
**Single-host limit:** **Partial** — bootstrap races are testable, while independent-node timing and network variance are limited.

## HA-055 — Patroni configuration drift across nodes
**Inject:** Apply one intentional non-secret config difference to a disposable member and run configuration/role checks.
**Observe:** Rendered/effective settings, Patroni REST responses, replication state, and alerts/diff output.
**Assert:** Drift is detected before it causes inconsistent promotion or PostgreSQL behavior.
**Single-host limit:** **Yes** — rendered config and drift handling are locally testable.

## HA-056 — Patroni REST API outage or compromise
**Inject:** Deny REST access or make a controlled unauthorized API request from a test guest.
**Observe:** Authentication response, API logs, HAProxy checks, endpoint exposure, and alerting.
**Assert:** Unauthorized control is denied, outage is observable, and API failure does not result in unsafe routing.
**Single-host limit:** **Partial** — endpoint controls can be tested, but production network exposure is not represented.
