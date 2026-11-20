# Local Patroni HA Lab

A production-style PostgreSQL HA topology for an Ubuntu host, provisioned with
Terraform and KVM/QEMU/libvirt and configured with Ansible. The lab has eight
guests: three PostgreSQL 16/Patroni nodes, three etcd members, and two
HAProxy/Keepalived load balancers. All guests share one physical host and are
for learning and controlled failure testing, not performance benchmarking or
physical-host high availability.

## Topology and resource budget

| Role | Nodes | vCPU each | RAM each |
| --- | ---: | ---: | ---: |
| PostgreSQL + Patroni | 3 | 1 | 1536 MiB |
| etcd DCS | 3 | 1 | 768 MiB |
| HAProxy + Keepalived | 2 | 1 | 512 MiB |
| **Total** | **8** | **8** | **7936 MiB** |

Terraform creates a static management network and four routed workload
networks. Every VM has exactly two NICs: `mgmt0` on the management network, and
one workload NIC (`service0` for PostgreSQL/etcd or `client0` for load
balancers). The management network provides the stable host-to-guest SSH and
Ansible path; Ansible configures the workload NICs and their routes. The
PostgreSQL and etcd nodes are distributed across the three workload zones, and
both load balancers share the client network. The zones represent logical
failure-test zones only; they do not provide physical or cloud availability-zone
isolation. Keepalived uses multicast VRRP on the client network. The VIP is
reachable from the host and routed lab guests, not exposed on the physical LAN.

| Network | CIDR | Gateway | Guest addresses |
| --- | --- | --- | --- |
| Zone A | `10.101.0.0/24` | `10.101.0.1` | pg1 `.11`, etcd1 `.21` |
| Zone B | `10.102.0.0/24` | `10.102.0.1` | pg2 `.12`, etcd2 `.22` |
| Zone C | `10.103.0.0/24` | `10.103.0.1` | pg3 `.13`, etcd3 `.23` |
| Client | `10.99.0.0/24` | `10.99.0.1` | VIP `.10`, lb1 `.11`, lb2 `.12` |
| Management | `10.98.0.0/24` | `10.98.0.1` | pg1 `.11`, pg2 `.12`, pg3 `.13`, etcd1 `.21`, etcd2 `.22`, etcd3 `.23`, lb1 `.31`, lb2 `.32` |

The management network is the `pg-ha-mgmt` host bridge with no DHCP pool and no
guest default route. Its static addresses are for host-to-guest SSH/Ansible, not
physical-LAN access. Inventory uses each management address as `ansible_host`
and the `ubuntu` account with the configured SSH private key. The host has a
directly connected route to the libvirt bridges. Guests get their static routes
and default route only on the workload NIC; the lab firewall restricts that
workload default route to scoped egress. Ansible enables host IPv4 forwarding
before it configures workload networking and guest services.

The Ubuntu 24.04 LTS cloud image is pinned to the official Noble build
`20261017` by direct URL. Terraform downloads it once as a base image, then gives
each guest a 10-GiB qcow2 overlay. Update the pinned image URL deliberately when
refreshing the guest image. The default libvirt pool path is
`/mnt/vm-storage/pg-ha`; ensure the mount is persistent and has enough free space.
Prepare the directory for the system libvirt daemon before applying:

```sh
sudo install -d -o libvirt-qemu -g kvm -m 2770 /mnt/vm-storage/pg-ha
namei -l /mnt/vm-storage/pg-ha
```

On Ubuntu, `libvirt-qemu:kvm` is the usual QEMU account/group for
`qemu:///system`; use the account/group configured on your host if different.
The daemon needs execute (traverse) permission on every parent directory and
write permission on the pool directory. The setgid bit keeps new files in the
`kvm` group. If AppArmor denies access under `/mnt`, add a narrowly scoped local
rule for this pool path. Terraform does not create or chmod the host directory.

## Host prerequisites

Install and configure these manually; repository commands do not install host
packages or change host settings:

- Ubuntu host with hardware-assisted KVM, QEMU, and libvirt.
- Access to the configured libvirt URI (the example uses `qemu:///system`) and
  permission for its QEMU daemon to use the prepared image directory.
- The `virsh` client; `make apply` uses it to start existing inactive lab networks before Terraform starts guests.
- `virt-customize` (with a working libguestfs appliance) and `sudo`; image
  preparation runs `sudo -n virt-customize` on each disposable guest overlay.
  `make apply` checks the tool and non-interactive sudo authorization before
  starting networks or applying Terraform.
- Terraform 1.6 or newer, Ansible Core 2.15 or newer, Python 3, and GNU Make.
- `nft` and sufficient privilege to manage the lab's nftables table when
  applying or destroying infrastructure.
- `pg_isready` on the controller when running the client-VIP verification.
- An SSH key pair; the defaults are `~/.ssh/id_rsa` and `~/.ssh/id_rsa.pub`.
- Adequate host CPU, memory, and disk headroom beyond the guest allocation.

Before applying, check the management, client, and three zone CIDRs and VIP for
overlap with host, LAN, VPN, and other libvirt networks, then adjust
`terraform/terraform.tfvars` if necessary. Terraform checks overlap among lab
networks; checking against the rest of the host's network environment remains
an operator responsibility.

