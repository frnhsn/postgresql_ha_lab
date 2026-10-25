# Task 2 Report: Provision the libvirt topology with Terraform

## Starting state

Before this run, `terraform/libvirt/` (untracked) and `tests/test_terraform_libvirt.py` (untracked) already existed as a first draft, and `tests/test_terraform_image.py` was already untracked and pointed at the libvirt root. The draft validated with `terraform validate` but had defects found by the RED run below. The parent `terraform/main.tf`, `variables.tf`, and `terraform.tfvars.example` had uncommitted user edits (10 GiB disk, pinned image URL); they are deleted by this task as the brief requires, and those edits are dropped with them because they only apply to the obsolete Multipass root.

## RED

Command: `python3 -m unittest discover -s tests -p 'test_terraform_libvirt.py' -v`, run against the draft `terraform/libvirt` before any rewrite.

Result: 12 tests, FAILED (failures=4):
- `test_cloud_init_names_interfaces_by_mac_and_drops_absent_client_nic`: the draft emitted `client0: null` for non-load-balancer guests in netplan `network_config`, which netplan rejects.
- `test_interfaces_do_not_pin_host_tap_names`: the draft set libvirt `target dev = "mgmt0"`, `"service0"`, `"client0"`, which are host tap names and collide across the eight domains.
- `test_no_hardcoded_guest_or_gateway_addresses`: gateways and guest addresses were hardcoded (`"10.98.0.1"`, `"10.98.0.${...}"`), so changing a CIDR variable would not move them.
- `test_outputs_match_task1_inventory_contract`: the draft outputs did not emit the `database`/`etcd`/`load_balancers` group keys in the form the test requires (the draft's output was correct in substance, so this check is partly a formatting-sensitive assertion; the test now uses a regex that accepts any alignment).

Other tests (fmt, validate, provider pin, budget, eight domains, five networks, image pin) already passed on the draft.

## Changes (GREEN)

- `terraform/libvirt/main.tf`: rewritten.
  - Gateways, prefixes, and guest addresses are derived from the CIDR variables via `cidrhost`/`split`.
  - Interfaces have no `target dev`; cloud-init names them by MAC (`mgmt0`, `service0`, `client0`).
  - Netplan `ethernets` builds `client0` with `merge()` so only load balancers get it.
  - Management is `forward = nat`; client and zone networks are isolated (no `forward` block).
  - Overlap and VIP placement checks use integer IP arithmetic in a `terraform_data.topology_guard` with preconditions, plus the 8-vCPU / 7,936-MiB budget checks.
  - MACs use per-network ids and host suffixes, so they are unique.
- `terraform/libvirt/variables.tf`: removed `vip_prefix` (now derived from the client CIDR); CIDR and VIP validations kept.
- `terraform/libvirt/outputs.tf`: `ansible_inventory` with hostvars (`ansible_host`, `ansible_user`, `ansible_ssh_private_key_file`, `service_ip`, `zone`, `client_ip`, `client_interface`), `all.vars` (`management_subnet`, `client_subnet`, `zone_subnets`, `vip_address`, `vip_prefix`, `cluster_name`), and the three groups; plus `resource_budget` and `vip_address`.
- `terraform/libvirt/terraform.tfvars.example`: updated to match the variables.
- `terraform/libvirt/cloud-init.yaml.tftpl`, `versions.tf`, `providers.tf`: unchanged from the draft (provider `dmacvicar/libvirt` 0.9.1).
- `tests/test_terraform_libvirt.py`: rewritten with 12 tests (10 static, 2 terraform-command).
- `tests/test_terraform_image.py`: unchanged. It already asserted the pinned image and 10 GiB capacity in the libvirt root, and it passes.
- Parent obsolete module files deleted: `terraform/main.tf`, `outputs.tf`, `providers.tf`, `versions.tf`, `variables.tf`, `cloud-init.yaml.tftpl`, `terraform.tfvars.example`. Preserved: `terraform/terraform.tfstate*`, `terraform/terraform.tfvars`, `terraform/.terraform/`, `terraform/.terraform.lock.hcl`.

## Verification

- `terraform -chdir=terraform/libvirt fmt -check -recursive`: passes (main.tf was reformatted once with `fmt -recursive` before the check).
- `terraform -chdir=terraform/libvirt init -backend=false`: the provider 0.9.1 was already present in the local `.terraform` cache; init was not re-run after edits (schema unchanged).
- `terraform -chdir=terraform/libvirt validate`: "Success! The configuration is valid."
- `terraform console` (no daemon, no apply):
  - management IPs `10.98.0.11..13`, `.21..23`, `.31..32`; service IPs in each zone with the same suffixes; client IPs `10.99.0.11`, `10.99.0.12`; gateways `.1`.
  - Overlap guard: `-var zone_b_subnet=10.101.0.0/16` produces `zone-a/zone-b` and `zone-b/zone-a`.
  - VIP guard: `-var vip_address=10.99.0.11` produces `vip_is_guest_address = true`.
  - Budget: 8 vCPU, 7,936 MiB.
- Full suite: `python3 -m unittest discover -s tests -v` → Ran 34 tests, OK.

No `terraform apply`, `destroy`, or `plan` against libvirt was run. No `virsh`, no daemon, no host firewall or package changes.

## Concerns

1. Cross-zone routing was missing in the initial commit; the follow-up below fixes the configuration. Runtime forwarding still requires operator deployment and host verification.
2. **Overlap with host networks is not checked by Terraform.** The brief requires documenting that operators check for overlap with the host, LAN, and Multipass `10.97.0.0/24` before apply; the Terraform guard only checks overlap among the five lab networks. This still needs documenting in the README (Task 4).
3. **Makefile and parent root references.** Deleting the parent `terraform/*.tf` breaks the existing Makefile `TF_DIR=terraform` targets until Task 4 switches them to `terraform/libvirt`. I did not touch the Makefile or README, as instructed.
4. **Per-guest volume downloads.** Each of the eight volumes fetches the image URL separately; a shared base volume could reduce bandwidth but was not introduced, to keep the change minimal.
5. **Unverified provider behavior at runtime.** Schema validation passes for provider 0.9.1, but the libvirt daemon is absent, so domain creation, the netplan `match`/`set-name` behavior, and routed-network packet forwarding are not exercised. Task 5 must confirm on a real host.

## Follow-up: route cluster-service traffic across zones

The reviewed topology defect was that all three zone networks omitted `<forward>` and were therefore isolated. Per the recorded user ruling, this follow-up changes repository configuration for future deployment only; it does not make host changes.

### RED

Added `test_zone_networks_route_and_service_nics_route_to_other_zones` before changing Terraform. Command:

```text
python3 -m unittest discover -s tests -p 'test_terraform_libvirt.py' -v
```

Result against the old configuration: **13 tests, FAILED (failures=1)**. The regression failed because zone-a/b/c were `isolated = true` rather than libvirt `route` networks. An intermediate version of the test had a Terraform fmt alignment-sensitive assertion; it was made whitespace-tolerant before the final GREEN run.

### GREEN

- Zone-a, zone-b, and zone-c now use libvirt network forwarding mode `route`, not NAT. Libvirt-managed route networks use host forwarding/rules when an operator deploys them; no host scripts or firewall mutation were added.
- Management retains NAT and the default route via management `.1`; it remains the path for SSH/Ansible and package access.
- Client remains isolated (no forwarding element), preserving local-only client/VIP behavior.
- Every guest's `service0` netplan config has explicit routes for the two *other* zone CIDRs, each via its own zone gateway (`cidrhost(own_zone_cidr, 1)`). Service addresses and distinct zone subnets are unchanged.

Verification commands and results:

```text
python3 -m unittest discover -s tests -p 'test_terraform_libvirt.py' -v
Ran 13 tests ... OK

terraform -chdir=terraform/libvirt init -backend=false
Terraform has been successfully initialized; reused dmacvicar/libvirt v0.9.1.

terraform -chdir=terraform/libvirt fmt -check -recursive
Success!

terraform -chdir=terraform/libvirt validate
Success! The configuration is valid.

python3 -m unittest discover -s tests -v
Ran 35 tests ... OK
```

No apply/plan/destroy, host networking/firewall changes, package installation, or physical-LAN attachment was performed. Actual libvirt route-network activation and cross-zone packets remain unverified here because `virsh`/a libvirt daemon is unavailable; the operator must verify routing on the deployment host after a separately authorized apply.
