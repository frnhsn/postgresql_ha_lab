# KVM/libvirt HA Lab Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace Multipass provisioning with KVM/QEMU/libvirt Terraform while preserving the eight-node Patroni HA lab and enabling three logical zone networks on one host.

**Architecture:** Terraform provisions eight Ubuntu VMs and libvirt networks in the final `terraform/` root. Ansible configures services using management addresses for SSH and distinct service/client addresses for cluster traffic and the Keepalived VIP. Python inventory validation remains the address contract. Multipass integration is removed; libvirt uses fresh state and does not import legacy state.

**Tech Stack:** Terraform >= 1.6, `dmacvicar/libvirt` provider pinned to 0.9.9 for configured disk capacities larger than uploaded images, KVM/QEMU/libvirt, Ubuntu 24.04 cloud image, Ansible Core >= 2.15, Python 3 `unittest`.

**Spec:** `docs/superpowers/specs/2026-10-25-kvm-libvirt-ha-lab-design.md`

## Global Constraints

- Eight guests remain: three PostgreSQL/Patroni, three etcd, and two load balancers.
- Guest budget remains eight vCPUs and 7,936 MiB RAM; do not add a router VM.
- All VMs remain on one physical Ubuntu host; do not claim physical or real availability-zone HA.
- `lb1` and `lb2` share the client Layer-2 network; the Keepalived VIP does not span the zone subnets.
- The old ignored Multipass state, backup, local tfvars, and provider cache are absent; the user authorized proceeding without restoring them. Do not recreate, import, or migrate them. The new libvirt state is fresh at `terraform/terraform.tfstate`; the example tfvars is only a template for later operator configuration.
- Preserve unrelated uncommitted work, including `node_modules/`, `package.json`, and `package-lock.json`.
- Do not install host packages, alter host firewall defaults, or apply/destroy VMs as part of code validation.
- Keep the pinned Ubuntu 24.04 cloud image URL and 10-GiB guest disk size from the current user changes.
- Use Python `unittest`; do not add pytest or a general chaos framework in this migration.

## Review Focus

- Network CIDR overlap or a VIP outside the client network: tests must reject invalid/overlapping inputs in the inventory renderer and Terraform validation.
- Service listeners accidentally using the management NIC: tests and template checks must assert etcd/Patroni/HAProxy use `service_ip` and Keepalived uses `client_ip` plus an explicit client interface.
- Management connectivity lost during a future partition: current topology keeps a dedicated management network and this phase does not add partition rules.
- Multipass state accidentally reused by libvirt: new root state is fresh; no import/migration is performed.
- Unrelated user changes or untracked package files removed: limit deletion to obsolete Multipass code/docs and old generated metadata; retain package files.

---

### Task 1: Define and validate the Python inventory contract

**Files:**
- Modify: `scripts/render_inventory.py`
- Modify: `tests/test_render_inventory.py`
- Modify: `tests/test_make_inventory.py`
- Modify: `tests/ansible-syntax-inventory.json`

**Interfaces:**
- Terraform emits `ansible_inventory.value` with groups `database`, `etcd`, and `load_balancers`.
- Every host has `ansible_host` (management IP), `service_ip`, `zone`, `ansible_user`, and `ansible_ssh_private_key_file`.
- Load balancers additionally have `client_ip` and `client_interface`.
- Global vars include `management_subnet`, `client_subnet`, `zone_subnets` (zone name to CIDR), `vip_address`, `vip_prefix`, and the Patroni cluster name.

- [ ] **Step 1: Write failing inventory tests** for the valid eight-host multi-network schema, incorrect member count, missing/invalid management or service IP, service IP outside its assigned zone subnet, duplicate addresses, invalid zone, VIP outside client subnet, VIP overlap, and missing load-balancer client fields.
- [ ] **Step 2: Run `python3 -m unittest discover -s tests -p 'test_render_inventory.py' -v` and `python3 -m unittest discover -s tests -p 'test_make_inventory.py' -v`**; confirm new assertions fail because the current renderer expects a single `lab_subnet`.
- [ ] **Step 3: Update `render_inventory(terraform_outputs: dict[str, Any]) -> dict[str, Any]`** to validate the agreed schema and preserve the Terraform output shape. Update Makefile-test fixtures to contain the new fields.
- [ ] **Step 4: Run the targeted tests and full `python3 -m unittest discover -s tests -v`**; require all inventory tests to pass.
- [ ] **Step 5: Commit only the inventory renderer and its tests** with `git add scripts/render_inventory.py tests/test_render_inventory.py tests/test_make_inventory.py tests/ansible-syntax-inventory.json && git commit -m "feat: validate multi-network inventory"`.

### Task 2: Provision the libvirt topology with Terraform

