SHELL := /bin/bash
.SHELLFLAGS := -euo pipefail -c
.DEFAULT_GOAL := help

TF_DIR ?= terraform
TF_VARS ?= $(abspath $(TF_DIR)/terraform.tfvars)
ANSIBLE_DIR ?= ansible
INVENTORY ?= $(ANSIBLE_DIR)/inventory/generated.json
ANSIBLE_CONFIG_FILE := $(ANSIBLE_DIR)/ansible.cfg
SUDO ?= sudo

.PHONY: help check-tools check-ansible-tools check-firewall-tools check-image-tools check-libvirt-tools check-verify-tools check-secrets init fmt test validate plan apply inventory configure verify up destroy

help:
	@printf '%s\n' \
	  'init       Initialize Terraform providers' \
	  'check-tools Check local prerequisites' \
	  'check-secrets Require an encrypted Ansible vault before provisioning' \
	  'fmt        Check Terraform formatting' \
	  'test       Run local helper tests' \
	  'validate   Validate Terraform and Ansible syntax' \
	  'plan       Validate and show the Terraform plan' \
	  'apply      Create or update the libvirt VMs' \
	  'inventory  Generate Ansible inventory from Terraform outputs' \
	  'configure  Apply Ansible configuration to the cluster' \
	  'verify     Check the healthy cluster baseline' \
	  'up         Apply infrastructure, configure, and verify' \
	  'destroy    Destroy the libvirt VMs (Terraform confirmation required)'

check-tools:
	@command -v terraform >/dev/null || { echo 'terraform >= 1.6 is required' >&2; exit 1; }
	@command -v ansible-playbook >/dev/null || { echo 'ansible-core >= 2.15 is required' >&2; exit 1; }
	@command -v ansible-vault >/dev/null || { echo 'ansible-vault is required' >&2; exit 1; }

check-ansible-tools:
	@command -v ansible >/dev/null || { echo 'ansible is required to run the management SSH preflight' >&2; exit 1; }

check-firewall-tools:
	@command -v nft >/dev/null || { echo 'nft is required to manage the lab firewall' >&2; exit 1; }
	@if [[ -n "$(strip $(SUDO))" ]]; then \
		$(SUDO) -v || { echo 'sudo authorization is required for the lab firewall; set SUDO= if already privileged' >&2; exit 1; }; \
	fi

check-image-tools:
	@command -v sudo >/dev/null || { echo 'sudo is required for cloud-init-free guest image preparation' >&2; exit 1; }
	@command -v virt-customize >/dev/null || { echo 'virt-customize is required to prepare cloud-init-free guest images' >&2; exit 1; }
	@sudo -n true || { echo 'non-interactive sudo authorization is required for guest image preparation' >&2; exit 1; }

check-libvirt-tools:
	@command -v virsh >/dev/null || { echo 'virsh is required to start inactive lab networks' >&2; exit 1; }

check-verify-tools:
	@command -v pg_isready >/dev/null || { echo 'pg_isready is required to verify the client VIP' >&2; exit 1; }

check-secrets:
	@test -f "$(ANSIBLE_DIR)/group_vars/all/vault.yml" || { \
		echo 'Create and encrypt ansible/group_vars/all/vault.yml before provisioning' >&2; exit 1; }
	@grep -q '^\$$ANSIBLE_VAULT;' "$(ANSIBLE_DIR)/group_vars/all/vault.yml" || { \
		echo 'The Ansible vault file must be encrypted before provisioning' >&2; exit 1; }

init: check-tools
	terraform -chdir=$(TF_DIR) init

fmt:
	terraform -chdir=$(TF_DIR) fmt -check -recursive

test:
	python3 -m unittest discover -s tests -v

validate: check-tools init fmt test
	terraform -chdir=$(TF_DIR) validate
	ANSIBLE_CONFIG=$(ANSIBLE_CONFIG_FILE) ansible-playbook --syntax-check \
		-i tests/ansible-syntax-inventory.json $(ANSIBLE_DIR)/playbooks/site.yml
	ANSIBLE_CONFIG=$(ANSIBLE_CONFIG_FILE) ansible-playbook --syntax-check \
		-i tests/ansible-syntax-inventory.json $(ANSIBLE_DIR)/playbooks/verify.yml
	ANSIBLE_CONFIG=$(ANSIBLE_CONFIG_FILE) ansible-playbook --syntax-check \
		-i localhost, $(ANSIBLE_DIR)/playbooks/host-network.yml

plan: validate
	terraform -chdir=$(TF_DIR) plan -var-file="$(TF_VARS)"

apply: check-tools check-firewall-tools check-image-tools check-libvirt-tools init
	@cluster_name=$$(terraform -chdir=$(TF_DIR) console -no-color -var-file="$(TF_VARS)" <<< 'var.cluster_name' | tr -d '"'); \
		libvirt_uri=$$(terraform -chdir=$(TF_DIR) console -no-color -var-file="$(TF_VARS)" <<< 'var.libvirt_uri' | tr -d '"'); \
		defined_networks=$$(virsh -c "$$libvirt_uri" net-list --all --name); \
		active_networks=$$(virsh -c "$$libvirt_uri" net-list --name); \
		for network in client-routed zone-a zone-b zone-c management; do \
			name="$$cluster_name-$$network"; \
			if grep -Fqx "$$name" <<< "$$defined_networks" && ! grep -Fqx "$$name" <<< "$$active_networks"; then \
				virsh -c "$$libvirt_uri" net-start "$$name"; \
			fi; \
		done
	terraform -chdir=$(TF_DIR) apply -var-file="$(TF_VARS)"
	@output=$$(mktemp); trap 'rm -f "$$output"' EXIT; \
		terraform -chdir=$(TF_DIR) output -json > "$$output"; \
		$(SUDO) python3 scripts/libvirt_firewall.py apply "$$output"

inventory: check-tools
	@mkdir -p "$(dir $(INVENTORY))"
	terraform -chdir=$(TF_DIR) output -json \
		| python3 scripts/render_inventory.py > $(INVENTORY).tmp
	mv $(INVENTORY).tmp $(INVENTORY)

configure: check-ansible-tools inventory
	ANSIBLE_CONFIG=$(ANSIBLE_CONFIG_FILE) ansible \
		-i $(INVENTORY) all -m ansible.builtin.ping -u ubuntu
	ANSIBLE_CONFIG=$(ANSIBLE_CONFIG_FILE) ansible-playbook \
		--ask-vault-pass --ask-become-pass -i $(INVENTORY) $(ANSIBLE_DIR)/playbooks/site.yml

verify: check-verify-tools inventory
	ANSIBLE_CONFIG=$(ANSIBLE_CONFIG_FILE) ansible-playbook \
		--ask-vault-pass -i $(INVENTORY) $(ANSIBLE_DIR)/playbooks/verify.yml

up: check-secrets
	$(MAKE) apply
	$(MAKE) configure
	$(MAKE) verify

destroy: check-tools check-firewall-tools init
	terraform -chdir=$(TF_DIR) destroy -var-file="$(TF_VARS)"
	ANSIBLE_CONFIG=$(ANSIBLE_CONFIG_FILE) ansible-playbook -i localhost, \
		$(ANSIBLE_DIR)/playbooks/host-network.yml -e lab_router_state=absent
	$(SUDO) python3 scripts/libvirt_firewall.py remove
