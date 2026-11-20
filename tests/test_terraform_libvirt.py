import os
from pathlib import Path
import re
import shutil
import subprocess
import unittest


PROJECT = Path(__file__).resolve().parents[1]
ROOT = PROJECT / "terraform"
TERRAFORM = shutil.which("terraform")
DEFAULT_CIDRS = {
    "client_subnet": "10.99.0.0/24",
    "zone_a_subnet": "10.101.0.0/24",
    "zone_b_subnet": "10.102.0.0/24",
    "zone_c_subnet": "10.103.0.0/24",
}
NODES = {
    "pg1": "zone-a",
    "etcd1": "zone-a",
    "pg2": "zone-b",
    "etcd2": "zone-b",
    "pg3": "zone-c",
    "etcd3": "zone-c",
}


def read(name):
    return (ROOT / name).read_text()


class TerraformLibvirtStaticTests(unittest.TestCase):
    def test_libvirt_root_is_flattened_into_terraform_directory(self):
        root = PROJECT / "terraform"
        for name in ("main.tf", "outputs.tf", "variables.tf", "versions.tf", ".terraform.lock.hcl"):
            with self.subTest(name=name):
                self.assertTrue((root / name).is_file(), f"expected {name} in the terraform root")

    def setUp(self):
        self.main = read("main.tf")
        self.outputs = read("outputs.tf")
        self.variables = read("variables.tf")
        self.versions = read("versions.tf")
        self.cloud_init = read("cloud-init.yaml.tftpl")

    def test_provider_is_pinned_and_root_is_separate(self):
        self.assertIn('source  = "dmacvicar/libvirt"', self.versions)
        self.assertIn('version = "0.9.9"', self.versions)
        self.assertIn('version     = "0.9.9"', read(".terraform.lock.hcl"))
        self.assertNotIn("multipass", (self.versions + self.main + self.outputs).lower())
        for name in ("main.tf", "outputs.tf", "variables.tf", "providers.tf", "versions.tf"):
            self.assertNotIn("terraform.tfstate", read(name))

    def test_declares_eight_domains_and_four_workload_networks(self):
        self.assertEqual(self.main.count('resource "libvirt_domain" "node"'), 1)
        self.assertEqual(self.main.count('resource "libvirt_network" "lab"'), 1)
        self.assertEqual(self.main.count('resource "libvirt_network"'), 2)
        nodes = self.main.split("  nodes = {", 1)[1].split("\n  }", 1)[0]
        self.assertEqual(len(re.findall(r"(?m)^\s*(?:pg[1-3]|etcd[1-3]|lb[1-2])\s*=", nodes)), 8)
        for name, zone in NODES.items():
            self.assertRegex(self.main, rf'\n\s*{name}\s*=\s*\{{[^\n]*zone\s*=\s*"{zone}"')
        for network in ("client", "zone-a", "zone-b", "zone-c"):
            self.assertRegex(self.main, rf'\n\s*{re.escape(network)}\s*=\s*\{{\s*cidr')
        self.assertIn('variable "management_subnet"', self.variables)

    def test_domains_and_networks_autostart_on_host_boot(self):
        network = self.main.split('resource "libvirt_network" "lab" {', 1)[1].split("\n}", 1)[0]
        domain = self.main.split('resource "libvirt_domain" "node" {', 1)[1].split("\n}", 1)[0]

        self.assertRegex(network, r'(?m)^\s*autostart\s*=\s*true\s*$')
        self.assertRegex(domain, r'(?m)^\s*autostart\s*=\s*true\s*$')
        self.assertRegex(domain, r'(?m)^\s*running\s*=\s*true\s*$')

    def test_domains_declare_hvm_operating_system_type(self):
        domain = self.main.split('resource "libvirt_domain" "node" {', 1)[1].split("\n}", 1)[0]
        self.assertRegex(domain, r'os\s*=\s*\{\s*type\s*=\s*"hvm"\s*\}')

    def test_domains_configure_a_pty_serial_console_pair(self):
        domain = self.main.split('resource "libvirt_domain" "node" {', 1)[1].split("\n}", 1)[0]

        self.assertIn("serials = [", domain)
        self.assertIn('source = { pty = { path = "" } }', domain)
        self.assertRegex(domain, r'target\s*=\s*\{\s*type\s*=\s*"isa-serial"\s*port\s*=\s*0\s*\}')
        self.assertIn("consoles = [", domain)
        self.assertRegex(domain, r'target\s*=\s*\{\s*type\s*=\s*"serial"\s*port\s*=\s*0\s*\}')

    def test_domains_configure_the_qemu_guest_agent_channel(self):
        domain = self.main.split('resource "libvirt_domain" "node" {', 1)[1].split("\n}", 1)[0]

        self.assertIn("channels = [", domain)
        self.assertIn('source = { unix = { mode = "bind" } }', domain)
        self.assertIn('virt_io = { name = "org.qemu.guest_agent.0" }', domain)

    def test_budget_and_disk_sizing(self):
        self.assertRegex(self.main, r"cpus\s*=\s*1\b")
        self.assertRegex(self.main, r"(?m)^\s*vcpu\s*=\s*each\.value\.cpus\s*$")
        self.assertRegex(self.main, r"(?m)^\s*memory\s*=\s*each\.value\.memory \* 1024\s*$")
        self.assertIn("capacity = 10 * 1024 * 1024 * 1024", self.main)
        self.assertIn("total_vcpus", self.main)
        self.assertIn("total_memory_mib", self.main)
        self.assertIn("<= 8", self.main)
        self.assertIn("<= 7936", self.main)

    def test_vm_disks_use_a_terraform_managed_storage_pool(self):
        self.assertIn('resource "libvirt_pool" "lab"', self.main)
        pool = self.main.split('resource "libvirt_pool" "lab" {', 1)[1].split("\n}", 1)[0]
        self.assertIn('type = "dir"', pool)
        self.assertIn("path = var.libvirt_image_dir", pool)

        volume = self.main.split('resource "libvirt_volume" "disk" {', 1)[1].split("\n}", 1)[0]
        self.assertIn("pool     = libvirt_pool.lab.name", volume)

        domain = self.main.split('resource "libvirt_domain" "node" {', 1)[1].split("\n}", 1)[0]
        self.assertIn("pool = libvirt_pool.lab.name", domain)
        self.assertNotIn('pool = "default"', self.main)

    def test_storage_pool_uses_operator_prepared_mnt_path_without_local_permission_mutations(self):
        self.assertIn('default     = "/mnt/vm-storage/pg-ha"', self.variables)
        self.assertRegex(read("terraform.tfvars.example"), r'(?m)^libvirt_image_dir\s*=\s*"/mnt/vm-storage/pg-ha"$')
        for resource in ("libvirt_image_dir", "ubuntu_base_permissions", "image_permissions"):
            self.assertNotIn(f'resource "terraform_data" "{resource}"', self.main)
        self.assertNotIn('provisioner "local-exec"', self.main.split('resource "terraform_data" "guest_bootstrap" {', 1)[0])
        self.assertNotIn("libvirt_image_dir_mode", self.variables)
        self.assertNotIn("libvirt_image_owner", self.variables)
        self.assertNotIn("libvirt_image_group", self.variables)
        self.assertNotIn("libvirt_image_file_mode", self.variables)

    def test_ten_gib_vm_disks_are_qcow2_overlays_on_the_cloud_image(self):
        self.assertIn('resource "libvirt_volume" "ubuntu_base"', self.main)
        base = self.main.split('resource "libvirt_volume" "ubuntu_base" {', 1)[1].split("\n}", 1)[0]
        self.assertIn("create = { content = { url = var.ubuntu_image } }", base)
        self.assertNotIn("capacity", base)
        self.assertIn('format = { type = "qcow2" }', base)

        disk = self.main.split('resource "libvirt_volume" "disk" {', 1)[1].split("\n}", 1)[0]
        self.assertIn("capacity = 10 * 1024 * 1024 * 1024", disk)
        self.assertIn("backing_store", disk)
        self.assertRegex(disk, r"path\s*=\s*libvirt_volume\.ubuntu_base\.path")
        self.assertIn('format = { type = "qcow2" }', disk)
        self.assertNotIn("create", disk)

    def test_domain_attaches_qcow2_volumes_with_the_qcow2_driver(self):
        domain = self.main.split('resource "libvirt_domain" "node" {', 1)[1].split("\n}", 1)[0]
        self.assertRegex(
            domain,
            r'(?s)disks\s*=\s*\[\s*\{\s*device\s*=\s*"disk",\s*'
            r'driver\s*=\s*\{\s*name\s*=\s*"qemu",\s*type\s*=\s*"qcow2"\s*\}',
        )

    def test_default_cidrs_are_configurable_variables(self):
        for name, cidr in DEFAULT_CIDRS.items():
            self.assertRegex(self.variables, rf'variable "{name}"[^}}]*default\s*=\s*"{re.escape(cidr)}"')

    def test_management_subnet_contract_uses_default_gateway_and_node_addresses(self):
        self.assertRegex(self.variables, r'variable "management_subnet"[^}]*default\s*=\s*"10\.98\.0\.0/24"')
        self.assertRegex(read("terraform.tfvars.example"), r'(?m)^management_subnet\s*=\s*"10\.98\.0\.0/24"$')
        self.assertRegex(self.variables, r'condition\s*=\s*can\(cidrnetmask\(var\.management_subnet\)\)')
        self.assertRegex(self.main, r'management_gateway\s*=\s*cidrhost\(var\.management_subnet,\s*1\)')
        self.assertRegex(self.main, r'management_ip\s*=\s*\{\s*for name, node in local\.nodes\s*:\s*name => cidrhost\(var\.management_subnet, node\.management_suffix\)\s*\}')
        self.assertIn('ansible_host                 = local.management_ip[name]', self.outputs)

    def test_management_suffixes_are_static_unique_and_workload_suffixes_stay_unchanged(self):
        for node, suffix in (
            ("pg1", 11),
            ("pg2", 12),
            ("pg3", 13),
            ("etcd1", 21),
            ("etcd2", 22),
            ("etcd3", 23),
            ("lb1", 31),
            ("lb2", 32),
        ):
            self.assertRegex(self.main, rf'(?m)^\s*{node}\s*=\s*\{{[^\n]*management_suffix\s*=\s*{suffix}\b')

    def test_pinned_ubuntu_image(self):
        self.assertIn(
            "https://cloud-images.ubuntu.com/releases/noble/release-20261017/ubuntu-24.04-server-cloudimg-amd64.img",
            self.variables,
        )

    def test_no_hardcoded_guest_or_gateway_addresses(self):
        for name, source in (("main.tf", self.main), ("outputs.tf", self.outputs), ("cloud-init.yaml.tftpl", self.cloud_init)):
            self.assertIsNone(re.search(r'"10\.(98|99|101|102|103)\.', source), name)

    def test_interfaces_do_not_pin_host_tap_names(self):
        self.assertNotRegex(self.main, r'target\s*=\s*\{\s*dev\s*=\s*"(mgmt0|service0|client0)"')

    def test_each_domain_has_two_virtio_nics_with_role_specific_networks_and_macs(self):
        domain = self.main.split('resource "libvirt_domain" "node" {', 1)[1].split("\n}", 1)[0]
        self.assertIn("interfaces = [", domain)
        self.assertEqual(domain.count("source = { network ="), 2)
        self.assertEqual(domain.count('model = { type = "virtio" }'), 2)
        self.assertNotIn("interfaces = concat(", domain)
        self.assertIn('network = libvirt_network.lab[local.node_network[each.key]].name', domain)
        self.assertIn('network = libvirt_network.management.name', domain)
        self.assertIn('mac = { address = local.management_mac[each.key] }', domain)
        self.assertIn('mac = { address = local.mac[each.key] }', domain)
        self.assertIn('service0', self.main)
        self.assertIn('client0', self.main)
        self.assertIn('"mgmt0"', self.main)

    def test_surviving_service_and_client_nics_keep_their_existing_macs(self):
        self.assertRegex(self.main, r'node_interface\s*=.*"client0".*"service0"')
        self.assertRegex(self.main, r'node\.role\s*==\s*"load_balancers"\s*\?\s*3\s*:\s*2')

    def test_management_network_is_added_without_a_dhcp_pool_or_guest_default_route(self):
        network = self.main.split('resource "libvirt_network" "management" {', 1)[1].split("\n}", 1)[0]
        self.assertIn('name      = "${var.cluster_name}-management"', network)
        self.assertIn('bridge    = { name = "pg-ha-mgmt" }', network)
        self.assertIn('forward   = { mode = "route" }', network)
        self.assertIn('address = local.management_gateway', network)
        self.assertIn('prefix = tonumber(split("/", var.management_subnet)[1])', network)
        self.assertNotRegex(network, r'(?i)\bdhcp\b')
        self.assertNotIn('management_gateway', self.outputs)
        self.assertIn('local.network_gateway[local.node_network[name]]', self.outputs)

    def test_management_macs_are_deterministic_and_unique_per_node(self):
        self.assertRegex(
            self.main,
            r'management_mac\s*=\s*\{\s*for name, node in local\.nodes\s*:\s*name\s*=>\s*format\("52:54:00:01:00:%02x",\s*node\.management_suffix\)\s*\}',
        )
        self.assertIn('local.management_mac[each.key]', self.main)
        self.assertIn('local.mac[each.key]', self.main)

    def test_guest_bootstrap_customizes_each_overlay_before_domain_creation(self):
        bootstrap = self.main.split('resource "terraform_data" "guest_bootstrap" {', 1)[1].split("\n}", 1)[0]
        domain = self.main.split('resource "libvirt_domain" "node" {', 1)[1].split("\n}", 1)[0]
        self.assertIn("for_each = local.nodes", bootstrap)
        self.assertIn("libvirt_volume.disk[each.key].path", bootstrap)
        self.assertNotIn("libvirt_volume.ubuntu_base", bootstrap.split('provisioner "local-exec"', 1)[1])
        self.assertIn("scripts/prepare_guest_image.py", bootstrap)
        for argument in (
            "--disk",
            "--management-ip",
            "--management-prefix",
            "--management-mac",
            "--management-interface",
            "--public-key",
        ):
            self.assertIn(argument, bootstrap)
        self.assertIn('local.management_ip[each.key]', bootstrap)
        self.assertIn('local.management_mac[each.key]', bootstrap)
        self.assertIn('"mgmt0"', bootstrap)
        self.assertIn('tostring(tonumber(split("/", var.management_subnet)[1]))', bootstrap)
        self.assertIn('depends_on = [terraform_data.guest_bootstrap]', domain)
        self.assertRegex(domain, r'(?s)lifecycle\s*\{.*replace_triggered_by\s*=\s*\[terraform_data\.guest_bootstrap\[each\.key\]\]')

    def test_guest_bootstrap_replacement_tracks_all_customization_inputs(self):
        bootstrap = self.main.split('resource "terraform_data" "guest_bootstrap" {', 1)[1].split("\n}", 1)[0]
        for expression in (
            r"base_image_identifier\s*=\s*var\.ubuntu_image",
            r"base_image_volume_id\s*=\s*libvirt_volume\.ubuntu_base\.id",
            r"management_ip\s*=\s*local\.management_ip\[each\.key\]",
            r"management_prefix\s*=\s*tonumber\(split\(\"/\",\s*var\.management_subnet\)\[1\]\)",
            r"management_mac\s*=\s*local\.management_mac\[each\.key\]",
            r"public_key_fingerprint\s*=\s*filesha256\(pathexpand\(var\.ssh_public_key_file\)\)",
            r'helper_digest\s*=\s*filesha256\("\$\{path\.module\}/\.\./scripts/prepare_guest_image\.py"\)',
        ):
            self.assertRegex(bootstrap, expression)

    def test_cloud_init_resource_cdrom_and_template_are_not_attached(self):
        for marker in (
            'resource "libvirt_cloudinit_disk"',
            "libvirt_cloudinit_disk.",
            "cloud-init.yaml.tftpl",
            'device = "cdrom"',
        ):
            self.assertNotIn(marker, self.main)

    def test_all_networks_use_host_routed_forwarding_and_guests_get_static_routes(self):
        for zone, subnet, number in (("zone-a", "zone_a_subnet", 3), ("zone-b", "zone_b_subnet", 4), ("zone-c", "zone_c_subnet", 5)):
            self.assertRegex(
                self.main,
                rf'{re.escape(zone)}\s*=\s*\{{\s*cidr\s*=\s*var\.{subnet},\s*id\s*=\s*{number},\s*forwarding\s*=\s*"route"\s*\}}',
            )
        self.assertRegex(self.main, r'client\s*=\s*\{\s*cidr\s*=\s*var\.client_subnet,\s*id\s*=\s*2,\s*forwarding\s*=\s*"route"\s*\}')
        self.assertRegex(self.main, r'forward\s*=\s*\{\s*mode\s*=\s*each\.value\.forwarding\s*\}')
        self.assertRegex(self.outputs, r'routes\s*=\s*concat\(\s*\[for cidr in local\.node_routes\[name\]')
        self.assertIn("via = local.network_gateway[local.node_network[name]]", self.outputs)
        self.assertIn('local.networks["client"].cidr', self.main)
        self.assertIn('zone != node.zone', self.main)

    def test_client_network_replacement_uses_a_new_name_before_detaching_old_network(self):
        network = self.main.split('resource "libvirt_network" "lab" {', 1)[1].split("\n}", 1)[0]
        self.assertIn('each.key == "client" ? "${var.cluster_name}-client-routed"', network)
        self.assertRegex(network, r'(?s)lifecycle\s*\{.*create_before_destroy\s*=\s*true')

    def test_guests_use_their_host_gateway_as_default_route_for_scoped_egress(self):
        self.assertRegex(
            self.outputs,
            r'to\s*=\s*"0\.0\.0\.0/0"\s*,\s*via\s*=\s*local\.network_gateway\[local\.node_network\[name\]\]',
        )

    def test_static_addresses_and_vip_match_the_requested_topology(self):
        self.assertIn('default     = "10.99.0.10"', self.variables)
        for node, suffix in (("pg1", 11), ("etcd1", 21), ("pg2", 12), ("etcd2", 22), ("pg3", 13), ("etcd3", 23)):
            self.assertRegex(self.main, rf'(?m)^\s*{node}\s*=\s*\{{[^\n]*host_suffix\s*=\s*{suffix}\b')
        for node, suffix in (("lb1", 11), ("lb2", 12)):
            self.assertRegex(self.main, rf'(?m)^\s*{node}\s*=\s*\{{[^\n]*client_suffix\s*=\s*{suffix}\b')

    def test_zone_bridges_are_stable_and_exported_for_firewall_input(self):
        for zone in ("zone-a", "zone-b", "zone-c", "client"):
            bridge = f"pg-ha-{zone}"
            self.assertRegex(self.main, rf'(?m)^\s*"?{re.escape(zone)}"?\s*=\s*"{re.escape(bridge)}"')
        self.assertRegex(self.main, r'bridge\s*=\s*\{\s*name\s*=\s*local\.network_bridges\[each\.key\]\s*\}')
        self.assertIn("bridge = local.network_bridges[zone]", self.outputs)
        self.assertIn('output "zone_firewall_config"', self.outputs)
        self.assertIn("zones =", self.outputs)
        self.assertIn('client = {', self.outputs)

    def test_outputs_match_task1_inventory_contract(self):
        for key in (
            "ansible_host",
            "ansible_user",
            "ansible_ssh_private_key_file",
            "network_interface",
            "network_gateway",
            "network_prefix",
            "routes",
            "service_ip",
            "zone",
            "client_ip",
            "client_interface",
            "client_subnet",
            "zone_subnets",
            "vip_address",
            "vip_prefix",
            "cluster_name",
            "patroni_cluster_name",
            "ansible_python_interpreter",
        ):
            self.assertIn(key, self.outputs)
        for group in ("database", "etcd", "load_balancers"):
            self.assertRegex(self.outputs, rf"\n\s*{group}\s*=")
        self.assertIn('output "ansible_inventory"', self.outputs)

    def test_topology_guards_are_declared(self):
        self.assertIn("lifecycle", self.main)
        self.assertIn("precondition", self.main)
        self.assertIn("overlap", self.main.lower())
        self.assertIn("management_subnet", self.main)
        self.assertIn("vip_address must be inside client_subnet", self.main)


@unittest.skipUnless(TERRAFORM, "Terraform CLI is required for libvirt validation")
class TerraformLibvirtCommandTests(unittest.TestCase):
    def run_terraform(self, *arguments):
        environment = os.environ.copy()
        environment["TF_INPUT"] = "0"
        return subprocess.run(
            [TERRAFORM, f"-chdir={ROOT}", *arguments],
            cwd=PROJECT,
            env=environment,
            text=True,
            capture_output=True,
            check=False,
        )

    def test_format_is_canonical(self):
        result = self.run_terraform("fmt", "-check", "-recursive")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_root_validates_without_libvirt_daemon(self):
        result = self.run_terraform("validate")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_management_subnet_overlap_is_rejected_by_topology_guard(self):
        result = self.run_terraform(
            "plan",
            "-lock=false",
            "-refresh=false",
            "-target=terraform_data.topology_guard",
            "-var",
            "management_subnet=10.99.0.0/24",
        )
        output = result.stdout + result.stderr
        self.assertNotEqual(result.returncode, 0, output)
        self.assertIn("Lab network CIDRs must not overlap", output)
        self.assertIn("management", output)
        self.assertIn("client", output)


if __name__ == "__main__":
    unittest.main()
