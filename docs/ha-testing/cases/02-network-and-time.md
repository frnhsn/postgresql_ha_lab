# Network and time (`HA-011`–`HA-027`)

Network rules must be narrowly scoped, time-bounded, and automatically removed. A rule that cuts off Ansible access can strand the test.

## HA-011 — etcd quorum partition
**Inject:** Block selected etcd peer links between guests to isolate one member from the other two.
**Observe:** etcd endpoint health, leader/quorum status, Patroni DCS errors, database roles, and client writes.
**Assert:** The majority retains quorum; the minority cannot create a second writable primary; healing restores membership.
**Single-host limit:** **Partial** — guest firewall partition tests protocol behavior, not physical network fault independence.

## HA-012 — Asymmetric network partition
**Inject:** Drop traffic in only one direction between selected guest pairs using temporary firewall rules.
**Observe:** Per-direction connectivity, etcd peer state, replication, Patroni leader state, and client probes.
**Assert:** No split-brain occurs; degraded connectivity is observable and normal operation returns after rules are removed.
**Single-host limit:** **Partial** — software filtering approximates asymmetric paths but shares the host bridge.

## HA-013 — Database node partition from etcd
**Inject:** Block etcd client traffic from the current primary while preserving selected client/replication paths.
**Observe:** DCS renewals, Patroni role transitions, direct writes to old primary, promotion state, and client-visible outage.
**Assert:** At most one node is writable; the isolated node stops serving as primary according to policy and rejoins safely.
**Single-host limit:** **Partial** — guest-level filtering tests the control path, not independent network failure.

## HA-014 — Primary-to-replica partition
**Inject:** Block replication traffic between the primary and one replica without blocking other cluster paths.
**Observe:** `pg_stat_replication`, replica replay LSN/lag, slot/WAL retention, Patroni state, and storage use.
**Assert:** The replica is marked stale/degraded, lag is visible, and it catches up or is rebuilt after recovery.
**Single-host limit:** **Partial** — the network symptom is testable, but not a production switch/rack partition.

## HA-015 — Load-balancer-to-database partition
**Inject:** Block PostgreSQL traffic from one HAProxy VM to the database VMs.
**Observe:** HAProxy backend state, VIP owner, client connection errors, and direct database health.
**Assert:** The isolated LB stops routing to unreachable backends; the other LB works if its paths remain healthy.
**Single-host limit:** **Yes** — guest firewall behavior can be tested on this host.

## HA-016 — Load-balancer-to-Patroni REST partition
**Inject:** Block port 8008 from an LB to selected Patroni nodes while leaving PostgreSQL port access intact.
**Observe:** HAProxy health-check results, backend eligibility, PostgreSQL reachability, and client errors.
**Assert:** A node without a valid primary check is not selected for writes; restoring REST access restores correct backend state.
**Single-host limit:** **Yes** — the control/check path can be isolated between guests.

## HA-017 — etcd client or peer port filtered
**Inject:** Separately block etcd client port 2379 and peer port 2380 in a disposable run.
**Observe:** Patroni DCS connectivity, etcd member/quorum status, errors, and role transitions.
**Assert:** The corresponding failure is detected and no unsafe promotion occurs; connectivity restoration recovers the cluster.
**Single-host limit:** **Yes** — guest-level port filtering directly exercises these paths.

## HA-018 — PostgreSQL port filtered
**Inject:** Block port 5432 for a selected client or replica path.
**Observe:** Client and replication probes, Patroni REST role responses, backend health, and lag.
**Assert:** The affected path fails clearly without falsely treating a port-open health check as end-to-end success.
**Single-host limit:** **Yes** — the port path is directly testable between VMs.

## HA-019 — Patroni REST port filtered
**Inject:** Block port 8008 from the LB or monitoring client to a selected database VM.
**Observe:** REST reachability, HAProxy backend status, direct SQL availability, and monitoring alerts.
**Assert:** The unavailable health/API path is reported; routing does not send writes to an unverified node.
**Single-host limit:** **Yes** — guest-level network filtering is testable.

## HA-020 — Latency, packet loss, or congestion
**Inject:** Add bounded delay/loss to selected guest interfaces with `tc netem`; use automatic rollback and conservative limits.
**Observe:** RTT/loss, etcd request latency, Patroni loop timing, replication lag, client latency, and failovers.
**Assert:** Record the point where SLOs or cluster timing fail; healing returns the cluster to a stable state.
**Single-host limit:** **Partial** — virtual-network impairment is testable but shares host CPU and networking.

## HA-021 — MTU or fragmentation problem
**Inject:** Lower MTU on a disposable guest interface or drop selected larger packets.
**Observe:** Small/large packet probes, retransmits, replication, etcd traffic, and client errors.
**Assert:** Detect path-MTU failures even when simple small health checks succeed; restore the original MTU cleanly.
**Single-host limit:** **Partial** — this tests guest networking, not the full production network path.

## HA-022 — Routing table, interface, or address change
**Inject:** In a disposable VM, alter a route/interface/address used by one service, with out-of-band rollback.
**Observe:** Advertised/connect addresses, route tables, peer reachability, VIP binding, and service logs.
**Assert:** Misadvertised or unreachable addresses are detected and restored without leaving stale membership.
**Single-host limit:** **Partial** — local routes can be tested, but not production routing convergence.

## HA-023 — VIP collision or DHCP allocation
**Inject:** In an isolated virtual network only, assign a duplicate test VIP or reserve a simulated conflicting lease.
**Observe:** ARP/MAC changes, duplicate-address warnings, client routing, and Keepalived ownership.
**Assert:** The conflict is detected; no test uses a colliding address on the host's real network.
**Single-host limit:** **Partial** — isolated duplicate-address behavior can be approximated, not real LAN DHCP behavior.

## HA-024 — ARP/VRRP blocked or not propagated
**Inject:** Filter VRRP/GARP-related traffic or neighbor updates between the two LB guests.
**Observe:** VIP ownership, neighbor tables, client connection success from each test location, and Keepalived logs.
**Assert:** Detect when VIP ownership changes but clients cannot reach the new owner; restore traffic and confirm convergence.
**Single-host limit:** **Partial** — the virtual bridge may not reproduce physical switch or cloud network policy.

## HA-025 — VRRP partition and dual VIP ownership
**Inject:** Block unicast VRRP peer traffic between LBs in an isolated lab network.
**Observe:** VIP address presence on both VMs, ARP responses, Keepalived state, and client routing.
**Assert:** Record whether split ownership occurs and ensure cleanup returns exactly one intended VIP owner.
**Single-host limit:** **Partial** — software partition is possible, but the bridge is not an independent production L2 domain.

## HA-026 — Clock skew or unstable time sync
**Inject:** Apply a bounded time offset in disposable VMs or pause time-sync service; avoid altering the host clock.
**Observe:** Clock offset, service logs, lease/failover timing, TLS validation if configured, and timestamp ordering.
**Assert:** Alerts identify skew and the cluster returns to synchronized time without unsafe role changes.
**Single-host limit:** **Partial** — guest clock skew can be tested; physical clock and production time-service behavior cannot.

## HA-027 — DNS or service-discovery error
**Inject:** Return a wrong or stale name only to a disposable client/test resolver; cluster peers currently use configured IPs.
**Observe:** Resolver answers, client destination, connection failures, and service endpoint health.
**Assert:** Clients detect stale/wrong answers and recover after cache/record correction; do not infer Patroni DNS behavior if IPs are used.
**Single-host limit:** **Partial** — client-side DNS behavior can be tested, but the current lab's static-IP cluster paths do not exercise production DNS.
