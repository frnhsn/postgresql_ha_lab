# Local Patroni HA Lab

A production-style PostgreSQL HA topology for an Ubuntu host, using Multipass
VMs provisioned by Terraform and configured with Ansible. This phase builds the
cluster and verifies its healthy baseline; fault-injection scenarios are
intentionally deferred.

## Topology and resource budget

| Role | Nodes | vCPU each | RAM each |
| --- | ---: | ---: | ---: |
| PostgreSQL + Patroni | 3 | 1 | 1536 MiB |
| etcd DCS | 3 | 1 | 768 MiB |
| HAProxy + Keepalived | 2 | 1 | 512 MiB |
| **Total** | **8** | **8** | **7936 MiB** |

The cluster uses a three-member etcd quorum, three Patroni-managed PostgreSQL
nodes, and two client-routing nodes with a shared VIP. All guest resources are
allocated locally; the single physical host remains a shared failure domain.
These constrained VM sizes are suitable for learning cluster behavior, not for
performance benchmarking.

Ubuntu 24.04 LTS guests use PostgreSQL 16 and the Ubuntu Noble package stream
for Patroni, etcd, HAProxy, and Keepalived. The Multipass provider is pinned in
Terraform. The VMs use Multipass's default QEMU network; Terraform's current
Multipass provider does not expose a per-instance network option.

## Prerequisites

- Ubuntu 24.04 host with Multipass 1.17 or newer.
- Terraform 1.6 or newer.
- Ansible Core 2.15 or newer, Python 3, and GNU Make.
- An SSH key pair. The default is `~/.ssh/id_rsa` and `~/.ssh/id_rsa.pub`.
- An unused VIP on the Multipass VM subnet. The current host's Multipass
  `mpqemubrzone1` bridge is `10.97.0.0/24`; the sample uses `10.97.0.250`.
  Confirm that address is excluded from DHCP and unused before deployment.

Install Terraform and Ansible using your preferred trusted package source.
The project does not install host packages or alter global Multipass settings.

## Configure

1. Review `terraform/terraform.tfvars.example`. Copy it to
   `terraform/terraform.tfvars` and adjust the VIP/subnet if needed.
2. Confirm the SSH key paths in that file.
3. Create an encrypted Ansible variables file:

   ```sh
   cp ansible/group_vars/all/vault.yml.example ansible/group_vars/all/vault.yml
   # Replace every CHANGE_ME value with a unique strong password.
   ansible-vault encrypt ansible/group_vars/all/vault.yml
   ```

   Ansible will prompt for the vault password during configuration. The local
   vault file is gitignored; do not commit its password or plaintext contents.

## Deploy and verify

From this directory:

```sh
make validate
make plan
make up
```

`make up` applies Terraform, creates a fresh Ansible inventory from Terraform
outputs, configures services in dependency order, and runs baseline checks.
It refuses to start if the encrypted vault file is missing. Terraform prompts
before creating VMs. `make configure` can be rerun to
converge guest configuration; `make verify` only checks current health.

The baseline checks confirm that the etcd endpoints are healthy, Patroni
reports exactly one primary and two replicas, and the VIP accepts PostgreSQL
connections. They do not stop services, reboot VMs, partition networks, or
otherwise inject faults.

To remove this lab's VMs, run `make destroy`; Terraform asks for confirmation.
This destroys the VMs and their local database data. Terraform state and
cloud-init artifacts are local to this project directory.

## Networking note

Keepalived advertises the VIP on the VMs' Multipass network. Reserve the VIP
outside the network's DHCP pool to prevent address collisions. The default
value is specific to the Multipass bridge observed on the initial Ubuntu host;
change `lab_subnet`, `vip_address`, and `vip_prefix` together if your bridge
uses a different subnet. If gratuitous ARP/VRRP is blocked by the host network,
deployment verification will fail rather than silently replacing the VIP
design.