**Files:**
- Create: `terraform/libvirt/versions.tf`
- Create: `terraform/libvirt/providers.tf`
- Create: `terraform/libvirt/main.tf`
- Create: `terraform/libvirt/variables.tf`
- Create: `terraform/libvirt/outputs.tf`
- Create: `terraform/libvirt/cloud-init.yaml.tftpl`
- Create: `terraform/libvirt/terraform.tfvars.example`
- Create: `scripts/libvirt_firewall.py`
- Create: `tests/test_libvirt_firewall.py`
- Create: `tests/test_terraform_libvirt.py`
- Modify: `tests/test_terraform_image.py`
- Delete: `terraform/main.tf`, `terraform/outputs.tf`, `terraform/providers.tf`, `terraform/versions.tf`, `terraform/variables.tf`, `terraform/cloud-init.yaml.tftpl`, `terraform/terraform.tfvars.example` (these are the obsolete Multipass source files; the ignored state, backup, local tfvars, and cache are absent and will not be reconstructed).

**Interfaces:**
- Export the inventory schema from Task 1.
- Create logical zones A/B/C with `pg1`/`etcd1`/`lb1`, `pg2`/`etcd2`/`lb2`, and `pg3`/`etcd3` respectively.
- Provision management, three zone/service networks, and a shared client network. Use explicit static guest addresses and stable interface names in cloud-init.
- Default CIDRs, all configurable: management `10.98.0.0/24`, client `10.99.0.0/24`, zone-a `10.101.0.0/24`, zone-b `10.102.0.0/24`, zone-c `10.103.0.0/24`. These avoid the existing Multipass `10.97.0.0/24` bridge; document that operators must check for local overlap before apply.
- Default static addresses: management `pg1..3=.11..13`, `etcd1..3=.21..23`, `lb1..2=.31..32`; service IPs use the same host suffixes in each assigned zone; client `lb1=.11`, `lb2=.12`, VIP `.250`. Reserve `.1` as each libvirt network gateway.
- All guests use management as their default route for SSH and package downloads. Zone networks are separate L2 subnets routed by libvirt/the host for cluster traffic; the client subnet is shared only by the host, the two load balancers, and lab clients.
- Keepalived's configured client interface name is `client0`; cloud-init assigns stable guest names `mgmt0`, `service0`, and (load balancers only) `client0` by MAC address.

- [ ] **Step 1: Write failing Terraform/firewall tests** that assert the module declares eight `libvirt_domain` instances, five libvirt networks, the 8-vCPU/7,936-MiB budget, the pinned Ubuntu image, 10-GiB disks, zone assignments, management/service/client outputs, stable service-bridge names, and route-only-to-peer-zone guest paths. Test the pure firewall renderer emits only peer-zone forwarding accepts and drops other packets entering/exiting zone bridges, without mutating the host. These checks must not require a running libvirt daemon or execute `nft`.
- [ ] **Step 2: Run `python3 -m unittest discover -s tests -p 'test_terraform_libvirt.py' -v` and `python3 -m unittest discover -s tests -p 'test_terraform_image.py' -v`** and confirm the expected libvirt resources are absent.
- [ ] **Step 3: Implement the new isolated `terraform/libvirt` root** using `dmacvicar/libvirt` 0.9.9 and a separate local state. Configure libvirt domains, networks, cloud-init static network configuration, validations for CIDR overlap/VIP placement, and the Task 1 outputs. Use stable bridge names, route the zone networks without NAT, and add guest routes to peer zone CIDRs via each guest's own service gateway; management remains the default route and client remains isolated. Add `scripts/libvirt_firewall.py` to render and explicitly apply/remove a lab-scoped nftables forwarding table; it must allow only packets between configured zone bridges/CIDRs, drop other forwarded packets entering/leaving those bridges, preserve other host forwarding policy, and fail closed if `nft` is unavailable. Do not call this script during code validation. Use the exact default CIDRs/address assignments above, keep one root vCPU per guest and existing memory allocations, and ensure no module resource writes the old `terraform/terraform.tfstate`.
- [ ] **Step 4: Run `terraform -chdir=terraform/libvirt fmt -check -recursive`, `terraform -chdir=terraform/libvirt init -backend=false`, `terraform -chdir=terraform/libvirt validate`, and the targeted tests**. Require the plan test to pass without applying resources.
- [ ] **Step 5: Commit only the Terraform/firewall module and tests** with `git add -A -- terraform/libvirt tests/test_terraform_libvirt.py tests/test_terraform_image.py scripts/libvirt_firewall.py tests/test_libvirt_firewall.py terraform/main.tf terraform/outputs.tf terraform/providers.tf terraform/versions.tf terraform/variables.tf terraform/cloud-init.yaml.tftpl terraform/terraform.tfvars.example && git commit -m "feat: provision HA lab with libvirt"`.

### Task 3: Bind cluster services to the correct interfaces

**Files:**
- Modify: `ansible/roles/etcd/templates/etcd.yml.j2`
- Modify: `ansible/roles/postgresql_patroni/templates/patroni.yml.j2`
- Modify: `ansible/roles/load_balancer/templates/haproxy.cfg.j2`
- Modify: `ansible/roles/load_balancer/templates/keepalived.conf.j2`
- Modify: `ansible/playbooks/verify.yml`
- Modify: `ansible/group_vars/all.yml`
- Create: `tests/test_ansible_templates.py`

