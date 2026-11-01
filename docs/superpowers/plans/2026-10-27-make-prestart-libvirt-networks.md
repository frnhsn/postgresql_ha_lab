# Makefile Libvirt Network Pre-Start Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make `make apply` start any existing inactive lab networks before Terraform starts the domains.

**Architecture:** Resolve `var.cluster_name` and `var.libvirt_uri` with Terraform console, compare the five expected networks against `virsh net-list --all` and active network output, then start only defined inactive lab networks. Keep the operation in the Makefile apply workflow; Terraform resource references remain the dependency mechanism.

**Tech Stack:** Terraform, Make, Bash, `virsh`, Python 3 `unittest`.

**Spec:** `docs/superpowers/specs/2026-10-27-make-prestart-libvirt-networks-design.md`

## Global Constraints

- Preserve the user's existing edits, including sudo handling and Terraform autostart settings.
- Do not start or modify networks outside the configured lab cluster prefix.
- Missing lab networks are valid before first provisioning; errors querying libvirt or starting a defined inactive lab network must fail before `terraform apply`.
- Tests must use fake commands and must not access or modify host libvirt state.
- Restore and preserve `tests/test_terraform_libvirt.py`, retaining existing test coverage and current provider assumptions.

## Review Focus

- Custom `cluster_name` or `libvirt_uri`: tests verify Make uses effective Terraform values rather than hard-coded defaults.
- First deployment with no defined networks: tests verify the pre-start step skips missing networks and allows Terraform to proceed.
- Existing active or inactive networks: tests verify only defined inactive lab networks receive `net-start`.
- Failure to query/start networks: tests verify the command fails before Terraform apply rather than hiding errors.
- Unrelated networks: tests verify names outside the lab's five expected networks are untouched.

---

### Task 1: Cover and implement Makefile network pre-start

**Files:**
- Modify: `Makefile`
- Modify: `tests/test_make_inventory.py`
- Modify: `terraform/main.tf`

**Interfaces:**
- Terraform variables `cluster_name` and `libvirt_uri` determine expected network names and the connection URI.
- Expected logical network suffixes are exactly `management`, `client`, `zone-a`, `zone-b`, and `zone-c`.

- [ ] **Step 1: Extend the Makefile integration test** with fake Terraform console output and fake `virsh` list/start behavior. Assert defined inactive lab networks start before `terraform apply`, active and missing networks are not started, and a custom cluster prefix/URI is respected.
- [ ] **Step 2: Run `python3 -m unittest tests.test_make_inventory.MakeInventoryTests.test_apply_starts_defined_inactive_networks_before_terraform -v`** and confirm it fails because Makefile does not yet invoke `virsh`.
- [ ] **Step 3: Add a `virsh` prerequisite scoped to `apply` and add a pre-start recipe before `terraform apply`.** Resolve `cluster_name` and `libvirt_uri` from Terraform console; query defined/active networks; start only defined inactive members of the five-name lab set; propagate query/start errors.
- [ ] **Step 4: Remove `depends_on = [libvirt_network.lab]` from the domain resource**; direct network references already order Terraform operations and the explicit dependency cannot start inactive networks.
- [ ] **Step 5: Run the targeted Makefile test and `python3 -m unittest discover -s tests -p 'test_make_inventory.py' -v`**; require all to pass using fake commands.

### Task 2: Restore Terraform regression coverage and document the workflow

**Files:**
- Restore: `tests/test_terraform_libvirt.py`
- Modify: `tests/test_terraform_libvirt.py`
- Modify: `README.md`

**Interfaces:**
- Preserve the existing provider pin, topology, disk, and autostart tests; retain `autostart = true` checks for both Terraform resource types and `running = true` for domains.
- Document that `make apply` starts existing inactive lab networks before provisioning and requires the `virsh` client.

- [ ] **Step 1: Restore the deleted Terraform test module with its existing coverage**, including the current provider/storage checks and the autostart regression test; adjust whitespace-sensitive checks to tolerate canonical `terraform fmt` alignment.
- [ ] **Step 2: Run `python3 -m unittest tests.test_terraform_libvirt -v`** and confirm the restored tests pass against current Terraform configuration.
- [ ] **Step 3: Update README host prerequisites and apply behavior** to mention `virsh` and the inactive-network pre-start without implying unrelated networks are touched.
- [ ] **Step 4: Run `make fmt`, `make test`, `make validate`, and `git diff --check`**; do not run Terraform apply/destroy or real `virsh` commands.
