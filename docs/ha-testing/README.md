# Patroni HA Failure-Test Plan

This documentation catalogs 134 production-oriented failure scenarios and
describes how to test the portions that this lab can represent. It is a test
plan, not an assertion that these scenarios have already been automated or
executed.

## Architecture

The lab creates eight KVM/libvirt VMs on one physical host:

| Role | Members | Lab services |
| --- | ---: | --- |
| Database | `pg1`–`pg3` | PostgreSQL 16, managed by Patroni |
| DCS | `etcd1`–`etcd3` | Three-member etcd cluster |
| Client routing | `lb1`–`lb2` | HAProxy and Keepalived VIP |

Clients connect through the Keepalived virtual IP on a shared client libvirt
network used by both load balancers. The PostgreSQL/Patroni and etcd traffic
uses separate service-zone networks, while Ansible connects over a dedicated
management network. HAProxy checks Patroni's primary endpoint and sends
PostgreSQL connections to the current primary. Patroni uses etcd for cluster
coordination and leadership.

The three service zones are logical network partitions on one host, not
independent physical or cloud failure domains. Host firewall filtering is
managed only by explicit deployment/teardown targets and is scoped to the lab's
`inet pg_ha_lab` table; it is not part of test, format, or validation commands.

The VMs separate processes and guest operating systems, but they do **not**
separate physical failure domains. A host power, kernel, hypervisor, or storage
failure can affect all database nodes, the etcd quorum, and both load balancers
at once. The lab can exercise guest/service failures and parts of guest-network
behavior; it cannot demonstrate survival of a physical-host failure. A host
restart exercise measures restart and recovery behavior, not host-level HA.

The lab's current `make verify` checks a healthy baseline. It does not inject
faults, prove an RPO/RTO, run a sustained application workload, or validate
backup restoration. The cases below are proposals until implemented and run.

## Test workflow

Run one bounded scenario at a time in an explicitly selected, disposable test
cluster. Do not point fault-injection playbooks at production. Destructive disk,
data, quorum, and combined-failure scenarios require a disposable cluster and a
known rebuild or restore path.

1. **Preflight and safety gate:** Require an explicit inventory/target, scenario
   ID, operator confirmation for destructive cases, healthy baseline, sufficient
   free host resources, and a documented cleanup path. Refuse ambiguous or
   production targets. Arrange automatic rollback for network rules that could
   interrupt the Ansible control path.
2. **Baseline:** Verify etcd health and Patroni roles. Confirm exactly one
   primary and two replicas. Start a client probe that records timestamped
   connection outcomes and durable, uniquely identified test writes.
3. **Capture starting state:** Record the primary identity, PostgreSQL timeline
   and LSN on each database node, replica lag, etcd quorum/member health, VIP
   owner, and relevant resource levels. Use an external client for client-visible
   availability measurements.
4. **Inject one fault:** Use the scenario's Ansible task or script with an
   explicit target, bounded duration, and a cleanup action. Combined tests are
   run only after their individual component cases are understood.
5. **Observe:** Collect client probe results plus case-specific PostgreSQL,
   Patroni, etcd, HAProxy/Keepalived, OS, network, and storage evidence. Use
   timestamps from a synchronized clock where available.
6. **Assert:** Check the scenario's expected state, including role uniqueness,
   client write/read behavior, data markers, replica recovery, and recorded
   downtime. A listening port or running process alone is not proof of service.
7. **Heal and verify recovery:** Remove the injected fault even when an earlier
   assertion fails. Confirm the cluster returns to one primary and two replicas,
   replicas catch up, the VIP routes correctly, and the client probe succeeds.
   Rebuild or restore the disposable cluster when required.
8. **Save evidence:** Store scenario ID, commit/configuration, target, injection
   and cleanup timestamps, metrics/logs, assertions, outage duration, data
   comparison, and any deviations from expected behavior.

Production RPO and RTO targets have not been supplied. Assertions that depend
on them must use named placeholders until the service owner sets those targets;
the test plan must not invent acceptable data loss or downtime.

## Framework and proposed folders

Keep fault injection separate from the existing deployment playbooks and
production configuration. The recommended lightweight split is Ansible for
controlled guest setup/fault actions and Python with pytest for orchestration,
probes, assertions, cleanup, and reports. Existing repository tests use Python
`unittest`; pytest is a proposal for integration tests, not a current dependency.
Simple scripts may support evidence collection and scenario-specific checks.
No general chaos framework is required for the first tests.

Proposed layout (not yet implemented):

```text
ansible/
  playbooks/
    ha-test-*.yml             # explicit scenario entry points
  roles/
    ha_test_faults/
      tasks/                  # service, VM, network, and guest-storage actions
tests/
  ha/
    conftest.py               # target safety, setup, cleanup fixtures
    test_etcd.py
    test_patroni.py
    test_postgresql.py
    test_routing.py
    test_network.py
    test_recovery.py
    helpers/
      probes.py               # client, SQL, role, and lag observations
      evidence.py             # timestamps and artifacts
```

Use the stable `HA-NNN` IDs in test names, reports, and evidence paths to map
automated tests back to this catalog. Tests that cannot be safely automated
should remain explicitly marked manual rather than being represented as
implemented.

## Simulation limits

Each case uses one of these labels:

- **Yes** — The guest/service failure and its relevant behavior can be directly
  exercised with the VMs on this host. This does not imply physical isolation.
- **Partial** — A software-level approximation is possible, but it does not
  reproduce the real failure domain or prove equivalent resilience.
- **No** — This single-host topology cannot faithfully cause or validate the
  independent failure domain. A recovery procedure may still be tested if its
  required external resources exist.

Even a **Yes** result applies only to the specific simulated fault. For example,
stopping all VMs and restarting them tests cluster restart behavior; it does not
prove recovery from a failed host or failed host disk. Guest-level disk-fill and
I/O tests must be bounded because all VM storage ultimately uses the same host.

## Case index

| Cases | Failure domain | Catalog |
| --- | --- | --- |
| `HA-001`–`HA-010` | Infrastructure and failure domains | [01-infrastructure.md](cases/01-infrastructure.md) |
| `HA-011`–`HA-027` | Network and time | [02-network-and-time.md](cases/02-network-and-time.md) |
| `HA-028`–`HA-040` | etcd DCS | [03-etcd-dcs.md](cases/03-etcd-dcs.md) |
| `HA-041`–`HA-056` | Patroni and failover | [04-patroni-and-failover.md](cases/04-patroni-and-failover.md) |
| `HA-057`–`HA-076` | PostgreSQL, replication, and data | [05-postgresql-and-data.md](cases/05-postgresql-and-data.md) |
| `HA-077`–`HA-090` | Routing and clients | [06-routing-and-clients.md](cases/06-routing-and-clients.md) |
| `HA-091`–`HA-100` | Backup and disaster recovery | [07-backup-and-disaster-recovery.md](cases/07-backup-and-disaster-recovery.md) |
| `HA-101`–`HA-122` | Operations, security, and observability | [08-operations-and-security.md](cases/08-operations-and-security.md) |
| `HA-123`–`HA-134` | Compound failures | [09-compound-failures.md](cases/09-compound-failures.md) |