## Configure

1. Prepare the image directory as above. Review
   `terraform/terraform.tfvars.example`, copy it to
   `terraform/terraform.tfvars`, and adjust management and workload network
   values if needed.
   If updating an existing ignored `terraform.tfvars`, remove the old
   `libvirt_image_dir_mode`, `libvirt_image_owner`, `libvirt_image_group`, and
   `libvirt_image_file_mode` entries; directory ownership is prepared on the
   host, not changed by Terraform.
2. Confirm the SSH key paths in that file.
3. Create and encrypt the Ansible vault file before deployment:

   ```sh
   cp ansible/group_vars/all/vault.yml.example ansible/group_vars/all/vault.yml
   # Replace every CHANGE_ME value with a unique strong password.
   ansible-vault encrypt ansible/group_vars/all/vault.yml
   ```

   The local vault file is gitignored. Do not commit its password or plaintext
   contents.

The Terraform root is `terraform/`. Its local state will be a **fresh**
`terraform/terraform.tfstate`; no existing state, tfvars, or database data is
restored, imported, or migrated. Terraform state and generated inventory stay
local to the project. Guest bootstrap is cloud-init- and DHCP-free: Terraform
customizes each new overlay with a static management Netplan, SSH setup, and the
public key before creating its VM. The provider cache is in the ignored
`terraform/.terraform/` directory.

## Validate and deploy

```sh
make fmt
make test
make validate
make plan
make up
```

`make fmt`, `make test`, and `make validate` do not apply infrastructure, invoke
the firewall helper, change host sysctls, or require `nft`, `pg_isready`, or a
running libvirt daemon. `make validate` initializes providers and runs Terraform
validation and Ansible syntax checks. `make plan` displays the Terraform plan.

`make up` requires the encrypted vault, applies Terraform, installs/replaces the
lab-scoped forwarding/NAT rules, generates Ansible inventory, confirms
SSH/Ansible reachability over management addresses, configures host routing and
guests, and verifies the cluster baseline. The firewall permits
peer-zone traffic for Patroni/etcd, client-to-backend PostgreSQL/Patroni and
etcd-client traffic, and DNS/NTP/HTTP(S) guest egress. It masquerades only lab
CIDRs leaving lab bridges, accepts established return traffic, and drops other
forwarding involving lab bridges. It manages only `inet pg_ha_lab`; it does not
flush or rewrite the host's global nftables ruleset.

`make apply` checks the required tools and sudo access, starts any already-defined
inactive management/workload networks, then applies Terraform. Terraform
customizes each new guest overlay before its domain is created: it installs
`openssh-server` and Python, prepares the `ubuntu` SSH account/key and host keys,
disables cloud-init, and writes static management Netplan for `mgmt0`. The
management interface has no DHCP and does not supply the guest default route.
The existing workload NIC MACs are retained; Terraform attaches those NICs but
does not configure their guest addresses.

After Terraform creates the VMs, `make apply` applies the lab-scoped host
firewall rules. It does not run Ansible. `make configure` renders the
Terraform inventory and first runs Ansible's `ping` module as `ubuntu` against
the management addresses. This SSH preflight must succeed before `site.yml`
starts any guest-network, host-routing, or service play. The playbook then
persists `net.ipv4.ip_forward=1` in the host-owned
`/etc/sysctl.d/90-pg-ha-lab-router.conf`, enables it for the current boot,
configures only the workload Netplan file/routes (serially), and installs
`qemu-guest-agent` and guest services. Service IPs stay on the workload networks;
Ansible's SSH target remains each node's management address.

This is not an in-place migration for VMs created with the old single-NIC
design. Review the complete Terraform plan before applying: the NIC/bootstrap
changes can replace guest domains, and destroying/replacing a guest can destroy
its local database data. Back up databases and retain any state/data you need;
no state import, address migration, or data migration is automated here.

Before Terraform apply, `make apply` starts any already-defined inactive
management, client, or zone networks for the configured cluster; missing
networks are skipped for first-time provisioning, and unrelated networks are
untouched. It then bootstraps and provisions VMs and applies the firewall rules
without running Ansible; `make configure` or `make up` performs the management
SSH preflight, enables host forwarding, converges workload Netplan, and
configures services.
The Makefile uses `sudo` for firewall changes and checks authorization before
changing infrastructure. If already privileged to manage nftables, pass
`SUDO=` (for example, `make SUDO= apply`); image preparation still requires the
`sudo` executable and successful `sudo -n true` because Terraform invokes the
image helper through non-interactive sudo.

Verification confirms etcd health, exactly one Patroni primary and two
replicas, and PostgreSQL reachability through the client VIP. It does not stop
services, reboot VMs, partition networks, or otherwise inject faults.

To remove the deployment, run `make destroy`. Terraform asks for confirmation;
destroying the guests removes their local database data. After a successful
Terraform destroy, the target removes only the lab sysctl drop-in and the
`inet pg_ha_lab` firewall table. `sysctl --system` reloads the remaining host
configuration; unrelated sysctl files are not removed. Neither deployment nor
teardown is part of validation.
