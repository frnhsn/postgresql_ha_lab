import unittest

from scripts.render_inventory import render_inventory


def terraform_output():
    management_suffixes = {
        "pg1": 11, "pg2": 12, "pg3": 13,
        "etcd1": 21, "etcd2": 22, "etcd3": 23,
        "lb1": 31, "lb2": 32,
    }
    zone_subnets = {
        "zone-a": "10.101.0.0/24",
        "zone-b": "10.102.0.0/24",
        "zone-c": "10.103.0.0/24",
    }
    hosts = {"database": {}, "etcd": {}, "load_balancers": {}}
    for group, names in {
        "database": ("pg1", "pg2", "pg3"),
        "etcd": ("etcd1", "etcd2", "etcd3"),
        "load_balancers": ("lb1", "lb2"),
    }.items():
        for name in names:
            suffix = int(name[-1])
            is_lb = group == "load_balancers"
            zone = None if is_lb else ("zone-a", "zone-b", "zone-c")[suffix - 1]
            network_subnet = "10.99.0.0/24" if is_lb else zone_subnets[zone]
            gateway = "10.99.0.1" if is_lb else network_subnet.replace("0/24", "1")
            workload_suffix = (10 if group == "database" else 20) + suffix
            network_ip = f"10.99.0.{10 + suffix}" if is_lb else f"{network_subnet.rsplit('.', 1)[0]}.{workload_suffix}"
            routes = (
                list(zone_subnets.values()) if is_lb else
                [cidr for other_zone, cidr in zone_subnets.items() if other_zone != zone]
                + ["10.99.0.0/24"]
            )
            host = {
                "ansible_host": f"10.98.0.{management_suffixes[name]}",
                "network_ip": network_ip,
                "network_subnet": network_subnet,
                "network_interface": "client0" if is_lb else "service0",
                "network_mac": f"52:54:00:{2 if is_lb else 3:02x}:{management_suffixes[name]:02x}:01",
                "network_gateway": gateway,
                "network_prefix": 24,
                "routes": [{"to": cidr, "via": gateway} for cidr in routes]
                + [{"to": "0.0.0.0/0", "via": gateway}],
                "ansible_user": "ubuntu",
                "ansible_ssh_private_key_file": "/home/test/.ssh/id_ed25519",
            }
            if is_lb:
                host.update(client_ip=network_ip, client_interface="client0")
            else:
                host.update(service_ip=network_ip, zone=zone)
            hosts[group][name] = host

    inventory = {
        "all": {
            "vars": {
                "management_subnet": "10.98.0.0/24",
                "client_subnet": "10.99.0.0/24",
                "zone_subnets": zone_subnets,
                "vip_address": "10.99.0.10",
                "vip_prefix": 24,
                "cluster_name": "pg-ha",
            },
            "children": {
                group: {"hosts": group_hosts}
                for group, group_hosts in hosts.items()
            },
        }
    }
    return {"ansible_inventory": {"value": inventory}}


