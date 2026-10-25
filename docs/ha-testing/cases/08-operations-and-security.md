# Operations, security, and observability (`HA-101`–`HA-122`)

Automation and security drills must use disposable credentials and targets. The current deployment playbooks are not fault-injection playbooks.

## HA-101 — Ansible restarts etcd members together
**Inject:** In the lab, apply a harmless etcd config change that triggers handlers across the group.
**Observe:** Restart ordering, member health, quorum, DCS writes, and client/Patroni state.
**Assert:** A rolling procedure preserves quorum; if all members restart together, record the availability failure and require a safer rollout.
**Single-host limit:** **Yes** — Ansible orchestration and guest behavior are testable.

## HA-102 — Ansible restarts all Patroni/PostgreSQL nodes together
**Inject:** Apply a harmless database config change that restarts Patroni on all database guests.
**Observe:** Restart concurrency, primary availability, DCS state, promotion, client writes, and replica recovery.
**Assert:** Maintenance policy prevents simultaneous loss of all database nodes or records the resulting outage for a non-rolling rollout.
**Single-host limit:** **Yes** — deployment ordering is testable on the VMs.

## HA-103 — Maintenance reboots nodes in unsafe order
**Inject:** Rehearse an intentionally unsafe reboot order in a disposable cluster with one failure already present.
**Observe:** etcd quorum, PostgreSQL candidates, client outage, and recovery sequence.
**Assert:** Runbook/automation blocks or warns on loss of quorum/redundancy; normal order restores service safely.
**Single-host limit:** **Yes** — reboot order and guest behavior are testable.

## HA-104 — Partial automation run or failed handler
**Inject:** Interrupt a disposable Ansible run after a selected task/host and resume after recording state.
**Observe:** Per-node config versions, service states, handler results, idempotence, and cluster health.
**Assert:** Partial state is detectable and rerun converges safely without restarting all members unexpectedly.
**Single-host limit:** **Yes** — interrupted automation can be simulated locally.

## HA-105 — Invalid configuration not caught before rollout
**Inject:** Supply invalid etcd, Patroni, Keepalived, or HAProxy test config to a disposable VM and run preflight/deploy validation.
**Observe:** Validation command results, service state, logs, and whether other nodes were changed.
**Assert:** Invalid config is rejected before broad rollout; currently validate coverage gaps are documented rather than assumed.
**Single-host limit:** **Yes** — config checks and handler effects are testable.

## HA-106 — Package or image change introduces regression
**Inject:** Upgrade one disposable guest/package/image at a time to a candidate version, retaining a rollback path.
**Observe:** Exact versions, startup, replication, Patroni/etcd health, client probe, and rollback result.
**Assert:** Candidate is accepted only if health and data behavior remain correct; rollback restores the prior baseline.
**Single-host limit:** **Partial** — package regression can be tested, but production repositories and hardware differ.

## HA-107 — Terraform state loss, corruption, or drift
**Inject:** Work only on a copied state and disposable resources; test state backup/reconciliation after a simulated missing state file.
**Observe:** State/resource mapping, VM inventory, plan output, and accidental replacement risk.
**Assert:** Recovery reconciles state without destroying database VMs; never edit or remove the actual lab state for the test.
**Single-host limit:** **Partial** — state recovery is testable with copies; production backend/locking is not represented.

## HA-108 — Accidental destroy/recreate or wrong target
**Inject:** Run safety checks with a deliberately wrong inventory/target and a non-executing plan; do not issue a real destroy.
**Observe:** Target allowlist, confirmation behavior, planned resources, and refusal logs.
**Assert:** Unsafe target/action is refused before destructive commands run.
**Single-host limit:** **Yes** — guardrails and dry-run behavior can be checked locally.

## HA-109 — Credential rotation is incomplete
**Inject:** Rotate one disposable database/replication/REST credential while intentionally leaving one consumer stale.
**Observe:** Authentication failures by component, replication state, client connectivity, and secret update logs.
**Assert:** Rotation procedure identifies every consumer and restores service without exposing secrets in output.
**Single-host limit:** **Yes** — credential coordination is testable with disposable secrets.

## HA-110 — No monitoring for quorum, lag, disk, WAL, failover, VIP, or backups
**Inject:** Trigger selected safe faults and verify each required signal reaches the monitoring/alert destination.
**Observe:** Metric freshness, alert timestamp/severity, delivery, and missing-signal detection.
**Assert:** Each critical condition has a timely alert; if no monitoring stack exists, mark this control unimplemented/failed.
**Single-host limit:** **Yes** — alert logic can be tested if a receiver is configured.

## HA-111 — Alerting path fails or alerts are noisy
**Inject:** Disable a sandbox alert receiver or generate bounded duplicate/noisy events.
**Observe:** Delivery errors, alert backlog, deduplication, operator notification, and recovery.
**Assert:** Alert transport failure is itself visible and critical alerts remain distinguishable.
**Single-host limit:** **Partial** — requires representative external alerting services.

