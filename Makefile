SHELL := /bin/bash
.SHELLFLAGS := -euo pipefail -c
.DEFAULT_GOAL := help

TF_DIR ?= terraform
ANSIBLE_DIR ?= ansible
INVENTORY ?= $(ANSIBLE_DIR)/inventory/generated.json
ANSIBLE_CONFIG_FILE := $(ANSIBLE_DIR)/ansible.cfg

.PHONY: help check-tools check-secrets init fmt test validate plan apply inventory configure verify up destroy

help:
	@printf '%s\n' \
	  'init       Initialize Terraform providers' \
	  'check-tools Check local prerequisites' \
	  'check-secrets Require an encrypted Ansible vault before provisioning' \
	  'fmt        Check Terraform formatting' \
	  'test       Run local helper tests' \
	  'validate   Validate Terraform and Ansible syntax' \
	  'plan       Validate and show the Terraform plan' \
	  'apply      Create or update the Multipass VMs' \
	  'inventory  Generate Ansible inventory from Terraform outputs' \
	  'configure  Apply Ansible configuration to the cluster' \
	  'verify     Check the healthy cluster baseline' \
	  'up         Apply infrastructure, configure, and verify' \
	  'destroy    Destroy the VMs (Terraform confirmation required)'

check-tools:
	@command -v multipass >/dev/null || { echo 'multipass is required on the Ubuntu host' >&2; exit 1; }
	@command -v terraform >/dev/null || { echo 'terraform >= 1.6 is required' >&2; exit 1; }
	@command -v ansible-playbook >/dev/null || { echo 'ansible-core >= 2.15 is required' >&2; exit 1; }
	@command -v ansible-vault >/dev/null || { echo 'ansible-vault is required' >&2; exit 1; }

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

plan: validate
	terraform -chdir=$(TF_DIR) plan

apply: check-tools init
	terraform -chdir=$(TF_DIR) apply

inventory: check-tools
	@mkdir -p "$(dir $(INVENTORY))"
	terraform -chdir=$(TF_DIR) output -json \
		| python3 scripts/render_inventory.py > $(INVENTORY).tmp
	mv $(INVENTORY).tmp $(INVENTORY)

configure: inventory
	ANSIBLE_CONFIG=$(ANSIBLE_CONFIG_FILE) ansible-playbook \
		--ask-vault-pass -i $(INVENTORY) $(ANSIBLE_DIR)/playbooks/site.yml

verify: inventory
	ANSIBLE_CONFIG=$(ANSIBLE_CONFIG_FILE) ansible-playbook \
		--ask-vault-pass -i $(INVENTORY) $(ANSIBLE_DIR)/playbooks/verify.yml

up: check-secrets
	$(MAKE) apply
	$(MAKE) configure
	$(MAKE) verify

destroy:
	terraform -chdir=$(TF_DIR) destroy
