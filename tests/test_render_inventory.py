import unittest

from scripts.render_inventory import render_inventory


def terraform_output():
    hosts = {
        "database": {
            "pg1": {"ansible_host": "10.97.0.11", "service_ip": "10.10.1.11", "zone": "zone-a"},
            "pg2": {"ansible_host": "10.97.0.12", "service_ip": "10.10.2.12", "zone": "zone-b"},
            "pg3": {"ansible_host": "10.97.0.13", "service_ip": "10.10.3.13", "zone": "zone-c"},
        },
        "etcd": {
            "etcd1": {"ansible_host": "10.97.0.21", "service_ip": "10.10.1.21", "zone": "zone-a"},
            "etcd2": {"ansible_host": "10.97.0.22", "service_ip": "10.10.2.22", "zone": "zone-b"},
            "etcd3": {"ansible_host": "10.97.0.23", "service_ip": "10.10.3.23", "zone": "zone-c"},
        },
        "load_balancers": {
            "lb1": {"ansible_host": "10.97.0.31", "service_ip": "10.10.1.31", "zone": "zone-a", "client_ip": "10.20.0.41", "client_interface": "eth1"},
            "lb2": {"ansible_host": "10.97.0.32", "service_ip": "10.10.2.32", "zone": "zone-b", "client_ip": "10.20.0.42", "client_interface": "eth1"},
        },
    }
    inventory = {
        "all": {
            "vars": {
                "management_subnet": "10.97.0.0/24",
                "client_subnet": "10.20.0.0/24",
                "zone_subnets": {
                    "zone-a": "10.10.1.0/24",
                    "zone-b": "10.10.2.0/24",
                    "zone-c": "10.10.3.0/24",
                },
                "vip_address": "10.20.0.250",
                "vip_prefix": 24,
                "cluster_name": "pg-ha",
            },
            "children": {},
        }
    }
    for group, members in hosts.items():
        inventory["all"]["children"][group] = {
            "hosts": {
                name: {**address, "ansible_user": "ubuntu", "ansible_ssh_private_key_file": "/home/test/.ssh/id_ed25519"}
                for name, address in members.items()
            }
        }
    return {"ansible_inventory": {"value": inventory}}


