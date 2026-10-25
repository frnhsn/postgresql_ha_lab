# Compound failures (`HA-123`–`HA-134`)

Compound tests are high risk. Run only after component tests pass, with bounded injection, disposable data, an explicit abort condition, and a recovery operator.

## HA-123 — Primary loss with replica lag and DCS trouble
**Inject:** In a disposable run, create replica lag, isolate the primary from etcd, then stop it under a bounded sequence.
**Observe:** DCS quorum/lock, candidate lag, Patroni roles, client outage, and durable write markers.
**Assert:** No split-brain; promotion follows lag policy and marker loss is compared with the declared RPO.
**Single-host limit:** **Partial** — components can be combined, but their failures are not independent.

## HA-124 — Primary loss with replicas in the same failed host/site
**Inject:** Shut down all database VMs together, then restore them; separately tabletop actual host/site loss.
**Observe:** Client outage, etcd/LB state, local data availability, off-host backups, and recovery time.
**Assert:** Report no in-place database failover during total guest loss and require external restore for actual host loss.
**Single-host limit:** **Partial** — all VMs can be stopped, but physical host-loss behavior cannot be proven.

## HA-125 — PostgreSQL healthy but VIP/VRRP/ARP broken
**Inject:** Keep PostgreSQL services healthy while blocking VIP advertisement/neighbor updates in the guest network.
**Observe:** Direct SQL health, VIP owner, ARP table, and client success through VIP versus direct node address.
**Assert:** Detect client unavailability despite database health; restore routing and verify end-to-end writes.
**Single-host limit:** **Partial** — virtual networking may not reproduce production L2 behavior.

## HA-126 — VIP active and HAProxy alive but no usable backend
**Inject:** Leave HAProxy/Keepalived running while making every primary backend fail health checks.
**Observe:** Process state, VIP reachability, backend eligibility, client SQL/write probe, and alerts.
**Assert:** A live VIP/process is not reported as database availability; no invalid backend accepts writes.
**Single-host limit:** **Yes** — directly testable with the existing component topology.

## HA-127 — DCS majority lost while primary is isolated
**Inject:** In a disposable cluster, isolate the primary and remove etcd majority connectivity with bounded rules.
**Observe:** Quorum, lock expiration, old-primary write state, candidate roles, and client outcome.
**Assert:** No two writable nodes; without proven fencing, do not force promotion and record the safety limitation.
**Single-host limit:** **Partial** — network isolation is possible, but physical partitions and fencing are not represented.

## HA-128 — Failover succeeds but clients retain stale sessions
**Inject:** Fail over the primary while a test client pool holds established connections to the old primary.
**Observe:** Pool state, reset/reconnect times, transaction errors, duplicate markers, and new-primary route.
**Assert:** The client discards stale sessions and resumes safely without duplicating non-idempotent work.
**Single-host limit:** **Partial** — requires a representative client/pool; the lab contains no application workload.

## HA-129 — Bad write replicated everywhere with no PITR
**Inject:** In disposable data, execute a destructive test statement and attempt recovery using available backups/WAL.
**Observe:** Replication of the change, backup/WAL availability, restore point, and marker rows.
**Assert:** If no usable PITR source exists, classify data recovery as failed; replicas are not counted as backups.
**Single-host limit:** **Partial** — replication behavior is testable; independent recovery needs off-host backup/WAL.

## HA-130 — Disk pressure causes WAL, slot, and etcd timing cascade
**Inject:** Apply bounded guest storage pressure and write load while monitoring replication slots and etcd latency; set host abort thresholds.
**Observe:** Free disk, retained WAL, fsync latency, etcd quorum, Patroni loops, lag, and client errors.
**Assert:** Detect the cascade and recover without filling shared host storage or allowing unsafe promotion.
**Single-host limit:** **Partial** — shared storage and resources make effects coupled and unlike independent production hosts.

## HA-131 — Network partition, VRRP split ownership, and stale client routing
**Inject:** In an isolated run, partition LB peer traffic, cause controlled VIP ownership ambiguity, and probe from separate guest clients.
**Observe:** VIP presence, ARP/MAC tables, HAProxy backends, client destination, and write markers.
**Assert:** Detect routing inconsistency and duplicate ownership; after healing, converge to one owner and one writable primary.
**Single-host limit:** **Partial** — guest partitions are possible, but real L2/client-network separation is absent.

## HA-132 — Site loss plus local state/backup loss
**Inject:** Tabletop loss of the host and its local state/backups; restore only from a separately located copy if available.
**Observe:** Off-host Terraform/config state, backup/key availability, alternate compute, and restore duration.
**Assert:** Recovery succeeds without local artifacts or the missing dependency is recorded as a DR blocker.
**Single-host limit:** **No** — this host cannot simulate a site loss while independently retaining recovery infrastructure.

## HA-133 — Concurrent maintenance with a pre-existing failed node
**Inject:** Stop one disposable node, then run a maintenance action against another member using the proposed safe rollout procedure.
**Observe:** etcd quorum, available database candidates, restart concurrency, VIP, and client writes.
**Assert:** Automation detects reduced redundancy and blocks unsafe concurrent maintenance or preserves service safely.
**Single-host limit:** **Yes** — guest failures and deployment ordering are testable.

## HA-134 — Security compromise plus backup deletion/encryption
**Inject:** In a disposable backup namespace, use a low-privilege test identity to attempt unauthorized modification/deletion; do not run ransomware.
**Observe:** Access denials, immutable-copy status, audit/alert path, and restore availability from a protected copy.
**Assert:** Compromised identity cannot destroy every recovery point and unauthorized actions are alerted.
**Single-host limit:** **Partial** — access-control drills are possible, but independent immutable storage and real compromise are not represented.
