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

Terraform creates separate management, client, and three service-zone networks.
The zone networks represent logical failure-test zones only; they do not provide
physical or cloud availability-zone isolation. `lb1` and `lb2` share the client
network. Keepalived's VIP stays on that network and is intended to be reachable
from the host and lab guests, not exposed on the physical LAN.

The Ubuntu 24.04 LTS cloud image is pinned to the official Noble build
`20261017` by direct URL. Each guest uses a 10-GiB disk. Update the pinned image
URL deliberately when refreshing the guest image.

## Host prerequisites

Install and configure these manually; repository commands do not install host
packages or change host settings:

- Ubuntu host with hardware-assisted KVM, QEMU, and libvirt.
- Access to the configured libvirt URI (the example uses `qemu:///system`).
- Terraform 1.6 or newer, Ansible Core 2.15 or newer, Python 3, and GNU Make.
- `nft` and sufficient privilege to manage the lab's nftables table when
  applying or destroying infrastructure.
- `pg_isready` on the controller when running the client-VIP verification.
- An SSH key pair; the defaults are `~/.ssh/id_rsa` and `~/.ssh/id_rsa.pub`.
- Adequate host CPU, memory, and disk headroom beyond the guest allocation.

The example networks use management `10.98.0.0/24`, client `10.99.0.0/24`, and
service zones `10.101.0.0/24`, `10.102.0.0/24`, and `10.103.0.0/24`. Before
applying, check these CIDRs and the VIP for overlap with host, LAN, VPN, and
other libvirt networks, then adjust `terraform/terraform.tfvars` if necessary.
Terraform checks overlap among the lab networks; checking against the rest of
the host's network environment remains an operator responsibility.

## Configure

1. Review `terraform/terraform.tfvars.example`, copy it to
   `terraform/terraform.tfvars`, and adjust network values if needed.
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
restored, imported, or migrated. Terraform state and cloud-init artifacts stay
local to the project. The provider cache is in the ignored `terraform/.terraform/`
directory.

## Validate and deploy

```sh
make fmt
make test
make validate
make plan
make up
```

`make fmt`, `make test`, and `make validate` do not apply infrastructure, invoke
the firewall helper, or require `nft`, `pg_isready`, or a running libvirt
daemon. `make validate` initializes providers and runs Terraform validation and
Ansible syntax checks. `make plan` displays the Terraform plan.

`make up` requires the encrypted vault, applies Terraform, installs/replaces the
lab-scoped nftables forwarding table, generates Ansible inventory, configures
the cluster, and verifies its healthy baseline. The firewall helper allows
traffic between configured peer service zones and drops other forwarded
traffic entering or leaving those zone bridges. It manages only the
`inet pg_ha_lab` table and does not change the host's global firewall policy.
The explicit firewall operation may require elevated privileges. `make apply`
provisions the VMs and applies the same firewall table without running Ansible;
`make configure` and `make verify` can be run separately afterward.

Verification confirms etcd health, exactly one Patroni primary and two
replicas, and PostgreSQL reachability through the client VIP. It does not stop
services, reboot VMs, partition networks, or otherwise inject faults.

To remove the deployment, run `make destroy`. Terraform asks for confirmation;
destroying the guests removes their local database data. After a successful
Terraform destroy, the target removes only the `inet pg_ha_lab` firewall table.
Neither deployment nor teardown is part of validation.
