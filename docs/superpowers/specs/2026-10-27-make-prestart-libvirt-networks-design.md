# Makefile Pre-Start for Libvirt Networks

## Intent

Avoid domain-start failures when a lab network exists in libvirt but is inactive, such as after a host reboot before autostart has been applied.

## Selected approach

Before `terraform apply`, the Makefile resolves the configured `cluster_name` and `libvirt_uri`, checks the five expected lab networks, and starts only those that are defined and inactive. Missing networks are skipped so a fresh deployment can create them; `virsh` errors for defined networks stop the apply. Remove the redundant explicit `depends_on`; the domain interface references already establish Terraform ordering but do not activate a stopped network.

## Alternatives considered

- **Automatic pre-start in `make apply` (selected):** makes the regular apply workflow recover existing inactive networks while preserving first-time provisioning.
- **Separate `make start-networks` target:** simpler separation, but requires operators to remember an extra command before apply.
- **Rely on Terraform dependency ordering:** rejected because ordering cannot activate an already-defined inactive network.

## Constraints and success criteria

- Keep `autostart = true` on every Terraform-managed domain and network.
- Start only the five expected lab networks, using Terraform's effective cluster name and libvirt URI; never start unrelated networks.
- Tests use fake Terraform/virsh commands and do not mutate host libvirt state.
- Preserve the user's `tests/test_terraform_libvirt.py` coverage; the path is currently deleted in the working tree and should be restored with its relevant current tests.
- `make apply` starts defined inactive lab networks before Terraform starts domains; missing networks do not prevent initial provisioning.
