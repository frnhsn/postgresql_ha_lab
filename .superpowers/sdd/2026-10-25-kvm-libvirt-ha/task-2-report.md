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

## Follow-up review fix round: forwarding scope and runtime evidence

### Investigation / findings

Read the current libvirt network XML documentation at <https://libvirt.org/formatnetwork.html#connectivity> and the provider 0.9.1 network resource schema at <https://raw.githubusercontent.com/dmacvicar/terraform-provider-libvirt/v0.9.1/docs/resources/network.md>. Also inspected the installed provider's schema without connecting to libvirt:

```text
terraform -chdir=terraform/libvirt providers schema -json
```

Findings:

- Libvirt documents `forward mode='route'` as forwarding guest traffic through the host IP routing stack without NAT, with incoming and outgoing sessions unrestricted. Its optional `dev` attribute restricts forwarding to one named host device only.
- Provider 0.9.1 exposes `forward.dev` as one optional string. Each zone requires forwarding to *two* distinct peer-zone bridges, so choosing one `dev` cannot both permit all peer-zone paths and prevent forwarding elsewhere. Provider `libvirt_network` has no firewall-rule or nwfilter-definition resource.
- Provider 0.9.1 domain interfaces do expose `filter_ref`, but this only attaches a named nwfilter that must already exist; the provider cannot create/manage that filter. Therefore no safe peer-only forwarding restriction is expressible in the current provider root without adding an external host-managed filter/policy. I did not set an arbitrary `dev`, create host rules/scripts, or claim `route` mode itself scopes forwarding.
- Normal intended packet path: guest in zone A sends a packet for zone B/C to its service NIC's zone-A `.1` gateway. The host receives it on zone-A's libvirt bridge and routes it to the connected zone-B/C bridge. Return traffic is addressed to the origin zone subnet and the host routes it from that peer bridge back to zone A. The guest netplan routes describe this path, but do not constrain what a guest can send to the gateway or what the host forwards.
- Consequently, peer-zone routing is statically configured but runtime reachability (including host forwarding, firewall backend behavior, and return path) remains unverified without a libvirt daemon/host test. The reviewer finding is not closed by Terraform validation.

### Regression coverage

Added checks that management's only default route points to its own `.1` gateway, service routes include only zone CIDRs other than the guest's own zone and use that zone's `.1` gateway, and client network forwarding is omitted. Command:

```text
python3 -m unittest discover -s tests -p 'test_terraform_libvirt.py' -v
```

Result: **15 tests, OK**. No Terraform implementation change was made in this round: the new tests cover already-present routing intent, while the forwarding-scope requirement is not safely implementable with the provider's available network resource. This is therefore a documented limitation, not a claimed code fix.

### Operator prerequisite / safety boundary

Before activating these networks, an operator must provide and verify a host-managed, lab-scoped forwarding/filter policy (or predefine suitable libvirt nwfilters and have deployment reference them) that:

1. permits service forwarding only between the three named lab zone bridge interfaces and only for packets whose source and destination are within the corresponding configured zone CIDRs;
2. denies forwarded traffic from/to zone bridges for destinations outside the other two lab zone CIDRs, with return traffic limited to established/related sessions as appropriate for the selected firewall manager;
3. leaves management NAT/default routing independent and does not enable forwarding on the client network; and
4. is installed with precedence that actually constrains libvirt's permissive route-mode rules, using unique lab bridge names and without changing host-wide default policies.

No one-size-fits-all firewall commands are supplied because the host firewall manager/backend and libvirt version are unavailable, and applying policy is explicitly out of scope. Do not deploy route-mode networks for untrusted guests until this restriction is in place and verified. Do not attach these networks to a physical LAN.

### Verification for this fix round

```text
python3 -m unittest discover -s tests -p 'test_terraform_libvirt.py' -v
Ran 15 tests ... OK

terraform -chdir=terraform/libvirt fmt -check -recursive
Success!

terraform -chdir=terraform/libvirt validate
Success! The configuration is valid.

python3 -m unittest discover -s tests -v
Ran 37 tests ... OK
```

No apply/destroy, host changes, package installation, or physical-LAN attachment was performed. Finding 1 (runtime data-path proof) and the need for a host-managed policy remain open until operator-side deployment verification.

