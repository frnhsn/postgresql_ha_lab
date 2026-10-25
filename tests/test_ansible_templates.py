import json
from pathlib import Path
import unittest

from jinja2 import Environment, StrictUndefined


PROJECT = Path(__file__).resolve().parents[1]
ANSIBLE = PROJECT / "ansible"


class AnsibleTemplateTests(unittest.TestCase):
    def setUp(self):
        self.hosts = {
            "pg1": {
                "ansible_host": "192.0.2.11",
                "service_ip": "198.51.100.11",
                "client_ip": "203.0.113.11",
                "client_interface": "client0",
            },
            "pg2": {
                "ansible_host": "192.0.2.12",
                "service_ip": "198.51.100.12",
                "client_ip": "203.0.113.12",
                "client_interface": "client0",
            },
            "pg3": {
                "ansible_host": "192.0.2.13",
                "service_ip": "198.51.100.13",
                "client_ip": "203.0.113.13",
                "client_interface": "client0",
            },
            "etcd1": {
                "ansible_host": "192.0.2.21",
                "service_ip": "198.51.100.21",
                "client_ip": "203.0.113.21",
                "client_interface": "client0",
            },
            "etcd2": {
                "ansible_host": "192.0.2.22",
                "service_ip": "198.51.100.22",
                "client_ip": "203.0.113.22",
                "client_interface": "client0",
            },
            "etcd3": {
                "ansible_host": "192.0.2.23",
                "service_ip": "198.51.100.23",
                "client_ip": "203.0.113.23",
                "client_interface": "client0",
            },
            "lb1": {
                "ansible_host": "192.0.2.31",
                "service_ip": "198.51.100.31",
                "client_ip": "203.0.113.31",
                "client_interface": "client0",
            },
            "lb2": {
                "ansible_host": "192.0.2.32",
                "service_ip": "198.51.100.32",
                "client_ip": "203.0.113.32",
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
            "vip_address": "203.0.113.250",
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
        self.assertIn("etcd1=http://198.51.100.21:2380", rendered)
        self.assertIn("etcd2=http://198.51.100.22:2380", rendered)
        self.assertIn("etcd3=http://198.51.100.23:2380", rendered)
        self.assertNotIn("192.0.2.", rendered)
        self.assertNotIn("203.0.113.", rendered)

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
        self.assertNotIn("192.0.2.", rendered)
        self.assertNotIn("203.0.113.", rendered)

    def test_keepalived_vrrp_and_vip_use_only_client_addresses_and_interface(self):
        rendered = self.render(
            "roles/load_balancer/templates/keepalived.conf.j2",
            inventory_hostname="lb1",
            **self.hosts["lb1"],
        )

        self.assertIn("interface client0", rendered)
        self.assertIn("unicast_src_ip 203.0.113.31", rendered)
        self.assertIn("203.0.113.32", rendered)
        self.assertIn("203.0.113.250/24 dev client0", rendered)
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


if __name__ == "__main__":
    unittest.main()
