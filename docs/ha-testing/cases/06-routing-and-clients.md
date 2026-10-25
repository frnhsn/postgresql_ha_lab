# Routing and clients (`HA-077`–`HA-090`)

Use a real client probe through the VIP. PostgreSQL sessions do not migrate during failover; measure reconnect and transaction outcomes.

## HA-077 — One load balancer fails
**Inject:** Stop one LB VM or its HAProxy/Keepalived service while the other remains healthy.
**Observe:** VIP owner, ARP/neighbor state, client errors/reconnects, and backend status.
**Assert:** The surviving LB serves the VIP and a client completes a write/read within the declared RTO.
**Single-host limit:** **Yes** — guest/LB failure behavior is testable.

## HA-078 — Both load balancers fail
**Inject:** Stop HAProxy/Keepalived on both LB VMs in a disposable run.
**Observe:** VIP reachability, direct PostgreSQL health, client outage, and recovery after bringing LBs back.
**Assert:** VIP service is unavailable while both LBs are down; restoration returns exactly one VIP owner and client service.
**Single-host limit:** **Yes** — both guest services can be stopped; this does not model shared host failure.

## HA-079 — HAProxy process alive but unusable
**Inject:** Keep HAProxy running while blocking its backend path or applying a known-bad test configuration in a disposable run.
**Observe:** Process check, HAProxy frontend/backend health, VIP ownership, and client write/read result.
**Assert:** A live process is not accepted as proof of usable routing; detect VIP remaining active with no usable backend.
**Single-host limit:** **Yes** — this directly tests the current process-only Keepalived check limitation.

## HA-080 — HAProxy has no healthy primary backend
**Inject:** Make all database backends fail their primary checks while leaving the LB service up.
**Observe:** Backend health, VIP status, client connection/error timing, and Patroni roles.
**Assert:** No non-primary is selected for writes; failure is promptly visible and recovery works after a primary returns.
**Single-host limit:** **Yes** — backend health behavior is testable.

## HA-081 — Keepalived fails while HAProxy remains healthy
**Inject:** Stop Keepalived on the active LB while leaving HAProxy running.
**Observe:** VIP ownership, neighbor table, HAProxy availability on both nodes, and client outcome.
**Assert:** VIP is acquired by the peer and remains reachable; exactly one owner is observed after convergence.
**Single-host limit:** **Yes** — Keepalived service failure can be tested between VMs.

## HA-082 — HAProxy health check is wrong or inconclusive
**Inject:** In a disposable run, configure an incorrect health path/expected status and reload HAProxy.
**Observe:** Check responses, backend state, Patroni role endpoints, and client routing.
**Assert:** Validation catches the bad check or the test detects false-up/false-down routing; rollback restores correct behavior.
**Single-host limit:** **Yes** — config and check behavior are directly testable.

## HA-083 — Failover resets established sessions
**Inject:** Hold a test connection/transaction through the VIP, then fail or promote the primary.
**Observe:** Session resets, transaction state, reconnect time, retry count, and write marker outcome.
**Assert:** Existing session loss is expected and documented; client reconnects without duplicate unsafe writes.
**Single-host limit:** **Yes** — TCP session behavior can be measured locally.

## HA-084 — Client retries absent or unsafe
**Inject:** Interrupt client connectivity around a test request using a controlled network cut.
**Observe:** Retry count/backoff, duplicate request IDs, transaction errors, and completion markers.
**Assert:** Non-idempotent operations are not blindly duplicated; the client reaches a known result or reports uncertainty.
**Single-host limit:** **Partial** — use a representative client harness; the lab has no production application stack.

## HA-085 — Commit outcome ambiguous after connection loss
**Inject:** Cut the client connection around COMMIT in a disposable transaction test.
**Observe:** Client error/timestamp, server commit log/marker, retry behavior, and final row state.
**Assert:** The test classifies committed, aborted, or unknown outcomes and validates reconciliation/idempotency logic.
**Single-host limit:** **Partial** — database/client ambiguity is testable, but application-specific reconciliation is not present.

## HA-086 — Connection pool retains stale connections/endpoints
**Inject:** Use a small test connection pool, fail over the primary, and observe pool recovery.
**Observe:** Pool active/idle counts, stale socket errors, reconnect time, transaction failures, and saturation.
**Assert:** Pool discards broken sessions and resumes traffic without retaining the former primary indefinitely.
**Single-host limit:** **Partial** — requires a representative pool; no application pool is defined in this lab.

## HA-087 — Proxy capacity exhausted
**Inject:** Open bounded concurrent sessions near and beyond configured HAProxy `maxconn` in a disposable run.
**Observe:** HAProxy sessions/queue/errors, guest CPU/memory, PostgreSQL connections, and client latency.
**Assert:** Capacity rejection is observable and bounded; service recovers when load drains without exhausting host resources.
**Single-host limit:** **Yes** — configured proxy limits are testable, but performance results are not production benchmarks.

## HA-088 — Long-lived sessions or transactions delay recovery
**Inject:** Hold an idle-in-transaction or long-running test session while performing a controlled failover.
**Observe:** Session termination, locks, transaction rollback, client timeout, and failover completion.
**Assert:** The failover completes safely and client recovery is bounded; no assumption is made that sessions migrate.
**Single-host limit:** **Yes** — PostgreSQL and TCP behavior are testable.

## HA-089 — VIP failover not reachable from all client networks
**Inject:** Probe VIP from each available guest/host-side network and temporarily filter one path.
**Observe:** Route/ARP state and success rate by source network.
**Assert:** Document which client paths reach the VIP and reject claims about unrepresented networks.
**Single-host limit:** **Partial** — only the shared host-side libvirt client network is represented, not separate production client networks.

## HA-090 — No read-routing endpoint
**Inject:** Exercise the documented client endpoint contract with read and write traffic; do not invent a replica endpoint.
**Observe:** Configured endpoints, query destination, primary load, and client errors.
**Assert:** If read scaling is a requirement, fail the contract check when no read endpoint exists; otherwise record it as out of scope.
**Single-host limit:** **Yes** — endpoint/configuration behavior can be checked, though read routing is not currently configured.
