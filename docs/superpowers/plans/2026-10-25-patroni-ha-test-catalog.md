# Patroni HA Test Catalog Documentation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Document the lab topology, test workflow, tooling layout, and all 134 production-oriented failure scenarios with actionable test details and honest single-host simulation limits.

**Architecture:** Create an overview/index and nine domain-focused Markdown case files under `docs/ha-testing/`. Preserve stable IDs `HA-001` through `HA-134`; each case records fault injection, observations, assertions, and simulation limitations. This task creates documentation only, not executable chaos tests or Ansible fault-injection code.

**Tech Stack:** Markdown; proposed future test tooling is Ansible plus Python pytest/scripts.

**Spec:** User-approved split layout and case fields from the conversation.

## Global Constraints

- The lab contains three PostgreSQL/Patroni VMs, three etcd VMs, and two HAProxy/Keepalived VMs on one physical host.
- Mark a scenario **Yes**, **Partial**, or **No** for single-host simulation and explain the limitation for each case.
- Do not imply that VM-level simulation proves resilience to physical host, host-storage, site, or independent-network failure.
- Every case must state what is injected, what metrics/evidence are observed, and the outcome assertion.
- Retain IDs `HA-001`–`HA-134` aligned to the previously presented register.
- Do not change application, Terraform, Ansible deployment, or test-runner code.

## Review Focus

- Missing/duplicated case IDs: index and case-file ranges must cover exactly `HA-001`–`HA-134` once.
- Weak assertions: tests must check service/data behavior, not merely process or port availability.
- Overstated single-host fidelity: physical-host failures must be marked untestable or only approximated.
- Destructive injections: recovery and disposable-environment safeguards must be explicit.
- Cross-file navigation: overview links and case headings must agree.

---

### Task 1: Create overview, architecture, workflow, and tooling guidance

**Files:**
- Create: `docs/ha-testing/README.md`

- [ ] **Step 1: Document topology and scope**

Describe the 3 database + 3 etcd + 2 load-balancer VM topology, their single shared physical host, what this can test, and what it cannot prove.

- [ ] **Step 2: Document the repeatable test workflow**

Specify preflight/safety gate, baseline, data-position capture, single fault injection, observation, assertions, cleanup/recovery, and evidence retention.

- [ ] **Step 3: Document the proposed tooling and folders**

Describe Ansible for controlled setup/injection and pytest/Python for probes/assertions; show the proposed `ansible/playbooks/ha-test-*`, `ansible/roles/ha_test_faults/`, and `tests/ha/` layout as a proposal, not existing implementation.

- [ ] **Step 4: Add simulation legend and case index**

Define **Yes**, **Partial**, and **No**; link all nine case files and their ID ranges.

### Task 2: Add domain case catalogs

**Files:**
- Create: `docs/ha-testing/cases/01-infrastructure.md` (`HA-001`–`HA-010`)
- Create: `docs/ha-testing/cases/02-network-and-time.md` (`HA-011`–`HA-027`)
- Create: `docs/ha-testing/cases/03-etcd-dcs.md` (`HA-028`–`HA-040`)
- Create: `docs/ha-testing/cases/04-patroni-and-failover.md` (`HA-041`–`HA-056`)
- Create: `docs/ha-testing/cases/05-postgresql-and-data.md` (`HA-057`–`HA-076`)
- Create: `docs/ha-testing/cases/06-routing-and-clients.md` (`HA-077`–`HA-090`)
- Create: `docs/ha-testing/cases/07-backup-and-disaster-recovery.md` (`HA-091`–`HA-100`)
- Create: `docs/ha-testing/cases/08-operations-and-security.md` (`HA-101`–`HA-122`)
- Create: `docs/ha-testing/cases/09-compound-failures.md` (`HA-123`–`HA-134`)

- [ ] **Step 1: Add every case with a consistent entry structure**

For each ID include title, injected fault/action, metrics and evidence to observe, outcome assertion, and single-host simulation classification with explanation. Mark unsafe or destructive scenarios as disposable-environment-only.

- [ ] **Step 2: Preserve the previously established case mapping**

Keep all 134 scenarios represented and in their assigned domain ranges; do not silently drop or merge entries.

### Task 3: Validate documentation consistency

**Files:**
- Verify: `docs/ha-testing/README.md`
- Verify: all files under `docs/ha-testing/cases/`

- [ ] **Step 1: Verify ID coverage and uniqueness**

Check that IDs `HA-001`–`HA-134` appear exactly once as case headings and that each file's range is correct.

- [ ] **Step 2: Verify required fields and links**

Check every case has injection, observations, assertion, and single-host limit; verify all overview links resolve.

- [ ] **Step 3: Review safety and claim accuracy**

Check host-wide failure cases do not claim survivability on one host, and ensure destructive cases require disposable targets and cleanup.

- [ ] **Step 4: Run available documentation checks**

Run any existing Markdown/link/lint tooling if present; otherwise perform scripted/manual checks for IDs, headings, required labels, and links. Report unavailable checks rather than claiming them as passed.
