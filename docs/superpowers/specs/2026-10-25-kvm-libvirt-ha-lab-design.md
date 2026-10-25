# KVM/libvirt HA Lab Design

## Intent

Replace Multipass as the preferred local VM backend for the PostgreSQL HA lab,
using KVM/QEMU managed by libvirt. The lab remains on one Ubuntu host, but gains
explicit virtual-network topology so it can model three logical zones and
exercise network partitions without claiming physical or cloud-zone HA.

The existing cluster services remain PostgreSQL 16, Patroni, a three-member
etcd DCS, and two HAProxy/Keepalived load balancers. Ansible remains responsible
for guest configuration. Terraform provisions the VMs, disks, and virtual
networks.

## Goals

- Provision the existing eight Ubuntu guests on a KVM-capable Linux host.
- Assign `pg1`/`etcd1`/`lb1` to logical zone A, `pg2`/`etcd2`/`lb2` to zone B,
  and `pg3`/`etcd3` to zone C.
- Provide separate management, zone/service, and client network paths.
- Preserve management access while zone-to-zone traffic is blocked for tests.
- Keep the client VIP on one shared Layer-2 network used by both load balancers.
- Keep the VIP reachable from the host and lab guests only by default; do not
  expose it on the physical LAN.
- Keep Ansible's service configuration and the current guest resource budget
  unless implementation validation exposes a blocker.
- Replace the Multipass Terraform root with the libvirt root at `terraform/`.
- Start with a fresh libvirt state; do not import or reuse Multipass state.

## Non-goals and anti-goals

- Do not claim survival of physical-host, storage, hypervisor, or real
  availability-zone failure. All guests still share one physical host.
- Do not emulate a cloud provider's networking or move the Keepalived VIP across
  separate real availability zones.
- Do not implement the full 134-scenario failure-test catalog in this backend
  migration. The topology should enable later fault-injection work; this phase
  verifies provisioning and healthy-cluster behavior.
- Do not import or migrate Multipass state or database data into the fresh
  libvirt deployment.
- Do not change host-wide firewall defaults or attach guest bridges to the
  physical LAN without explicit operator configuration.

## Approaches considered

1. **Repair and retain Multipass.** Lowest migration effort and retains the
   current guest setup, but the pinned provider does not expose per-instance
   network selection, and the reported launch-name parsing issue remains a
   provisioning risk. Guest firewall rules could simulate partitions, but
   topology control is limited.
2. **KVM/QEMU with libvirt (selected).** Full Ubuntu guests remain local, while
   libvirt provides explicit networks and Terraform lifecycle management. This
   best fits controlled local network-partition testing, at the cost of replacing
   the Terraform provider and building a more involved network model.
3. **Cloud VMs in multiple availability zones.** Best for validating genuine
   zone placement and provider networking, but requires cloud credentials,
   incurs cost, and replaces the local-only goal. A cloud load balancer or
   provider-supported routing design would replace assumptions about a shared
   Keepalived VIP.

KVM/libvirt is selected for this phase because the lab's immediate need is
repeatable network-failure testing on one machine, not physical failure-domain
availability.

## Proposed topology

The eight current guests are assigned as follows:

| Logical zone | Guests | Purpose |
| --- | --- | --- |
| A | `pg1`, `etcd1`, `lb1` | First database/DCS member and load balancer |
| B | `pg2`, `etcd2`, `lb2` | Second database/DCS member and load balancer |
| C | `pg3`, `etcd3` | Third database/DCS member |

Each guest has a management interface for SSH/Ansible and a service interface
attached to its zone network. `lb1` and `lb2` also attach to a common client
network. The zone networks are routed through a lab-controlled forwarding and
filtering path so traffic between zones can be interrupted while management
traffic remains reachable. The implementation should scope any host firewall
rules to lab-specific chains/tables and must not add a router VM, preserving the
existing guest CPU/RAM budget.

The Keepalived VIP belongs to the shared client network only. VRRP and
gratuitous-ARP behavior is testable there; the VIP is not expected to span the
separate zone subnets. The fault-testing path must preserve the client network
where a scenario is intended to test PostgreSQL quorum rather than load-balancer
failover.

