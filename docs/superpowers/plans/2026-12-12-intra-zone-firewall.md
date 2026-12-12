# Same-Zone Firewall Traffic Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Permit guests in each workload zone to communicate with guests on that same zone bridge, without weakening other firewall policy.

**Architecture:** Extend the existing nftables renderer to emit one same-bridge, same-CIDR accept rule per configured zone before the final lab-bridge drops. Regression tests will pin the generated rules and their ordering; no live firewall apply is included.

**Tech Stack:** Python 3, nftables batch text, `unittest`.

**Spec:** `docs/superpowers/specs/2026-12-12-intra-zone-firewall-design.md`

## Global Constraints

- Allow traffic only when it enters and leaves the same configured zone bridge, and both source and destination addresses belong to that zone's CIDR.
- Put the accept rules before the existing lab-bridge drop rules.
- Preserve inter-zone, client, egress, NAT, and unrelated host firewall policy.
- Do not apply firewall changes to the live host as part of this code change.

## Review Focus

- Every configured zone gets its own rule with the matching bridge and CIDR; assert exact rules for zone-a, zone-b, and zone-c.
- Same-zone accepts precede the blanket bridge drop; assert rule ordering.
- Existing inter-zone permissions remain unchanged; retain and run the current directed inter-zone assertions.
- Existing client-to-zone ports remain unchanged; retain and run the current client-port assertions.
- Unsolicited forwarding remains blocked; retain and run the current final-drop assertions.

---

### Task 1: Render and test same-zone accepts

**Files:**
- Modify: `tests/test_libvirt_firewall.py`
- Modify: `scripts/libvirt_firewall.py`

**Interfaces:**
- Consumes: `render_nftables(terraform_output: dict[str, Any]) -> str` and the existing `terraform_output()` test fixture.
- Produces: Same-zone rules in rendered output, one per entry in `ZONE_NAMES`, scoped to the zone's bridge and CIDR.

- [ ] **Step 1: Add regression test** `test_allows_same_zone_bridge_traffic_for_each_zone` in `tests/test_libvirt_firewall.py`. For each zone, assert the exact line `iifname "<bridge>" oifname "<bridge>" ip saddr <cidr> ip daddr <cidr> counter accept` is present, and that its index precedes `iifname @lab_bridges drop`.
- [ ] **Step 2: Run the firewall tests and confirm the new assertion fails**

  Run: `python3 -m unittest discover -s tests -p test_libvirt_firewall.py -v`

  Expected: the new test fails because the renderer emits no same-zone accept rules; existing tests pass.
- [ ] **Step 3: Implement the minimal renderer change** in `scripts/libvirt_firewall.py`: append one same-zone accept rule per `ZONE_NAMES` entry, using that zone's configured bridge and CIDR, before the existing final drop rules. Do not change other rule conditions or ordering.
- [ ] **Step 4: Run firewall tests**

  Run: `python3 -m unittest discover -s tests -p test_libvirt_firewall.py -v`

  Expected: all firewall tests pass.
- [ ] **Step 5: Run the full test suite**

  Run: `make test`

  Expected: all tests pass. Do not apply the generated rules to the host.
