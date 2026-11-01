# Single-NIC Routed HA Lab Design

## Intent and goals

Simplify the eight-VM libvirt lab so each guest has exactly one NIC while retaining separate PostgreSQL/etcd failure zones, a shared load-balancer client network, host-to-guest SSH, and routed service connectivity. Use Ansible for host forwarding, persistent guest routes, and guest software; retain cloud-init for first-boot static-address and SSH bootstrap.

## Selected approach

Terraform owns four routed libvirt networks (zone-a/b/c and client), one interface per VM, static addresses, and initial cloud-init network config. The host has a connected route to each bridge and Ansible persistently enables IPv4 forwarding. The lab firewall allows peer-zone cluster traffic, the required client-to-service ports, and restricted DNS/NTP/HTTP(S) egress with NAT. Ansible configures the host router, converges each guest's complete Netplan file, installs the guest agent and application services, and renders multicast VRRP for the shared VIP.

Cloud-init provides a reachable static address and SSH key. Ansible then replaces the guest's cloud-init-generated Netplan file with the Terraform-derived one-NIC addresses/routes. Preserve the existing backend service NIC MAC/name (`service0`) and load-balancer client NIC MAC/name (`client0`) so an existing VM remains reachable after the other NICs are detached; the Ansible Netplan convergence removes stale management/service/client definitions and installs the new routes.

## Network contract

| Network | CIDR | Gateway | Attached guests |
| --- | --- | --- | --- |
| zone-a | 10.101.0.0/24 | 10.101.0.1 | pg1 .11, etcd1 .21 |
| zone-b | 10.102.0.0/24 | 10.102.0.1 | pg2 .12, etcd2 .22 |
| zone-c | 10.103.0.0/24 | 10.103.0.1 | pg3 .13, etcd3 .23 |
| client | 10.99.0.0/24 | 10.99.0.1 | lb1 .11, lb2 .12, VIP .10 |

Backend guests route peer-zone and client CIDRs via their local zone gateway and use that gateway as the default route. Load balancers route all zone CIDRs via the client gateway and use it as their default route. Terraform exports the routes in inventory; Ansible persists them in Netplan. The firewall limits that default route to scoped NAT egress. Host-originated SSH uses the directly connected guest address; physical-LAN SSH access is not added.

## Firewall and egress

The existing `inet pg_ha_lab` table remains the only lab-owned firewall object. It permits zone-to-zone traffic for Patroni/etcd, client-to-backend PostgreSQL (5432), Patroni REST (8008), and etcd client API (2379); etcd peer port 2380 remains zone-only. It permits guest DNS (53), NTP (123), HTTP (80), and HTTPS (443) egress, masquerades only the lab CIDRs leaving lab bridges, allows established return traffic, and drops other forwarding involving lab bridges. No unsolicited inbound WAN access is added.

## Host and guest provisioning

Ansible persists `net.ipv4.ip_forward=1` in a lab-specific sysctl drop-in before guest roles run. `make destroy` removes only that drop-in and reloads sysctl configuration after Terraform succeeds. Cloud-init sets the bootstrap interface address and authorized SSH key. Ansible writes `/etc/netplan/50-cloud-init.yaml` using the same address/interface plus Terraform-exported routes, applies Netplan, then installs `qemu-guest-agent` and other guest packages after the firewall is active.

The libvirt image pool defaults to `/mnt/vm-storage/pg-ha`. The operator prepares it for the system libvirt daemon (`libvirt-qemu:kvm`, setgid group-writable directory); Terraform does not change host storage ownership or permissions.

## Alternatives considered

- **Ansible-only network bootstrap (not selected):** requires a separate reachable bootstrap path or DHCP/console workflow. The selected hybrid uses cloud-init to establish the first static address, then Ansible owns the persistent final Netplan config.
- **Keep management NIC/NAT (rejected):** violates one-NIC-per-VM and retains the old topology.
- **Cloud-init configures all guest software (not selected):** duplicates existing Ansible roles and makes service changes less idempotent/manageable.

## Constraints and impact

- Preserve eight VM names/roles, current `dmacvicar/libvirt` 0.9.9 provider pin, disk sizing, and host-only SSH access. The provider version was already changed in the user's working tree before this task; do not change it further.
- Exactly one vNIC for each VM; no management network.
- Standard multicast VRRP on the client bridge; no extra NIC or unicast peer configuration.
- Do not run Terraform apply/destroy during implementation or validation.
- Removing network interfaces/networks or changing pool paths can stop or replace existing resources. The client network is created under a new `-client-routed` name before the old isolated client network is detached. Review and explain the Terraform plan and obtain explicit approval before any apply that destroys or replaces infrastructure.
- Keep existing uncommitted user changes; ignore, but do not inspect or delete, the local vault backup.

## Success criteria

Static tests prove four networks and eight one-interface domains with the specified addresses/routes; inventory and Ansible templates use the sole interface; the firewall renderer limits forwarding and NAT to the stated policy; local Ansible setup enables forwarding and guest packages; validation passes without a live libvirt daemon or host mutations.