class RenderInventoryTests(unittest.TestCase):
    def test_accepts_the_eight_node_topology_and_preserves_host_data(self):
        actual = render_inventory(terraform_output())
        self.assertEqual(set(actual["all"]["children"]), {"database", "etcd", "load_balancers"})
        self.assertEqual(sum(len(group["hosts"]) for group in actual["all"]["children"].values()), 8)
        self.assertEqual(actual["all"]["children"]["database"]["hosts"]["pg1"]["ansible_host"], "10.97.0.11")
        self.assertEqual(actual["all"]["children"]["load_balancers"]["hosts"]["lb1"]["client_ip"], "10.20.0.41")

    def test_rejects_a_topology_with_the_wrong_member_count(self):
        output = terraform_output()
        del output["ansible_inventory"]["value"]["all"]["children"]["etcd"]["hosts"]["etcd3"]
        with self.assertRaisesRegex(ValueError, "etcd must contain 3 hosts"):
            render_inventory(output)

    def test_rejects_invalid_or_duplicate_addresses(self):
        output = terraform_output()
        output["ansible_inventory"]["value"]["all"]["children"]["database"]["hosts"]["pg1"]["ansible_host"] = "not-an-ip"
        with self.assertRaisesRegex(ValueError, "pg1 has invalid ansible_host"):
            render_inventory(output)

        output = terraform_output()
        output["ansible_inventory"]["value"]["all"]["children"]["database"]["hosts"]["pg1"]["ansible_host"] = "10.97.0.21"
        with self.assertRaisesRegex(ValueError, "duplicate address"):
            render_inventory(output)

        output = terraform_output()
        output["ansible_inventory"]["value"]["all"]["children"]["load_balancers"]["hosts"]["lb1"]["client_ip"] = "10.20.0.42"
        with self.assertRaisesRegex(ValueError, "duplicate address"):
            render_inventory(output)

    def test_rejects_missing_or_invalid_service_and_zone_data(self):
        output = terraform_output()
        output["ansible_inventory"]["value"]["all"]["children"]["database"]["hosts"]["pg1"]["service_ip"] = None
        with self.assertRaisesRegex(ValueError, "pg1 is missing service_ip"):
            render_inventory(output)

        output = terraform_output()
        output["ansible_inventory"]["value"]["all"]["children"]["database"]["hosts"]["pg1"]["zone"] = "zone-x"
        with self.assertRaisesRegex(ValueError, "pg1 has invalid zone"):
            render_inventory(output)

    def test_rejects_service_and_client_ips_outside_assigned_subnets(self):
        output = terraform_output()
        output["ansible_inventory"]["value"]["all"]["children"]["database"]["hosts"]["pg1"]["service_ip"] = "10.10.2.10"
        with self.assertRaisesRegex(ValueError, "pg1 service_ip is outside zone subnet"):
            render_inventory(output)

        output = terraform_output()
        output["ansible_inventory"]["value"]["all"]["children"]["load_balancers"]["hosts"]["lb1"]["client_ip"] = "10.20.1.1"
        with self.assertRaisesRegex(ValueError, "lb1 client_ip is outside client_subnet"):
            render_inventory(output)

    def test_rejects_vip_outside_client_subnet_or_overlapping_a_guest_address(self):
        output = terraform_output()
        output["ansible_inventory"]["value"]["all"]["vars"]["vip_address"] = "10.21.0.1"
        with self.assertRaisesRegex(ValueError, "VIP must be inside client_subnet"):
            render_inventory(output)

        output = terraform_output()
        output["ansible_inventory"]["value"]["all"]["vars"]["vip_address"] = "10.20.0.41"
        with self.assertRaisesRegex(ValueError, "VIP overlaps an instance address"):
            render_inventory(output)

    def test_rejects_missing_or_blank_load_balancer_client_fields(self):
        output = terraform_output()
        output["ansible_inventory"]["value"]["all"]["children"]["load_balancers"]["hosts"]["lb1"]["client_interface"] = ""
        with self.assertRaisesRegex(ValueError, "lb1 is missing client_interface"):
            render_inventory(output)

        output = terraform_output()
        del output["ansible_inventory"]["value"]["all"]["children"]["load_balancers"]["hosts"]["lb2"]["client_ip"]
        with self.assertRaisesRegex(ValueError, "lb2 is missing client_ip"):
            render_inventory(output)

    def test_rejects_missing_required_host_fields(self):
        for key, message in (
            ("ansible_host", "pg1 is missing ansible_host"),
            ("service_ip", "pg1 is missing service_ip"),
            ("ansible_user", "pg1 is missing ansible_user"),
            ("ansible_ssh_private_key_file", "pg1 is missing ansible_ssh_private_key_file"),
        ):
            with self.subTest(key=key):
                output = terraform_output()
                del output["ansible_inventory"]["value"]["all"]["children"]["database"]["hosts"]["pg1"][key]
                with self.assertRaisesRegex(ValueError, message):
                    render_inventory(output)

        output = terraform_output()
        del output["ansible_inventory"]["value"]["all"]["children"]["database"]["hosts"]["pg1"]["zone"]
        with self.assertRaisesRegex(ValueError, "pg1 has invalid zone"):
            render_inventory(output)

    def test_rejects_ipv6_management_or_service_addresses(self):
        output = terraform_output()
        output["ansible_inventory"]["value"]["all"]["children"]["database"]["hosts"]["pg1"]["ansible_host"] = "2001:db8::1"
        with self.assertRaisesRegex(ValueError, "pg1 has invalid ansible_host"):
            render_inventory(output)

        output = terraform_output()
        output["ansible_inventory"]["value"]["all"]["children"]["etcd"]["hosts"]["etcd2"]["service_ip"] = "2001:db8::2"
        with self.assertRaisesRegex(ValueError, "etcd2 has invalid service_ip"):
            render_inventory(output)

    def test_rejects_management_address_outside_management_subnet(self):
        output = terraform_output()
        output["ansible_inventory"]["value"]["all"]["children"]["etcd"]["hosts"]["etcd1"]["ansible_host"] = "10.98.0.21"
        with self.assertRaisesRegex(ValueError, "etcd1 ansible_host is outside management_subnet"):
            render_inventory(output)

    def test_rejects_duplicate_service_and_client_addresses(self):
        output = terraform_output()
        output["ansible_inventory"]["value"]["all"]["children"]["etcd"]["hosts"]["etcd1"]["service_ip"] = "10.10.1.11"
        with self.assertRaisesRegex(ValueError, "duplicate address"):
            render_inventory(output)

        output = terraform_output()
        output["ansible_inventory"]["value"]["all"]["children"]["load_balancers"]["hosts"]["lb2"]["client_ip"] = "10.20.0.41"
        with self.assertRaisesRegex(ValueError, "duplicate address"):
            render_inventory(output)

    def test_rejects_overlapping_subnets(self):
        output = terraform_output()
        output["ansible_inventory"]["value"]["all"]["vars"]["zone_subnets"]["zone-b"] = "10.10.1.128/25"
        with self.assertRaisesRegex(ValueError, "zone-a overlaps zone-b"):
            render_inventory(output)

        output = terraform_output()
        output["ansible_inventory"]["value"]["all"]["vars"]["zone_subnets"]["zone-a"] = "10.97.0.0/25"
        with self.assertRaisesRegex(ValueError, "management_subnet overlaps zone-a"):
            render_inventory(output)

        output = terraform_output()
        output["ansible_inventory"]["value"]["all"]["vars"]["client_subnet"] = "10.97.0.0/25"
        with self.assertRaisesRegex(ValueError, "management_subnet overlaps client_subnet"):
            render_inventory(output)

    def test_rejects_zone_subnet_keys_other_than_zone_a_b_c(self):
        output = terraform_output()
        output["ansible_inventory"]["value"]["all"]["vars"]["zone_subnets"]["zone-d"] = "10.10.4.0/24"
        with self.assertRaisesRegex(ValueError, "zone_subnets must define exactly zone-a, zone-b, zone-c"):
            render_inventory(output)

        output = terraform_output()
        del output["ansible_inventory"]["value"]["all"]["vars"]["zone_subnets"]["zone-c"]
        with self.assertRaisesRegex(ValueError, "zone_subnets must define exactly zone-a, zone-b, zone-c"):
            render_inventory(output)

    def test_rejects_vip_prefix_outside_ipv4_range_or_non_integer(self):
        for value in (0, 33, "24x", True, 24.5):
            with self.subTest(vip_prefix=value):
                output = terraform_output()
                output["ansible_inventory"]["value"]["all"]["vars"]["vip_prefix"] = value
                with self.assertRaisesRegex(ValueError, "vip_prefix must be an integer from 1 to 32"):
                    render_inventory(output)

    def test_rejects_unhashable_zone_value_with_clean_error(self):
        output = terraform_output()
        output["ansible_inventory"]["value"]["all"]["children"]["database"]["hosts"]["pg1"]["zone"] = []
        with self.assertRaisesRegex(ValueError, "pg1 has invalid zone"):
            render_inventory(output)

    def test_rejects_non_dict_group_container_with_clean_error(self):
        output = terraform_output()
        output["ansible_inventory"]["value"]["all"]["children"]["etcd"] = ["etcd1", "etcd2", "etcd3"]
        with self.assertRaisesRegex(ValueError, "etcd must contain 3 hosts"):
            render_inventory(output)

    def test_rejects_malformed_zone_subnets_and_cluster_name(self):
        output = terraform_output()
        output["ansible_inventory"]["value"]["all"]["vars"]["zone_subnets"]["zone-a"] = "not-a-cidr"
        with self.assertRaisesRegex(ValueError, "inventory must define"):
            render_inventory(output)

        output = terraform_output()
        output["ansible_inventory"]["value"]["all"]["vars"]["zone_subnets"] = ["10.10.1.0/24"]
        with self.assertRaisesRegex(ValueError, "inventory must define"):
            render_inventory(output)

        output = terraform_output()
        del output["ansible_inventory"]["value"]["all"]["vars"]["cluster_name"]
        with self.assertRaisesRegex(ValueError, "inventory must define"):
            render_inventory(output)

        output = terraform_output()
        output["ansible_inventory"]["value"]["all"]["vars"]["cluster_name"] = " "
        with self.assertRaisesRegex(ValueError, "cluster_name is required"):
            render_inventory(output)


if __name__ == "__main__":
    unittest.main()
