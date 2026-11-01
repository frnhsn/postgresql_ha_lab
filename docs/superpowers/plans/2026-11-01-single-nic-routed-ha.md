# Single-NIC Routed HA Lab Implementation Plan

> **For agentic workers:** Use tests-first implementation. Do not apply or destroy Terraform resources.

**Goal:** Move the PostgreSQL HA lab to one NIC per VM across three routed backend zones and one routed client network.

**Architecture:** Terraform creates four routed libvirt networks and one static cloud-init NIC per guest, preserving backend `service0` and LB `client0` identities/MACs for transition safety. Ansible enables host forwarding, converges persistent guest Netplan routes, and configures services; the lab nftables table provides routed peer/client access and constrained outbound NAT.

**Tech Stack:** Terraform 1.6+, dmacvicar/libvirt 0.9.9, cloud-init, Ansible Core, Python unittest, nftables.

**Spec:** `docs/superpowers/specs/2026-11-01-single-nic-routed-ha-design.md`

## Global Constraints

- Eight VMs retain names and roles; each has exactly one NIC.
- Zone CIDRs: 10.101.0.0/24, 10.102.0.0/24, 10.103.0.0/24; client CIDR: 10.99.0.0/24.
- VIP 10.99.0.10; lb1 10.99.0.11; lb2 10.99.0.12.
- Keep cloud-init for static network/SSH bootstrap; use Ansible for host forwarding and guest software.
- Never run Terraform apply/destroy or mutate host firewall/sysctl during tests.
- Preserve pre-existing dirty/untracked files except add a gitignore rule for the vault backup.
- Do not commit; the current branch contains pre-existing uncommitted user changes.

## Review Focus

- No VM can accidentally retain a management or second service/client NIC; assert exactly one rendered interface per domain.
- Replies from routed guest egress must return through conntrack while unsolicited inbound traffic remains blocked; test both directions.
- Guest NAT must not masquerade traffic between lab bridges; test the output-interface exclusion.
- VIP and static LB addresses must be unique and inside the client CIDR; inventory tests validate them.
- Destroy must not disable forwarding globally or remove unrelated sysctl/firewall config; test exact owned paths and post-destroy order.

---

### Task 1: Define the one-NIC Terraform and inventory contract

**Files:** `terraform/main.tf`, `terraform/variables.tf`, `terraform/terraform.tfvars.example`, `terraform/outputs.tf`, `tests/test_terraform_libvirt.py`, `tests/test_render_inventory.py`, `scripts/render_inventory.py`.

**Interfaces:** Four logical network keys: `zone-a`, `zone-b`, `zone-c`, `client`; Terraform creates the routed client network as `<cluster>-client-routed` before retiring the old isolated network. Backend `ansible_host` is its zone IP and interface is `service0`; load-balancer `ansible_host` is its client IP and interface is `client0`. Preserve existing backend service MAC suffix `02` and LB client MAC suffix `03`. Inventory exports each static address, gateway, prefix, interface, and exact route list.

- [x] Add failing tests for four networks, one interface per domain, exact guest/VIP addresses, peer/client routes, and the default route via each network's host gateway.
- [x] Run targeted tests and confirm they fail on the existing multi-NIC topology.
- [x] Update Terraform locals, network gateways/bridges, `libvirt_domain` interface, cloud-init static config, firewall output, and inventory output to the contract.
- [x] Update inventory renderer validation for sole-interface addresses and unique VIP/LB addresses; retain role/member checks.
- [x] Add a PTY source to the existing serial device to resolve the observed baseline regression.
- [x] Run Terraform static tests and inventory tests.

### Task 2: Route and firewall client/zone/egress traffic

**Files:** `scripts/libvirt_firewall.py`, `tests/test_libvirt_firewall.py`, `terraform/outputs.tf`.

**Interfaces:** Renderer consumes `client` plus exactly three zone bridge/CIDR records. It emits an atomic `inet pg_ha_lab` batch with route permits, conntrack return permits, constrained egress and lab-only masquerade.

- [x] Add failing renderer tests for client-to-DB/Patroni/etcd-client ports, zone peer flow, DNS/NTP/HTTP(S) egress, established return, blocked unsolicited ingress, and NAT exclusion on lab bridges.
- [x] Run firewall tests and confirm missing rules fail assertions.
- [x] Implement strict validation and deterministic nftables rendering for the policy in the design.
- [x] Run the firewall test module; no `nft` invocation against the host.

### Task 3: Move host and guest bootstrap responsibilities to Ansible

**Files:** `ansible/playbooks/site.yml`, new `ansible/playbooks/host-network.yml`, `ansible/roles/host_router/`, new `ansible/roles/guest_network/`, `ansible/roles/common/tasks/main.yml`, `terraform/cloud-init.yaml.tftpl`, `terraform/outputs.tf`, `scripts/render_inventory.py`, `tests/test_ansible_templates.py`, `tests/test_render_inventory.py`, `Makefile`, `tests/test_make_inventory.py`.

**Interfaces:** Host playbook writes `/etc/sysctl.d/90-pg-ha-lab-router.conf`; teardown removes only that file after Terraform destroy and reloads sysctl configuration. Cloud-init bootstraps the static address/SSH; the guest-network role replaces `/etc/netplan/50-cloud-init.yaml` with the Terraform-exported address/routes while preserving the role's existing interface name/MAC. Ansible installs/enables `qemu-guest-agent`.

- [x] Add tests for localhost forwarding, guest Netplan generation/application from inventory, exact cleanup path/order, and guest-agent Ansible ownership; assert cloud-init no longer installs packages.
- [x] Run targeted tests and confirm failures against current cloud-init/Ansible/Make behavior.
- [x] Implement the host play before guest configuration, package/service tasks, and teardown cleanup after successful Terraform destroy.
- [x] Run playbook syntax checks and targeted tests with no host privilege operations.

### Task 4: Configure multicast VRRP and HAProxy; reconcile storage/docs

**Files:** `ansible/roles/load_balancer/templates/keepalived.conf.j2`, `ansible/roles/load_balancer/templates/haproxy.cfg.j2`, `terraform/variables.tf`, `terraform/terraform.tfvars.example`, `terraform/main.tf`, `README.md`, `.gitignore`, related tests.

- [x] Add failing tests for multicast VRRP (no unicast peers), VIP `.10`, HAProxy zone backend addresses, and documented storage permissions.
- [x] Run targeted tests and confirm failures.
- [x] Implement VRRP and address changes; move image storage default to `/mnt/vm-storage/pg-ha`, remove Terraform local-exec chmod/chown/directory mutation, document `libvirt-qemu:kvm` setgid/write setup, and ignore `ansible/group_vars/all/vault.yml.bak`.
- [x] Update README for host-only SSH, routing, egress, provisioning split, storage setup, and replacement risk.
- [x] Run targeted tests and `git diff --check`.

### Final verification

- [x] Run `python3 -m unittest discover -s tests -v`, `terraform -chdir=terraform fmt -check -recursive`, `terraform -chdir=terraform validate`, and Ansible syntax checks.
- [x] Review full diff/status; ensure no state, vault, node_modules, apply, destroy, nft, sysctl, service, or host routing mutation was performed.
- [x] Run a read-only `terraform plan` with `-lock=false`; report planned destroys/replacements and stop for explicit approval before any apply.
