# Local PostgreSQL HA Lab

A single-host PostgreSQL 16 cluster built with Patroni, etcd, HAProxy, and
Keepalived. Terraform provisions eight Ubuntu VMs on KVM/libvirt, and Ansible
configures the host and guests.

This lab is for learning and controlled failure testing. All VMs and logical
network zones share one physical host, so it does not provide host-level high
availability or independent failure domains.

## Project Structure

```text
.
├── ansible/                         # Configure the host and guest services
│   ├── group_vars/                  # Shared variables and vault example
│   ├── playbooks/                   # Deploy, verify, and configure host networking
│   └── roles/
│       ├── common/                  # Shared guest setup
│       ├── etcd/                    # etcd cluster
│       ├── guest_network/           # Guest workload networking
│       ├── host_router/             # Host routing
│       ├── load_balancer/           # HAProxy and Keepalived
│       └── postgresql_patroni/      # PostgreSQL and Patroni
├── docs/
│   └── ha-testing/                  # Failure-test catalog and cases
├── scripts/                         # Image, inventory, and firewall helpers
├── terraform/                       # Libvirt VMs, networks, and guest bootstrap
├── tests/                           # Tests for infrastructure and helper scripts
├── Makefile                         # Common validation and deployment commands
└── README.md                        # Project overview and setup instructions
```

Terraform defines the VMs and networks. Ansible configures host routing, guest
networking, the database cluster, and the load balancers. Scripts prepare guest
images, generate Ansible inventory, and manage lab-scoped firewall rules.

## Topology and Networks

The lab has three PostgreSQL/Patroni nodes, three etcd nodes, and two
HAProxy/Keepalived load balancers. Every VM has a management NIC and one
workload NIC. PostgreSQL and etcd nodes are distributed across three logical
zones; both load balancers share the client network.

| Network | CIDR | Gateway | Guests and addresses |
| --- | --- | --- | --- |
| Zone A | `10.101.0.0/24` | `10.101.0.1` | `pg1` `.11`, `etcd1` `.21` |
| Zone B | `10.102.0.0/24` | `10.102.0.1` | `pg2` `.12`, `etcd2` `.22` |
| Zone C | `10.103.0.0/24` | `10.103.0.1` | `pg3` `.13`, `etcd3` `.23` |
| Client | `10.99.0.0/24` | `10.99.0.1` | VIP `.10`, `lb1` `.11`, `lb2` `.12` |
| Management | `10.98.0.0/24` | `10.98.0.1` | `pg1`–`pg3` `.11`–`.13`, `etcd1`–`etcd3` `.21`–`.23`, `lb1` `.31`, `lb2` `.32` |

The management network provides host-to-guest SSH and Ansible access.
Keepalived provides the client VIP `10.99.0.10`, reachable from the host and
routed lab guests but not exposed on the physical LAN. Before deployment, check
that the lab CIDRs and VIP do not overlap with host, LAN, VPN, or other libvirt
networks.

## Requirements

The host must provide:

- Ubuntu with hardware-assisted KVM, QEMU, and libvirt
- Access to the configured libvirt URI, which defaults to `qemu:///system`
- Terraform 1.6 or newer, Ansible Core 2.15 or newer, Python 3, and GNU Make
- `virsh`, `virt-customize`, `nft`, `pg_isready`, and `sudo`
- An SSH key pair; defaults are `~/.ssh/id_rsa` and `~/.ssh/id_rsa.pub`
- Sufficient persistent disk space for the VM images and database data

## Setup

Prepare the libvirt image directory and create local configuration files:

```sh
sudo install -d -o libvirt-qemu -g kvm -m 2770 /mnt/vm-storage/pg-ha
cp terraform/terraform.tfvars.example terraform/terraform.tfvars
cp ansible/group_vars/all/vault.yml.example ansible/group_vars/all/vault.yml
```

Review `terraform/terraform.tfvars`, set SSH key paths as needed, and adjust
network ranges if they conflict with networks on the host. Replace every
`CHANGE_ME` value in the vault file with a unique strong password, then encrypt
it before provisioning:

```sh
ansible-vault encrypt ansible/group_vars/all/vault.yml
```

Terraform state, the local variables file, and generated Ansible inventory stay
in the project directory and are not committed. The vault file must remain
encrypted and must not be committed in plaintext.

## Common Commands

| Command | Purpose |
| --- | --- |
| `make fmt` | Check Terraform formatting |
| `make test` | Run local unit tests |
| `make validate` | Validate Terraform and check Ansible syntax |
| `make plan` | Validate configuration and show the Terraform plan |
| `make apply` | Create or update VMs and apply lab firewall rules |
| `make configure` | Configure the host and guests with Ansible |
| `make verify` | Check the healthy cluster baseline |
| `make up` | Apply infrastructure, configure the cluster, and verify it |
| `make destroy` | Destroy the VMs and remove lab-owned host configuration |

Review the Terraform plan before applying changes. Replacing or destroying a VM
can delete its local database data. `make destroy` removes the VMs and their
data, so back up anything you need first.