Addressing is configurable and must be checked for overlap with host, LAN,
Multipass, and other libvirt networks. The example configuration should clearly
separate management, client, and three zone CIDRs. The exact defaults are an
implementation call, subject to a host-side overlap check.

## Provisioning and configuration

- Use `terraform/` as the sole Terraform root for libvirt provisioning, with a
  fresh local state at `terraform/terraform.tfstate`; do not migrate old state.
  The absent legacy state and local tfvars are not recreated or imported; the
  libvirt example tfvars is only a template for later operator configuration.
- Make the libvirt deployment the default Makefile workflow and remove active
  Multipass provisioning code and targets.
- Use the `dmacvicar/libvirt` provider, pinned to a version validated against the
  installed Terraform/OpenTofu and libvirt versions.
- Provision Ubuntu 24.04 guests from a cloud image, with deterministic MAC/IP
  assignments and cloud-init SSH access.
- Terraform outputs provide distinct Ansible management addresses and service
  addresses. Inventory validation must allow and validate both address classes
  rather than assuming every service and SSH connection uses one IP.
- Ansible connects over the management interface. etcd, Patroni, and HAProxy
  advertise/use service addresses. Keepalived uses an explicit client interface
  and client-network addresses rather than the guest's default-route interface.
- Keep the existing PostgreSQL, Patroni, etcd, and load-balancer roles wherever
  possible; update their address variables/templates only where the multi-NIC
  topology requires it.
- Makefile and documentation expose the libvirt deployment. Multipass is not
  retained as an active fallback.

## Safety and failure testing

Network partition operations are a later phase, but the network model must
support them. Any host-level fault rule must be scoped to this lab, bounded by a
duration, and automatically removed even if the test controller loses its SSH
session. Tests must not apply to an ambiguous or production inventory. The
management network is excluded from cluster partition rules.

Initial verification covers Terraform validation, VM reachability over the
management network, Ansible syntax/configuration, etcd health, one Patroni
primary plus two replicas, and PostgreSQL access through the client VIP. It does
not claim a completed network-partition test suite.

## Constraints and implementation calls

- Host must support hardware-assisted KVM and have sufficient RAM beyond the
  current guest allocation of 7,936 MiB, plus CPU and disk headroom.
- The existing guest sizing is eight vCPUs total and 7,936 MiB RAM total; no
  additional guest is added for routing.
- The host's libvirt networking/firewall behavior varies by distribution and
  firewall manager. Implementation must verify the actual host before applying
  rules and document required privileges.
- Existing user modifications to `Makefile`, `README.md`, Terraform files, and
  helper scripts are to be preserved and integrated, not reverted.
- The old ignored Multipass state, backup, local tfvars, and provider cache are
  absent; the user has authorized proceeding without restoring them. Do not
  recreate, import, or migrate them. The new libvirt state is fresh at
  `terraform/terraform.tfstate`; the example tfvars is not a replacement for
  an absent legacy local tfvars file.
- The first libvirt cluster is a fresh deployment; no PostgreSQL data or
  cluster state is migrated from Multipass. This avoids implying a safe
  cross-hypervisor state transfer. Existing Multipass data remains untouched.
- Host KVM/libvirt packages and group membership are manual prerequisites. The
  repository may check for them and document setup, but `make`/Terraform will
  not install host packages or change host group membership.
- The builder may choose the least invasive libvirt network-forwarding method,
  provider version, static-address mechanism, and test commands, provided the
  goals and safety boundaries above hold.

These defaults are approved: local-only VIP access and a fresh libvirt cluster
using the repository's `terraform/` root. Multipass is removed as an active
deployment option.

## Success criteria

1. Libvirt Terraform validation and plan work without invoking Multipass.
2. All eight VMs can be created, accessed over management addresses, and
   configured by the existing Ansible workflow.
3. Patroni, etcd, HAProxy, and Keepalived use the intended service/client
   interfaces, not accidentally the management interface.
4. Baseline HA checks pass through the shared client VIP.
5. The resulting documentation accurately distinguishes logical-zone simulation
   from real physical or cloud-zone availability.
6. The libvirt root uses a fresh state and does not import or rewrite Multipass
   state or database data.