**Interfaces:**
- `ansible_host` is reachable only through the management network.
- `service_ip` is used for etcd client/peer URLs, Patroni REST/PostgreSQL advertised addresses, and HAProxy backend checks.
- `client_ip`/`client_interface` are used only for Keepalived VRRP and its VIP.

- [ ] **Step 1: Add tests** that render/check each service template with deliberately different management, service, and client addresses and prove no cluster listener or peer URL uses `ansible_host`.
- [ ] **Step 2: Run the targeted tests and confirm they fail** against the current templates, which use `ansible_host` for all traffic and the default interface for Keepalived.
- [ ] **Step 3: Update the templates and verification playbook** to use the explicit address fields. Build PostgreSQL `pg_hba` entries from the zone CIDRs and keep the VIP on the client subnet.
- [ ] **Step 4: Run targeted tests and both Ansible syntax checks** with `tests/ansible-syntax-inventory.json`.
- [ ] **Step 5: Commit only the Ansible templates, verification, vars, and template tests** with `git add ansible/roles/etcd/templates/etcd.yml.j2 ansible/roles/postgresql_patroni/templates/patroni.yml.j2 ansible/roles/load_balancer/templates/haproxy.cfg.j2 ansible/roles/load_balancer/templates/keepalived.conf.j2 ansible/playbooks/verify.yml ansible/group_vars/all.yml tests/test_ansible_templates.py && git commit -m "feat: configure HA services on libvirt networks"`.

### Task 4: Remove Multipass and document libvirt operations

**Files:**
- Modify: `Makefile`
- Modify: `README.md`
- Modify: `docs/ha-testing/README.md`
- Modify: `docs/ha-testing/cases/06-routing-and-clients.md`
- Modify: `docs/superpowers/specs/2026-10-25-kvm-libvirt-ha-lab-design.md`
- Modify: `docs/superpowers/plans/2026-10-25-kvm-libvirt-ha.md`
- Modify: `tests/test_terraform_libvirt.py`
- Modify: `tests/test_terraform_image.py`
- Modify: `.gitignore`
- Delete: `scripts/multipass-bin/multipass`
- Delete: `tests/test_multipass_wrapper.py`
- Delete: `terraform/.generated/.gitkeep`
- Move: `terraform/libvirt/*.tf`, `cloud-init.yaml.tftpl`, `terraform.tfvars.example`, and `.terraform.lock.hcl` into `terraform/`; the libvirt lockfile replaces the obsolete root lockfile.
- Move the ignored libvirt provider cache to `terraform/.terraform/` if present; it is disposable and may instead be recreated by `terraform init`.
- Remove the now-empty `terraform/libvirt/` directory after the move.
- Modify: `tests/test_make_inventory.py`

- [x] **Step 1: Add/adjust Makefile and root-path tests** asserting Terraform runs from `terraform/`, check explicit deployment prerequisites including `nft` and `pg_isready` only for the targets that need them, and never require or invoke Multipass.
- [x] **Step 2: Run the targeted Makefile tests and confirm they fail** because the existing Makefile still requires Multipass and prepends its shim.
- [x] **Step 3: Flatten the libvirt root into `terraform/`, replacing the legacy lockfile with the libvirt lockfile; remove `.generated/.gitkeep`, Multipass Makefile variables/targets, wrapper/test files, and old deployment instructions.** The new local state starts fresh at `terraform/terraform.tfstate`; do not recreate/import the absent old state or tfvars. Apply the lab firewall helper only as part of explicit apply/up; remove its table on explicit destroy. Keep format, unit tests, and Terraform validation independent of `nft`, `pg_isready`, and a running libvirt daemon. Never install packages or alter host settings during validation. Document the new root/state, host prerequisites, local-only VIP, logical-zone limitation, and firewall behavior.
- [x] **Step 4: Run `python3 -m unittest discover -s tests -v`, `make fmt`, Terraform validate, and Ansible syntax checks.** Confirm active source/config/deployment docs no longer reference Multipass and all root-path tests target `terraform/`. Do not run apply/destroy or require a live libvirt daemon.
- [x] **Step 5: Commit the root flattening, Makefile/docs updates, and Multipass code removal** with only the reviewed Task 4 paths.

### Task 5: Final integration verification

**Files:**
- No additional files expected; fix only failures found in Tasks 1–4.

- [ ] **Step 1: Run `make test` and `make validate`** and capture outputs.
- [ ] **Step 2: Run `make plan`** against `terraform/` if provider planning can run without prohibited host setup; otherwise record the precise libvirt-daemon blocker. Confirm static tests and validation describe eight guests, correct networks, and no Multipass provider or resources.
- [ ] **Step 3: Confirm no `terraform apply`, `terraform destroy`, host package installation, host firewall mutation, or state-file deletion occurred.** Actual VM bring-up remains an operator-run step after host KVM/libvirt prerequisites are installed.
- [ ] **Step 4: Report the final test evidence and commit range**; do not commit or remove unrelated untracked package files.
