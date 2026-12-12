from contextlib import redirect_stderr
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock

from scripts.libvirt_firewall import main, render_nftables


def terraform_output():
    return {
        "zone_firewall_config": {
            "value": {
                "client": {"bridge": "pg-ha-client", "cidr": "10.99.0.0/24"},
                "zones": {
                    "zone-a": {"bridge": "pg-ha-zone-a", "cidr": "10.101.0.0/24"},
                    "zone-b": {"bridge": "pg-ha-zone-b", "cidr": "10.102.0.0/24"},
                    "zone-c": {"bridge": "pg-ha-zone-c", "cidr": "10.103.0.0/24"},
                }
            }
        }
    }


class LibvirtFirewallRendererTests(unittest.TestCase):
    def test_renders_directed_peer_zone_bridge_and_cidr_accepts(self):
        rendered = render_nftables(terraform_output())
        self.assertIn("table inet pg_ha_lab", rendered)
        self.assertIn("chain forward", rendered)
        self.assertIn("type filter hook forward priority filter; policy accept;", rendered)
        for source, source_cidr, destination, destination_cidr in (
            ("zone-a", "10.101.0.0/24", "zone-b", "10.102.0.0/24"),
            ("zone-a", "10.101.0.0/24", "zone-c", "10.103.0.0/24"),
            ("zone-b", "10.102.0.0/24", "zone-a", "10.101.0.0/24"),
            ("zone-b", "10.102.0.0/24", "zone-c", "10.103.0.0/24"),
            ("zone-c", "10.103.0.0/24", "zone-a", "10.101.0.0/24"),
            ("zone-c", "10.103.0.0/24", "zone-b", "10.102.0.0/24"),
        ):
            self.assertIn(
                f'iifname "pg-ha-{source}" oifname "pg-ha-{destination}" '
                f"ip saddr {source_cidr} ip daddr {destination_cidr} counter accept",
                rendered,
            )

    def test_allows_same_zone_bridge_traffic_for_each_zone(self):
        rendered = render_nftables(terraform_output())
        drop_index = rendered.index("iifname @lab_bridges drop")

        for zone, cidr in (
            ("zone-a", "10.101.0.0/24"),
            ("zone-b", "10.102.0.0/24"),
            ("zone-c", "10.103.0.0/24"),
        ):
            rule = (
                f'iifname "pg-ha-{zone}" oifname "pg-ha-{zone}" '
                f"ip saddr {cidr} ip daddr {cidr} counter accept"
            )
            self.assertIn(rule, rendered)
            self.assertLess(rendered.index(rule), drop_index)

    def test_allows_client_to_postgres_patroni_and_etcd_client_ports(self):
        rendered = render_nftables(terraform_output())
        for zone, cidr in (
            ("zone-a", "10.101.0.0/24"),
            ("zone-b", "10.102.0.0/24"),
            ("zone-c", "10.103.0.0/24"),
        ):
            self.assertIn(
                f'iifname "pg-ha-client" oifname "pg-ha-{zone}" '
                f"ip saddr 10.99.0.0/24 ip daddr {cidr} tcp dport {{ 5432, 8008, 2379 }} counter accept",
                rendered,
            )

    def test_allows_restricted_guest_egress_with_established_returns_and_scoped_nat(self):
        rendered = render_nftables(terraform_output())
        self.assertIn("ct state established,related accept", rendered)
        self.assertIn("udp dport { 53, 123 } counter accept", rendered)
        self.assertIn("tcp dport { 53, 80, 443 } counter accept", rendered)
        self.assertIn("ip saddr @lab_cidrs oifname != @lab_bridges counter masquerade", rendered)
        self.assertIn('elements = { "pg-ha-client", "pg-ha-zone-a", "pg-ha-zone-b", "pg-ha-zone-c" }', rendered)
        self.assertIn("10.99.0.0/24", rendered)

    def test_drops_unsolicited_forwarding_entering_or_leaving_any_lab_bridge(self):
        rendered = render_nftables(terraform_output())
        self.assertIn("iifname @lab_bridges drop", rendered)
        self.assertIn("oifname @lab_bridges drop", rendered)

    def test_apply_payload_replaces_only_owned_table_in_one_atomic_batch(self):
        rendered = render_nftables(terraform_output())
        self.assertTrue(rendered.startswith("destroy table inet pg_ha_lab\n"))
        self.assertNotIn("flush ruleset", rendered)
        self.assertNotIn("delete table inet", rendered)

    def test_rejects_invalid_cidr_bridge_name_and_overlapping_zones(self):
        for mutation in (
            lambda zones: zones["zone-a"].update(cidr="not-a-cidr"),
            lambda zones: zones["zone-a"].update(bridge='bad"; flush ruleset'),
            lambda zones: zones["zone-b"].update(cidr="10.101.0.0/25"),
            lambda zones: zones.pop("zone-c"),
        ):
            with self.subTest(mutation=mutation):
                output = terraform_output()
                mutation(output["zone_firewall_config"]["value"]["zones"])
                with self.assertRaises(ValueError):
                    render_nftables(output)

        output = terraform_output()
        output["zone_firewall_config"]["value"]["client"]["cidr"] = "10.101.0.0/24"
        with self.assertRaises(ValueError):
            render_nftables(output)