## HA-112 — No application-level synthetic check
**Inject:** Keep the TCP port open while denying authentication or making a test query/write fail.
**Observe:** Port-level versus SQL-level probe results, alerting, and client-facing status.
**Assert:** Monitoring detects a failed SQL transaction even when `pg_isready`/TCP checks pass.
**Single-host limit:** **Yes** — SQL probes can run from lab clients.

## HA-113 — Logs/metrics unavailable during incident
**Inject:** Stop a disposable log/metrics agent or block its collection path while generating a safe test fault.
**Observe:** Agent status, scrape/log gaps, alerting on telemetry loss, and local journal availability.
**Assert:** Missing observability is detected and enough local evidence remains for diagnosis.
**Single-host limit:** **Partial** — depends on a representative centralized telemetry stack.

## HA-114 — Runbook or operator knowledge missing
**Inject:** Conduct a timed tabletop or supervised recovery drill using a selected scenario and current runbook only.
**Observe:** Decision time, command accuracy, escalation, safety checks, and recovery duration.
**Assert:** Operator can complete the documented procedure or every ambiguity is recorded and fixed before production use.
**Single-host limit:** **Yes** — tabletop and guest-level drills are possible.

## HA-115 — SSH/Ansible/controller credential compromise
**Inject:** Use a sandbox account/key with intentionally limited/revoked permissions; do not disclose or steal real credentials.
**Observe:** Authentication/audit logs, access boundaries, key revocation, and alert delivery.
**Assert:** Unauthorized access is denied or detected and revocation does not expose production secrets.
**Single-host limit:** **Partial** — account controls can be exercised, but external identity/security systems may be absent.

## HA-116 — Plaintext etcd traffic
**Inject:** Capture traffic on the lab network and attempt a non-destructive client connection from an unauthorized guest.
**Observe:** TLS negotiation or plaintext payload, authentication response, and DCS exposure.
**Assert:** Record encryption/authentication status; the shown HTTP etcd URLs fail a requirement for protected production transport.
**Single-host limit:** **Yes** — traffic and endpoint configuration can be inspected locally.

## HA-117 — Plaintext Patroni REST traffic
**Inject:** Capture a test REST request and verify transport security without using real production credentials.
**Observe:** TLS status, authentication headers, API exposure, and network access controls.
**Assert:** Credentials/control traffic are encrypted or the security gap is documented; basic auth over HTTP is not considered encrypted.
**Single-host limit:** **Yes** — transport behavior can be checked on the lab network.

## HA-118 — Plaintext PostgreSQL client/replication traffic
**Inject:** Capture a controlled lab client/replication connection and inspect negotiated TLS state.
**Observe:** SSL status, certificate validation, client configuration, and packet contents.
**Assert:** Production TLS requirements are met or the absence is recorded; never capture real user data.
**Single-host limit:** **Yes** — current and proposed connection encryption can be checked.

## HA-119 — Overbroad network access
**Inject:** Probe database, etcd, Patroni REST, SSH, and LB ports from allowed and denied test guests.
**Observe:** Reachability matrix, firewall/HBA decisions, logs, and unexpected listeners.
**Assert:** Only intended sources can reach each service; unexpected access is denied and documented.
**Single-host limit:** **Yes** — guest-network exposure can be assessed.

## HA-120 — Secrets exposed in files, logs, backups, or process/config access
**Inject:** Run a controlled audit using disposable secrets; inspect rendered config permissions, logs, archives, and command output.
**Observe:** File ownership/mode, secret occurrences, backup access, and Ansible log redaction.
**Assert:** Secrets are not exposed beyond intended service identities and are absent from logs/artifacts.
**Single-host limit:** **Yes** — guest files and automation output can be inspected.

## HA-121 — Supply-chain compromise
**Inject:** Do not install malicious packages; test image/package provenance, checksum/signature verification, and version pinning with benign artifacts.
**Observe:** Source/repository identity, signatures, SBOM/provenance records, dependency versions, and approval logs.
**Assert:** Untrusted or unverified artifacts are rejected before deployment.
**Single-host limit:** **Partial** — verification logic is testable, but real upstream compromise cannot be safely reproduced.

## HA-122 — Compliance, audit, or key-management failure
**Inject:** Run a tabletop/configuration audit against the applicable control set and identify a deliberately missing test control.
**Observe:** Evidence completeness, key ownership/rotation records, access logs, retention, and findings.
**Assert:** Every required control has evidence or a tracked exception; this is not a runtime HA pass/fail alone.
**Single-host limit:** **Partial** — lab evidence can be reviewed, but production compliance scope is broader.