class RenderInventoryTests(unittest.TestCase):
    def hosts(self, output, group):
        return output["ansible_inventory"]["value"]["all"]["children"][group]["hosts"]

    def test_accepts_eight_expected_hosts_with_distinct_management_and_workload_addresses(self):
        actual = render_inventory(terraform_output())
        children = actual["all"]["children"]
        self.assertEqual(set(children), {"database", "etcd", "load_balancers"})
        self.assertEqual(set(children["database"]["hosts"]), {"pg1", "pg2", "pg3"})
        self.assertEqual(set(children["etcd"]["hosts"]), {"etcd1", "etcd2", "etcd3"})
        self.assertEqual(set(children["load_balancers"]["hosts"]), {"lb1", "lb2"})
        pg1 = children["database"]["hosts"]["pg1"]
        self.assertEqual(pg1["ansible_host"], "10.98.0.11")
        self.assertEqual(pg1["network_ip"], "10.101.0.11")
        self.assertEqual(pg1["network_interface"], "service0")
        self.assertEqual(pg1["network_mac"], "52:54:00:03:0b:01")
        self.assertEqual(actual["all"]["vars"]["management_subnet"], "10.98.0.0/24")

    def test_rejects_wrong_role_host_names(self):
        output = terraform_output()
        self.hosts(output, "database")["other"] = self.hosts(output, "database").pop("pg1")
        with self.assertRaisesRegex(ValueError, "database must contain exactly hosts: pg1, pg2, pg3"):
            render_inventory(output)

    def test_rejects_management_and_workload_ips_outside_their_subnets(self):
        output = terraform_output()
        self.hosts(output, "database")["pg1"]["ansible_host"] = "10.97.0.11"
        with self.assertRaisesRegex(ValueError, "pg1 ansible_host is outside management_subnet"):
            render_inventory(output)

        output = terraform_output()
        self.hosts(output, "database")["pg1"]["network_ip"] = "10.102.0.11"
        with self.assertRaisesRegex(ValueError, "pg1 network_ip is outside network_subnet"):
            render_inventory(output)

    def test_rejects_duplicate_addresses_across_management_and_workload_nics(self):
        output = terraform_output()
        self.hosts(output, "etcd")["etcd1"]["ansible_host"] = "10.98.0.11"
        with self.assertRaisesRegex(ValueError, "duplicate address"):
            render_inventory(output)

        output = terraform_output()
        self.hosts(output, "etcd")["etcd1"]["network_ip"] = "10.101.0.11"
        self.hosts(output, "etcd")["etcd1"]["service_ip"] = "10.101.0.11"
        with self.assertRaisesRegex(ValueError, "duplicate address"):
            render_inventory(output)

        output = terraform_output()
        output["ansible_inventory"]["value"]["all"]["vars"]["vip_address"] = "10.99.0.11"
        with self.assertRaisesRegex(ValueError, "VIP overlaps an instance address"):
            render_inventory(output)

    def test_rejects_missing_interface_mac_or_workload_address_fields(self):
        for key, message in (
            ("network_interface", "pg1 is missing network_interface"),
            ("network_mac", "pg1 is missing network_mac"),
            ("network_ip", "pg1 is missing network_ip"),
            ("network_subnet", "pg1 is missing network_subnet"),
        ):
            with self.subTest(key=key):
                output = terraform_output()
                del self.hosts(output, "database")["pg1"][key]
                with self.assertRaisesRegex(ValueError, message):
                    render_inventory(output)

        output = terraform_output()
        self.hosts(output, "load_balancers")["lb1"]["network_mac"] = "not-a-mac"
        with self.assertRaisesRegex(ValueError, "lb1 has invalid network_mac"):
            render_inventory(output)

    def test_rejects_workload_subnet_that_does_not_match_role_network(self):
        output = terraform_output()
        self.hosts(output, "database")["pg1"]["network_subnet"] = "10.102.0.0/24"
        with self.assertRaisesRegex(ValueError, "pg1 network_subnet must match zone-a subnet"):
            render_inventory(output)

    def test_rejects_invalid_management_subnet_and_overlapping_networks(self):
        output = terraform_output()
        output["ansible_inventory"]["value"]["all"]["vars"]["management_subnet"] = "not-a-cidr"
        with self.assertRaisesRegex(ValueError, "inventory must define"):
            render_inventory(output)

        output = terraform_output()
        output["ansible_inventory"]["value"]["all"]["vars"]["management_subnet"] = "10.101.0.0/24"
        with self.assertRaisesRegex(ValueError, "management_subnet overlaps zone-a"):
            render_inventory(output)

    def test_preserves_workload_routes_and_rejects_missing_or_wrong_routes(self):
        output = terraform_output()
        self.assertEqual(len(render_inventory(output)["all"]["children"]["database"]["hosts"]["pg1"]["routes"]), 4)

        output = terraform_output()
        self.hosts(output, "database")["pg1"]["routes"][0]["via"] = "10.102.0.1"
        with self.assertRaisesRegex(ValueError, "pg1 route gateway must match network_gateway"):
            render_inventory(output)

        output = terraform_output()
        self.hosts(output, "load_balancers")["lb1"]["routes"] = [
            {"to": "0.0.0.0/0", "via": "10.99.0.1"}
        ]
        with self.assertRaisesRegex(ValueError, "lb1 routes must include zone-a"):
            render_inventory(output)

    def test_rejects_invalid_or_duplicate_vip_and_missing_connection_data(self):
        output = terraform_output()
        output["ansible_inventory"]["value"]["all"]["vars"]["vip_address"] = "10.100.0.1"
        with self.assertRaisesRegex(ValueError, "VIP must be inside client_subnet"):
            render_inventory(output)

        for key in ("ansible_host", "ansible_user", "ansible_ssh_private_key_file"):
            with self.subTest(key=key):
                output = terraform_output()
                del self.hosts(output, "database")["pg1"][key]
                with self.assertRaisesRegex(ValueError, f"pg1 is missing {key}"):
                    render_inventory(output)


if __name__ == "__main__":
    unittest.main()
