import json
from pathlib import Path
import unittest

from jinja2 import Environment, StrictUndefined
import yaml


PROJECT = Path(__file__).resolve().parents[1]
ANSIBLE = PROJECT / "ansible"


class AnsibleTemplateTests(unittest.TestCase):
    def setUp(self):
        self.hosts = {
            "pg1": {
                "ansible_host": "10.98.0.11",
                "service_ip": "198.51.100.11",
                "client_ip": "203.0.113.11",
                "client_interface": "client0",
            },
            "pg2": {
                "ansible_host": "10.98.0.12",
                "service_ip": "198.51.100.12",
                "client_ip": "203.0.113.12",
                "client_interface": "client0",
            },
            "pg3": {
                "ansible_host": "10.98.0.13",
                "service_ip": "198.51.100.13",
                "client_ip": "203.0.113.13",
                "client_interface": "client0",
            },
            "etcd1": {
                "ansible_host": "10.98.0.21",
                "service_ip": "198.51.100.21",
                "client_ip": "203.0.113.21",
                "client_interface": "client0",
            },
            "etcd2": {
                "ansible_host": "10.98.0.22",
                "service_ip": "198.51.100.22",
                "client_ip": "203.0.113.22",
                "client_interface": "client0",
            },
            "etcd3": {
                "ansible_host": "10.98.0.23",
                "service_ip": "198.51.100.23",
                "client_ip": "203.0.113.23",
                "client_interface": "client0",
            },
            "lb1": {
                "ansible_host": "10.98.0.31",
                "service_ip": "198.51.100.31",
                "client_ip": "203.0.113.11",
                "client_interface": "client0",
            },
            "lb2": {
                "ansible_host": "10.98.0.32",
                "service_ip": "198.51.100.32",
                "client_ip": "203.0.113.12",
                "client_interface": "client0",
            },
        }
        self.groups = {
            "database": ["pg1", "pg2", "pg3"],
            "etcd": ["etcd1", "etcd2", "etcd3"],
            "load_balancers": ["lb1", "lb2"],
        }
        self.zone_subnets = {
            "zone-a": "10.10.1.0/24",
            "zone-b": "10.10.2.0/24",
            "zone-c": "10.10.3.0/24",
        }
        for name, host in self.hosts.items():
            host["network_ip"] = host["client_ip"] if name.startswith("lb") else host["service_ip"]
            host["network_mac"] = f"52:54:00:{2 if name.startswith('lb') else 3:02x}:{int(name[-1]):02x}:01"
            if name.startswith("lb"):
                gateway = "203.0.113.1"
                interface = "client0"
                host["network_subnet"] = "203.0.113.0/24"
                destinations = list(self.zone_subnets.values())
            else:
                zone = "zone-a" if name.endswith("1") else "zone-b" if name.endswith("2") else "zone-c"
                gateway = "198.51.100.1"
                interface = "service0"
                host["network_subnet"] = "198.51.100.0/24"
                destinations = [
                    subnet for other_zone, subnet in self.zone_subnets.items()
                    if other_zone != zone
                ] + ["203.0.113.0/24"]
                host["zone"] = zone
            host["network_interface"] = interface
            host["network_gateway"] = gateway
            host["network_prefix"] = 24
            host["routes"] = [
                {"to": destination, "via": gateway} for destination in destinations
            ] + [{"to": "0.0.0.0/0", "via": gateway}]
        self.context = {
            **self.hosts["pg1"],
            "inventory_hostname": "etcd1",
            "hostvars": self.hosts,
            "groups": self.groups,
            "zone_subnets": self.zone_subnets,
            "lab_subnet": "192.0.2.0/24",
            "ansible_default_ipv4": {"interface": "mgmt0"},
            "etcd_data_dir": "/var/lib/etcd/default",
            "etcd_client_port": 2379,
            "etcd_peer_port": 2380,
            "patroni_cluster_name": "pg-ha",
            "patroni_rest_port": 8008,
            "patroni_rest_user": "patroni_api",
            "vault_patroni_rest_password": "render-test-rest-secret",
            "patroni_ttl": 30,
            "patroni_loop_wait": 10,
            "patroni_retry_timeout": 10,
            "patroni_maximum_lag_on_failover": 1048576,
            "patroni_replication_user": "replicator",
            "vault_postgres_replication_password": "render-test-replication-secret",
            "postgres_port": 5432,
            "postgres_data_dir": "/var/lib/postgresql/16/patroni",
            "postgres_bin_dir": "/usr/lib/postgresql/16/bin",
            "patroni_superuser": "postgres",
            "vault_postgres_superuser_password": "render-test-superuser-secret",
            "haproxy_frontend_port": 5432,
            "vip_address": "203.0.113.10",
            "vip_prefix": 24,
        }
        self.env = Environment(undefined=StrictUndefined)
        self.env.filters["to_json"] = json.dumps

    def render(self, relative_path, **overrides):
        template = self.env.from_string((ANSIBLE / relative_path).read_text())
        return template.render(**(self.context | overrides))

    def test_etcd_listeners_and_cluster_urls_use_service_ips(self):
        rendered = self.render(
            "roles/etcd/templates/etcd.yml.j2",
            inventory_hostname="etcd1",
            **self.hosts["etcd1"],
        )

        self.assertIn("http://198.51.100.21:2379", rendered)
        self.assertIn("http://198.51.100.21:2380", rendered)
        self.assertIn("enable-grpc-gateway: true", rendered)
        self.assertIn("etcd1=http://198.51.100.21:2380", rendered)
        self.assertIn("etcd2=http://198.51.100.22:2380", rendered)
        self.assertIn("etcd3=http://198.51.100.23:2380", rendered)
        self.assertNotIn("10.98.0.", rendered)
        self.assertNotIn("192.0.2.", rendered)
        self.assertNotIn("203.0.113.", rendered)

    def test_etcd_config_directory_exists_before_template_is_installed(self):
        tasks = yaml.safe_load((ANSIBLE / "roles/etcd/tasks/main.yml").read_text())
        directory_task = next(
            (
                index
                for index, task in enumerate(tasks)
                if task.get("ansible.builtin.file", {}).get("path") == "/etc/etcd"
            ),
            None,
        )
        self.assertIsNotNone(directory_task, "the etcd config directory must be created")
        template_task = next(
            index
            for index, task in enumerate(tasks)
            if task.get("ansible.builtin.template", {}).get("dest")
            == "/etc/etcd/etcd.yml"
        )

        self.assertLess(directory_task, template_task)
        self.assertEqual(tasks[directory_task]["ansible.builtin.file"]["state"], "directory")
        self.assertEqual(tasks[directory_task]["ansible.builtin.file"]["owner"], "root")
        self.assertEqual(tasks[directory_task]["ansible.builtin.file"]["group"], "etcd")
        self.assertEqual(tasks[directory_task]["ansible.builtin.file"]["mode"], "0750")

    def test_patroni_listeners_advertise_service_ip_and_use_zone_subnets(self):
        rendered = self.render(
            "roles/postgresql_patroni/templates/patroni.yml.j2",
            inventory_hostname="pg1",
            **self.hosts["pg1"],
        )

        self.assertIn('listen: "198.51.100.11:8008"', rendered)
        self.assertIn('connect_address: "198.51.100.11:8008"', rendered)
        self.assertIn('listen: "198.51.100.11:5432"', rendered)
        self.assertIn('connect_address: "198.51.100.11:5432"', rendered)
        self.assertNotIn("10.98.0.", rendered)
        self.assertIn('"198.51.100.21:2379"', rendered)
        self.assertIn('"198.51.100.22:2379"', rendered)
        self.assertIn('"198.51.100.23:2379"', rendered)
        for subnet in self.zone_subnets.values():
            self.assertIn(f'host all all {subnet} scram-sha-256', rendered)
            self.assertIn(f'host replication replicator {subnet} scram-sha-256', rendered)
        self.assertNotIn("192.0.2.", rendered)
        self.assertNotIn("203.0.113.", rendered)

    def test_haproxy_backends_and_health_checks_use_service_ips(self):
        rendered = self.render("roles/load_balancer/templates/haproxy.cfg.j2")

        self.assertIn("server pg1 198.51.100.11:5432 check port 8008", rendered)
        self.assertIn("server pg2 198.51.100.12:5432 check port 8008", rendered)
        self.assertIn("server pg3 198.51.100.13:5432 check port 8008", rendered)
        self.assertNotIn("10.98.0.", rendered)
        self.assertNotIn("192.0.2.", rendered)
        self.assertNotIn("203.0.113.", rendered)

    def test_keepalived_uses_multicast_vrrp_on_the_only_nic_and_client_vip(self):
        rendered = self.render(
            "roles/load_balancer/templates/keepalived.conf.j2",
            inventory_hostname="lb1",
            **self.hosts["lb1"],
        )

        self.assertIn("interface client0", rendered)
        self.assertIn("vrrp_version 2", rendered)
        self.assertIn("virtual_router_id 51", rendered)
        self.assertIn("advert_int 1", rendered)
        self.assertIn("203.0.113.10/24 dev client0", rendered)
        self.assertNotIn("unicast_src_ip", rendered)
        self.assertNotIn("unicast_peer", rendered)
        self.assertNotIn("192.0.2.", rendered)
        self.assertNotIn("198.51.100.", rendered)

    def test_verification_uses_service_endpoints_and_keeps_client_vip(self):
        verify = (ANSIBLE / "playbooks" / "verify.yml").read_text()

        self.assertIn("'service_ip'", verify)
        self.assertIn("hostvars[item].service_ip", verify)
        self.assertIn("host: \"{{ vip_address }}\"", verify)
        self.assertIn("--host={{ vip_address }}", verify)
        self.assertNotIn("delegate_to:", verify)
        self.assertNotIn("ansible_host", verify)

    def test_shared_vars_map_the_inventory_cluster_name(self):
        shared_vars = (ANSIBLE / "group_vars" / "all.yml").read_text()

        self.assertIn("patroni_cluster_name:", shared_vars)
        self.assertIn("{{ cluster_name }}", shared_vars)

    def test_playbooks_load_shared_vars_and_load_vault_vars_at_runtime(self):
        for playbook_name in ("site.yml", "verify.yml"):
            plays = yaml.safe_load((ANSIBLE / "playbooks" / playbook_name).read_text())
            with self.subTest(playbook=playbook_name):
                self.assertTrue(plays)
                for play in plays:
                    if play.get("hosts") != "localhost":
                        self.assertEqual(play.get("vars_files"), ["../group_vars/all.yml"])

        site_plays = yaml.safe_load((ANSIBLE / "playbooks" / "site.yml").read_text())
        vault_loaders = [
            task
            for play in site_plays
            for task in play.get("pre_tasks", [])
            if task.get("ansible.builtin.include_vars", {}).get("file") == "../group_vars/all/vault.yml"
        ]
        self.assertEqual(len(vault_loaders), 2)
        self.assertTrue(all(task.get("no_log") is True for task in vault_loaders))

    def test_cloud_init_only_bootstraps_ssh_and_ansible_installs_guest_agent(self):
        cloud_init = yaml.safe_load((PROJECT / "terraform/cloud-init.yaml.tftpl").read_text())
        self.assertNotIn("package_update", cloud_init)
        self.assertNotIn("packages", cloud_init)
        self.assertNotIn("runcmd", cloud_init)
        self.assertTrue(cloud_init["users"][0]["ssh_authorized_keys"])

        common_tasks = yaml.safe_load((ANSIBLE / "roles/common/tasks/main.yml").read_text())
        package_task = next(task for task in common_tasks if "ansible.builtin.apt" in task)
        self.assertIn("qemu-guest-agent", package_task["ansible.builtin.apt"]["name"])
        agent_task = next(
            task for task in common_tasks
            if task.get("ansible.builtin.systemd", {}).get("name") == "qemu-guest-agent"
        )
        self.assertTrue(agent_task["ansible.builtin.systemd"]["enabled"])
        self.assertEqual(agent_task["ansible.builtin.systemd"]["state"], "started")

    def test_common_role_sets_guest_hostname_from_inventory_name(self):
        common_tasks = yaml.safe_load((ANSIBLE / "roles/common/tasks/main.yml").read_text())
        hostname_tasks = [
            task for task in common_tasks if "ansible.builtin.hostname" in task
        ]
        self.assertEqual(len(hostname_tasks), 1)
        self.assertEqual(
            hostname_tasks[0]["ansible.builtin.hostname"]["name"],
            "{{ inventory_hostname }}",
        )

    def test_site_enables_host_routing_before_guest_configuration(self):
        plays = yaml.safe_load((ANSIBLE / "playbooks/site.yml").read_text())
        host_play_indexes = [index for index, play in enumerate(plays) if play.get("hosts") == "localhost"]
        self.assertEqual(len(host_play_indexes), 1)
        host_index = host_play_indexes[0]
        self.assertGreater(host_index, 0, "credential validation must precede host changes")
        self.assertIn("host_router", plays[host_index]["roles"])
        self.assertLess(host_index, next(index for index, play in enumerate(plays) if play.get("hosts") == "all"))
        network_index = next(
            index for index, play in enumerate(plays)
            if "guest_network" in play.get("roles", [])
        )
        common_index = next(
            index for index, play in enumerate(plays)
            if "common" in play.get("roles", [])
        )
        self.assertLess(host_index, network_index)
        self.assertLess(network_index, common_index)

    def test_guest_netplan_uses_the_surviving_interface_static_ip_and_routes(self):
        backend = self.render(
            "roles/guest_network/templates/netplan.yaml.j2",
            inventory_hostname="pg1",
            **self.hosts["pg1"],
        )
        self.assertIn("service0:", backend)
        self.assertIn("52:54:00:03:01:01", backend)
        self.assertIn("set-name: service0", backend)
        self.assertIn("198.51.100.11/24", backend)
        self.assertIn("10.10.2.0/24", backend)
        self.assertIn("10.10.3.0/24", backend)
        self.assertIn("203.0.113.0/24", backend)
        self.assertIn("0.0.0.0/0", backend)
        self.assertNotIn("10.98.0.11", backend)
        backend_document = yaml.safe_load(backend)
        self.assertEqual(set(backend_document["network"]["ethernets"]), {"service0"})
        backend_config = backend_document["network"]["ethernets"]["service0"]
        self.assertEqual(backend_config["match"], {"macaddress": "52:54:00:03:01:01"})
        self.assertEqual(backend_config["addresses"], ["198.51.100.11/24"])
        self.assertEqual(backend_config["routes"][-1], {"to": "0.0.0.0/0", "via": "198.51.100.1"})
        self.assertEqual(backend_config["nameservers"]["addresses"], ["198.51.100.1"])

        load_balancer = self.render(
            "roles/guest_network/templates/netplan.yaml.j2",
            inventory_hostname="lb1",
            **self.hosts["lb1"],
        )
        self.assertIn("client0:", load_balancer)
        self.assertIn("52:54:00:02:01:01", load_balancer)
        self.assertIn("203.0.113.11/24", load_balancer)
        for subnet in self.zone_subnets.values():
            self.assertIn(subnet, load_balancer)
        lb_document = yaml.safe_load(load_balancer)
        self.assertEqual(set(lb_document["network"]["ethernets"]), {"client0"})
        lb_config = lb_document["network"]["ethernets"]["client0"]
        self.assertEqual(lb_config["addresses"], ["203.0.113.11/24"])
        self.assertEqual(len(lb_config["routes"]), 4)
        self.assertEqual(lb_config["nameservers"]["addresses"], ["203.0.113.1"])

    def test_guest_network_role_preserves_management_netplan_file(self):
        tasks = yaml.safe_load((ANSIBLE / "roles/guest_network/tasks/main.yml").read_text())
        template_task = next(task for task in tasks if "ansible.builtin.template" in task)
        self.assertEqual(
            template_task["ansible.builtin.template"]["dest"],
            "/etc/netplan/60-pg-ha-workload.yaml",
        )
        self.assertNotEqual(template_task["ansible.builtin.template"]["dest"], "/etc/netplan/50-cloud-init.yaml")

    def test_site_converges_workload_network_one_guest_at_a_time(self):
        plays = yaml.safe_load((ANSIBLE / "playbooks/site.yml").read_text())
        network_play = next(play for play in plays if "guest_network" in play.get("roles", []))
        self.assertEqual(network_play["hosts"], "all")
        self.assertEqual(network_play["serial"], 1)

    def test_host_router_teardown_removes_only_its_owned_sysctl_dropin(self):
        playbook = ANSIBLE / "playbooks/host-network.yml"
        self.assertTrue(playbook.is_file())
        plays = yaml.safe_load(playbook.read_text())
        self.assertEqual(len(plays), 1)
        self.assertEqual(plays[0]["hosts"], "localhost")
        self.assertEqual(plays[0]["connection"], "local")
        self.assertIn("host_router", plays[0]["roles"])
        self.assertEqual(plays[0]["vars"]["lab_router_state"], "absent")


if __name__ == "__main__":
    unittest.main()
