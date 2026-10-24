import unittest

from scripts.render_inventory import render_inventory


def terraform_output():
    hosts = {
        "database": {
            f"pg{i}": f"10.97.0.{10 + i}"
            for i in range(1, 4)
        },
        "etcd": {
            f"etcd{i}": f"10.97.0.{20 + i}"
            for i in range(1, 4)
        },
        "load_balancers": {
            f"lb{i}": f"10.97.0.{30 + i}"
            for i in range(1, 3)
        },
    }
    inventory = {
        "all": {
            "vars": {
                "lab_subnet": "10.97.0.0/24",
                "vip_address": "10.97.0.250",
                "vip_prefix": 24,
            },
            "children": {},
        }
    }
    for group, members in hosts.items():
        inventory["all"]["children"][group] = {
            "hosts": {
                name: {
                    "ansible_host": address,
                    "ansible_user": "ubuntu",
                    "ansible_ssh_private_key_file": "/home/test/.ssh/id_ed25519",
                }
                for name, address in members.items()
            }
        }
    return {"ansible_inventory": {"value": inventory}}


class RenderInventoryTests(unittest.TestCase):
    def test_accepts_the_eight_node_topology_and_preserves_host_data(self):
        actual = render_inventory(terraform_output())

        self.assertEqual(
            set(actual["all"]["children"]),
            {"database", "etcd", "load_balancers"},
        )
        self.assertEqual(
            sum(
                len(group["hosts"])
                for group in actual["all"]["children"].values()
            ),
            8,
        )
        self.assertEqual(
            actual["all"]["children"]["database"]["hosts"]["pg1"]["ansible_host"],
            "10.97.0.11",
        )

    def test_rejects_a_topology_with_the_wrong_member_count(self):
        output = terraform_output()
        del output["ansible_inventory"]["value"]["all"]["children"]["etcd"]["hosts"]["etcd3"]

        with self.assertRaisesRegex(ValueError, "etcd must contain 3 hosts"):
            render_inventory(output)

    def test_rejects_invalid_or_duplicate_addresses(self):
        output = terraform_output()
        hosts = output["ansible_inventory"]["value"]["all"]["children"]
        hosts["database"]["hosts"]["pg1"]["ansible_host"] = "not-an-ip"

        with self.assertRaisesRegex(ValueError, "pg1 has invalid IPv4 address"):
            render_inventory(output)

        output = terraform_output()
        hosts = output["ansible_inventory"]["value"]["all"]["children"]
        hosts["database"]["hosts"]["pg1"]["ansible_host"] = "10.97.0.21"
        with self.assertRaisesRegex(ValueError, "duplicate address"):
            render_inventory(output)

    def test_rejects_vip_outside_the_lab_subnet_or_overlapping_a_vm(self):
        output = terraform_output()
        output["ansible_inventory"]["value"]["all"]["vars"]["vip_address"] = "10.97.1.250"
        with self.assertRaisesRegex(ValueError, "VIP must be inside lab_subnet"):
            render_inventory(output)

        output = terraform_output()
        output["ansible_inventory"]["value"]["all"]["vars"]["vip_address"] = "10.97.0.11"
        with self.assertRaisesRegex(ValueError, "VIP overlaps an instance address"):
            render_inventory(output)


if __name__ == "__main__":
    unittest.main()