class LibvirtFirewallCliTests(unittest.TestCase):
    def write_output(self, directory):
        path = Path(directory) / "terraform-output.json"
        path.write_text(json.dumps(terraform_output()))
        return str(path)

    @mock.patch("scripts.libvirt_firewall.subprocess.run")
    @mock.patch("scripts.libvirt_firewall.shutil.which", return_value="/usr/sbin/nft")
    def test_apply_invokes_nft_once_with_atomic_batch(self, which, run):
        with tempfile.TemporaryDirectory() as directory:
            self.assertEqual(main(["apply", self.write_output(directory)]), 0)
        run.assert_called_once()
        args, kwargs = run.call_args
        self.assertEqual(args[0], ["/usr/sbin/nft", "-f", "-"])
        self.assertTrue(kwargs["input"].startswith("destroy table inet pg_ha_lab\n"))
        self.assertTrue(kwargs["check"])

    @mock.patch("scripts.libvirt_firewall.subprocess.run")
    @mock.patch("scripts.libvirt_firewall.shutil.which", return_value="/usr/sbin/nft")
    def test_remove_destroys_only_the_owned_table(self, which, run):
        self.assertEqual(main(["remove"]), 0)
        run.assert_called_once_with(
            ["/usr/sbin/nft", "-f", "-"],
            input="destroy table inet pg_ha_lab\n",
            text=True,
            check=True,
        )

    @mock.patch("scripts.libvirt_firewall.subprocess.run")
    @mock.patch("scripts.libvirt_firewall.shutil.which", return_value=None)
    def test_missing_nft_fails_closed_without_running_a_command(self, which, run):
        with redirect_stderr(io.StringIO()):
            self.assertEqual(main(["remove"]), 2)
        run.assert_not_called()

    @mock.patch("scripts.libvirt_firewall.subprocess.run", side_effect=subprocess.CalledProcessError(1, "nft"))
    @mock.patch("scripts.libvirt_firewall.shutil.which", return_value="/usr/sbin/nft")
    def test_nft_failure_is_reported_as_nonzero(self, which, run):
        with redirect_stderr(io.StringIO()):
            self.assertEqual(main(["remove"]), 2)

    @mock.patch("scripts.libvirt_firewall.subprocess.run")
    @mock.patch("scripts.libvirt_firewall.shutil.which", return_value="/usr/sbin/nft")
    def test_invalid_output_never_invokes_nft(self, which, run):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bad.json"
            path.write_text(json.dumps({"zone_firewall_config": {"value": {"zones": {}}}}))
            with redirect_stderr(io.StringIO()):
                self.assertEqual(main(["apply", str(path)]), 2)
        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