## Follow-up fix round 2: lab-scoped nftables forwarding helper

### RED

Added `tests/test_libvirt_firewall.py` first, importing the planned pure `render_nftables()` function and testing exact directional peer accepts, drops for other traffic on zone bridges, validation, atomic/idempotent operations, CLI behavior, and fail-closed handling. Before creating the implementation, ran:

```text
python3 -m unittest discover -s tests -p 'test_libvirt_firewall.py' -v
```

Result: **1 test-module import error**, expected because `scripts.libvirt_firewall` did not exist (`ModuleNotFoundError`). Also added the stable bridge/export regression to `test_terraform_libvirt.py`; before Terraform changes:

```text
python3 -m unittest discover -s tests -p 'test_terraform_libvirt.py' -v
```

Result: **16 tests, FAILED (failures=1)** because stable service bridge names/export were absent.

### GREEN implementation

- Added executable `scripts/libvirt_firewall.py` with pure `render_nftables(terraform_output)` and explicit `apply <terraform-output.json>` / `remove` commands. It validates the exact zone set, strict non-overlapping IPv4 CIDRs, unique safe Linux bridge names, and emits six directed peer-zone bridge/CIDR accepts plus ingress/egress drops for the three lab zone bridges. An `inet` forward chain has `policy accept`; packets unrelated to those bridges are not changed by this table.
- `apply` sends a single `nft -f -` batch beginning `destroy table inet pg_ha_lab`, followed by the complete table declaration. Nft processes this as one transaction; repeated apply replaces only this table without a gap. `remove` sends only `destroy table inet pg_ha_lab`, which is idempotent and cannot flush unrelated tables. Missing `nft`, invalid input, or nft failure returns nonzero; invalid input is rejected before subprocess execution.
- Tests mock `shutil.which` and `subprocess.run` for CLI cases; no test runs the real nft binary. Pure rendering tests cover the generated policy. No helper command was executed outside these mocked tests.
- Terraform assigns stable zone bridge names `pg-ha-zone-a`, `pg-ha-zone-b`, and `pg-ha-zone-c` and exports `zone_firewall_config` with bridge and service CIDR values for direct use with `terraform output -json`.
- The existing management default route, peer-only service routes, and client isolation are explicitly tested.
- No Makefile/README edits; Task 4 is to integrate invocation/teardown. No Terraform apply/destroy, host mutation, package installation, or physical-LAN attachment.

Example explicit operator invocation for Task 4 integration:

```text
terraform -chdir=terraform/libvirt output -json > /tmp/pg-ha-terraform-output.json
python3 scripts/libvirt_firewall.py apply /tmp/pg-ha-terraform-output.json
python3 scripts/libvirt_firewall.py remove
```

### Verification

```text
python3 -m unittest discover -s tests -p 'test_libvirt_firewall.py' -v
Ran 9 tests ... OK

python3 -m unittest discover -s tests -p 'test_terraform_libvirt.py' -v
Ran 16 tests ... OK

python3 -m unittest discover -s tests -p 'test_terraform_image.py' -v
Ran 1 test ... OK

terraform -chdir=terraform/libvirt init -backend=false
Terraform has been successfully initialized; reusing dmacvicar/libvirt v0.9.1.

terraform -chdir=terraform/libvirt fmt -check -recursive
Success!

terraform -chdir=terraform/libvirt validate
Success! The configuration is valid.

python3 -m unittest discover -s tests -v
Ran 47 tests ... OK
```

### Remaining operational concern

Neither Terraform schema validation nor the pure renderer proves that the host's nftables/kernel accepts or enforces the generated rules, or that libvirt route networks forward both directions on this host. `destroy table` requires nftables/kernel support for nft's idempotent `destroy` operation (upstream nftables documents this from nftables 1.0.7 / Linux 6.3); unsupported systems fail the atomic batch rather than partially replacing the table. The operator must validate the host versions and review/run the explicit apply only after inspecting the rendered rules, then verify cross-zone and management paths. The helper's accept policy is intentionally not a host-wide policy change; existing later nft base chains may still deny allowed peer packets, and the chain drops any other forwarded packet entering or leaving these three named bridges.
