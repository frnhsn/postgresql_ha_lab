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
    "management_subnet": "10.98.0.0/24",
    "client_subnet": "10.99.0.0/24",
    "zone_a_subnet": "10.101.0.0/24",
    "zone_b_subnet": "10.102.0.0/24",
    "zone_c_subnet": "10.103.0.0/24",
}
NODES = {
    "pg1": "zone-a",
    "etcd1": "zone-a",
    "lb1": "zone-a",
    "pg2": "zone-b",
    "etcd2": "zone-b",
    "lb2": "zone-b",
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
        self.assertIn('version = "0.9.1"', self.versions)
        self.assertNotIn("multipass", (self.versions + self.main + self.outputs).lower())
        for name in ("main.tf", "outputs.tf", "variables.tf", "providers.tf", "versions.tf"):
            self.assertNotIn("terraform.tfstate", read(name))

    def test_declares_eight_domains_and_five_networks(self):
        self.assertEqual(self.main.count('resource "libvirt_domain" "node"'), 1)
        self.assertEqual(self.main.count('resource "libvirt_network" "lab"'), 1)
        for name, zone in NODES.items():
            self.assertRegex(self.main, rf'\n\s*{name}\s*=\s*\{{[^\n]*zone\s*=\s*"{zone}"')
        for network in ("management", "client", "zone-a", "zone-b", "zone-c"):
            self.assertRegex(self.main, rf'\n\s*{re.escape(network)}\s*=\s*\{{\s*cidr')

    def test_budget_and_disk_sizing(self):
        self.assertRegex(self.main, r"cpus\s*=\s*1\b")
        self.assertIn("vcpu     = each.value.cpus", self.main)
        self.assertIn("memory   = each.value.memory * 1024", self.main)
        self.assertIn("capacity = 10 * 1024 * 1024 * 1024", self.main)
        self.assertIn("total_vcpus", self.main)
        self.assertIn("total_memory_mib", self.main)
        self.assertIn("<= 8", self.main)
        self.assertIn("<= 7936", self.main)

    def test_default_cidrs_are_configurable_variables(self):
        for name, cidr in DEFAULT_CIDRS.items():
            self.assertRegex(self.variables, rf'variable "{name}"[^}}]*default\s*=\s*"{re.escape(cidr)}"')

    def test_pinned_ubuntu_image(self):
        self.assertIn(
            "https://cloud-images.ubuntu.com/releases/noble/release-20261017/ubuntu-24.04-server-cloudimg-amd64.img",
            self.variables,
        )

    def test_no_hardcoded_guest_or_gateway_addresses(self):
        for name, source in (("main.tf", self.main), ("outputs.tf", self.outputs), ("cloud-init.yaml.tftpl", self.cloud_init)):
            self.assertIsNone(re.search(r'"10\.(98|99|101|102|103)\.', source), name)

    def test_interfaces_do_not_pin_host_tap_names(self):
        self.assertNotRegex(self.main, r"target\s*=\s*\{\s*dev\s*=\s*\"(mgmt0|service0|client0)\"")

    def test_cloud_init_names_interfaces_by_mac_and_drops_absent_client_nic(self):
        self.assertIn("set-name", self.main)
        self.assertIn("macaddress", self.main)
        for name in ("mgmt0", "service0", "client0"):
            self.assertIn(name, self.main)
        self.assertNotRegex(self.main, r"client0\s*=\s*each\.value\.client\s*\?[^\n]*:\s*null")
        self.assertIn("merge(", self.main)

    def test_zone_networks_route_and_service_nics_route_to_other_zones(self):
        for zone, subnet, number in (("zone-a", "zone_a_subnet", 3), ("zone-b", "zone_b_subnet", 4), ("zone-c", "zone_c_subnet", 5)):
            self.assertRegex(
                self.main,
                rf'{re.escape(zone)}\s*=\s*\{{\s*cidr\s*=\s*var\.{subnet},\s*id\s*=\s*{number},\s*forwarding\s*=\s*"route"\s*\}}',
            )
        self.assertRegex(self.main, r'forward\s*=\s*each\.value\.forwarding\s*==\s*"none"\s*\?\s*null\s*:\s*\{\s*mode\s*=\s*each\.value\.forwarding\s*\}')
        service_nic = self.main.split("service0 = {", 1)[1].split("\n      }", 1)[0]
        self.assertIn("routes", service_nic)
        self.assertIn('to  = network.cidr', service_nic)
        self.assertIn('via = local.network_gateway[each.value.zone]', service_nic)
        self.assertIn('zone != each.value.zone', service_nic)
        self.assertIn('startswith(zone, "zone-")', service_nic)

    def test_management_default_route_uses_management_gateway(self):
        management_nic = self.main.split("mgmt0 = {", 1)[1].split("\n      }", 1)[0]
        self.assertIn('to = "default"', management_nic)
        self.assertIn('via = local.network_gateway["management"]', management_nic)

    def test_client_network_has_no_forwarding(self):
        self.assertRegex(
            self.main,
            r'client\s*=\s*\{\s*cidr\s*=\s*var\.client_subnet,\s*id\s*=\s*2,\s*forwarding\s*=\s*"none"\s*\}',
        )
        self.assertRegex(
            self.main,
            r'forward\s*=\s*each\.value\.forwarding\s*==\s*"none"\s*\?\s*null\s*:',
        )

    def test_zone_bridges_are_stable_and_exported_for_firewall_input(self):
        for zone in ("zone-a", "zone-b", "zone-c"):
            bridge = f"pg-ha-{zone}"
            self.assertIn(f'"{zone}" = "{bridge}"', self.main)
        self.assertRegex(self.main, r'bridge\s*=\s*contains\(keys\(local\.zone_bridges\), each\.key\)')
        self.assertIn('bridge = bridge', self.outputs)
        self.assertIn('output "zone_firewall_config"', self.outputs)
        self.assertIn("zones =", self.outputs)

    def test_outputs_match_task1_inventory_contract(self):
        for key in (
            "ansible_host",
            "ansible_user",
            "ansible_ssh_private_key_file",
            "service_ip",
            "zone",
            "client_ip",
            "client_interface",
            "management_subnet",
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


if __name__ == "__main__":
    unittest.main()
