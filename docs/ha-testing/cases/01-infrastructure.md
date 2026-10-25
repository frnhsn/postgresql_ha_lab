# Infrastructure and failure domains (`HA-001`–`HA-010`)

Host-wide and storage-destruction scenarios are approximations only on this lab. Do not deliberately damage the host or its backing disk.

## HA-001 — Physical host failure
**Inject:** In a maintenance window, stop all lab VMs and later restart them; this is only a restart approximation, not host failure.
**Observe:** VM stop/restart timestamps and host uptime (confirming the host remained available), etcd quorum recovery, Patroni roles, VIP reachability, client outage, and durable write markers.
**Assert:** Record the full service outage while all VMs are stopped and measure recovery after restart; explicitly state that physical host failure was not exercised.
**Single-host limit:** **Partial** — coordinated VM shutdown tests restart behavior, not hardware, kernel, hypervisor, or host-storage loss.

## HA-002 — Power, rack, zone, or site loss
**Inject:** Tabletop the loss; optionally shut down every VM together and restore them afterward.
**Observe:** Availability of each service, recovery ordering, off-host backups and documented recovery dependencies.
**Assert:** When all VMs are stopped, verify total service outage; for actual site-loss tabletop, document expected unavailability and an outside-domain recovery path.
**Single-host limit:** **No** — the lab has no independent rack, zone, site, or power domain.

## HA-003 — Host resource exhaustion
**Inject:** Apply bounded CPU or memory pressure on the host while monitoring a low-rate test workload; stop automatically at a safety threshold.
**Observe:** Host CPU, memory, swap, guest CPU steal, etcd fsync/latency, Patroni loop delays, PostgreSQL latency, and client errors.
**Assert:** Detect threshold breaches and report any availability degradation; never treat pressure on one guest as independent from the others.
**Single-host limit:** **Partial** — shared-host contention can be exercised, but cannot isolate independent production nodes.

## HA-004 — Host storage failure or exhaustion
**Inject:** Do not fail or fill the real host disk; use a tabletop or bounded guest test volume as a non-equivalent proxy.
**Observe:** Host free space and I/O errors, VM availability, database/etcd recovery, and off-host backup accessibility.
**Assert:** Document that loss of host storage can remove every local copy and require off-host recovery.
**Single-host limit:** **No** — a safe guest-level proxy cannot prove behavior under physical host-storage failure.

## HA-005 — VM disk full
**Inject:** Fill a capped, disposable test filesystem or volume attached to one guest; never fill the host filesystem or guest root volume indiscriminately.
**Observe:** Guest free space/inodes, PostgreSQL or etcd logs, WAL growth, write/commit probes, service health, and cleanup state.
**Assert:** The affected component raises an observable failure, other guests behave as expected, and service recovers after safe cleanup or rebuild.
**Single-host limit:** **Yes** — guest filesystem exhaustion is testable, but all virtual disks still consume shared host storage.

## HA-006 — Storage latency or I/O stalls
**Inject:** Apply bounded I/O load or latency to a disposable guest test volume, with host-wide abort thresholds.
**Observe:** Guest and host IOPS/latency, fsync latency, etcd request latency, Patroni loop delays, replica lag, and client latency.
**Assert:** Identify timeout, quorum, or write-impact thresholds and confirm the test stops before host-wide resource exhaustion.
**Single-host limit:** **Partial** — shared host I/O can contaminate all VMs and does not emulate independent production storage.

## HA-007 — Underlying storage corruption
**Inject:** Do not corrupt host or live VM disks; use a disposable corrupted backup/data fixture or tabletop recovery exercise.
**Observe:** PostgreSQL/etcd startup and integrity checks, checksum errors, restore logs, and recovered data markers.
**Assert:** Corruption is detected and recovery uses a known-good copy rather than silently accepting damaged state.
**Single-host limit:** **No** — a fixture can test detection/recovery logic, not physical device or controller corruption.

## HA-008 — Bad or partial VM replacement
**Inject:** In a disposable cluster, replace one guest with a fresh or intentionally misidentified VM and follow the documented rejoin procedure.
**Observe:** Node identity, etcd membership if applicable, Patroni member state, replication status, and client service.
**Assert:** A replacement is not accepted as healthy until it has correct identity, data, membership, and role; service remains safe during rebuild.
**Single-host limit:** **Yes** — guest replacement/rejoin behavior can be tested, but not replacement across independent hosts.

## HA-009 — Shared management-plane failure
**Inject:** In a disposable run, make Ansible/SSH management unavailable to one guest while leaving client traffic intact.
**Observe:** Management connectivity, ability to collect evidence, cluster health, and time to regain control.
**Assert:** The database data plane behaves independently where expected, and operators have a documented way to restore management access.
**Single-host limit:** **Partial** — controller and VM management paths are not independent physical failure domains here.

## HA-010 — No independent disaster-recovery site
**Inject:** Tabletop loss of the host and verify the documented rebuild/restore plan using an off-host target if one exists.
**Observe:** Backup location, credentials, infrastructure definitions, recovery dependencies, and estimated recovery time.
**Assert:** Record whether recovery is possible without this host; local-only artifacts fail this requirement.
**Single-host limit:** **No** — the lab has no alternate site; a tabletop does not establish real site recovery.
