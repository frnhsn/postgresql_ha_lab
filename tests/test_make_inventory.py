import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


PROJECT = Path(__file__).resolve().parents[1]


def valid_terraform_output():
    children = {}
    for group, members in {
        "database": {
            "pg1": ("10.98.0.11", "10.101.0.11", "zone-a"),
            "pg2": ("10.98.0.12", "10.102.0.12", "zone-b"),
            "pg3": ("10.98.0.13", "10.103.0.13", "zone-c"),
        },
        "etcd": {
            "etcd1": ("10.98.0.21", "10.101.0.21", "zone-a"),
            "etcd2": ("10.98.0.22", "10.102.0.22", "zone-b"),
            "etcd3": ("10.98.0.23", "10.103.0.23", "zone-c"),
        },
        "load_balancers": {
            "lb1": ("10.98.0.31", "10.99.0.11", "client"),
            "lb2": ("10.98.0.32", "10.99.0.12", "client"),
        },
    }.items():
        children[group] = {
            "hosts": {
                hostname: _inventory_hostvars(group, management_address, workload_address, zone)
                for hostname, (management_address, workload_address, zone) in members.items()
            }
        }
    inventory = {
        "all": {
            "vars": {
                "management_subnet": "10.98.0.0/24",
                "client_subnet": "10.99.0.0/24",
                "zone_subnets": {"zone-a": "10.101.0.0/24", "zone-b": "10.102.0.0/24", "zone-c": "10.103.0.0/24"},
                "vip_address": "10.99.0.10",
                "vip_prefix": 24,
                "cluster_name": "pg-ha",
            },
            "children": children,
        }
    }
    return {"ansible_inventory": {"value": inventory}}


def _inventory_hostvars(group, management_address, workload_address, zone):
    zone_subnets = {
        "zone-a": "10.101.0.0/24",
        "zone-b": "10.102.0.0/24",
        "zone-c": "10.103.0.0/24",
    }
    network_subnet = "10.99.0.0/24" if group == "load_balancers" else zone_subnets[zone]
    network_gateway = "10.99.0.1" if group == "load_balancers" else zone_subnets[zone].replace("0/24", "1")
    destinations = list(zone_subnets.values()) if group == "load_balancers" else [
        subnet for other_zone, subnet in zone_subnets.items() if other_zone != zone
    ] + ["10.99.0.0/24"]
    routes = [{"to": destination, "via": network_gateway} for destination in destinations]
    routes.append({"to": "0.0.0.0/0", "via": network_gateway})
    network_id = {"client": 2, "zone-a": 3, "zone-b": 4, "zone-c": 5}[zone]
    device_id = 3 if group == "load_balancers" else 2
    network_mac = (
        f"52:54:00:{network_id:02x}:"
        f"{int(workload_address.rsplit('.', 1)[1]):02x}:{device_id:02x}"
    )
    hostvars = {
        "ansible_host": management_address,
        "ansible_user": "ubuntu",
        "ansible_ssh_private_key_file": "/tmp/id_rsa",
        "network_ip": workload_address,
        "network_subnet": network_subnet,
        "network_interface": "client0" if group == "load_balancers" else "service0",
        "network_mac": network_mac,
        "network_gateway": network_gateway,
        "network_prefix": 24,
        "routes": routes,
    }
    if group == "load_balancers":
        hostvars.update(client_ip=workload_address, client_interface="client0")
    else:
        hostvars.update(service_ip=workload_address, zone=zone)
    return hostvars


class MakeInventoryTests(unittest.TestCase):
    def test_vault_backup_is_ignored_by_git(self):
        result = subprocess.run(
            ["git", "check-ignore", "-q", "ansible/group_vars/all/vault.yml.bak"],
            cwd=PROJECT,
            check=False,
        )
        self.assertEqual(result.returncode, 0, "the local vault backup must not be tracked")

    def test_fmt_uses_terraform_root_without_multipass_or_host_tools(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            shutil.copy(PROJECT / "Makefile", root / "Makefile")
            fake_bin = root / "bin"
            fake_bin.mkdir()
            terraform_log = root / "terraform.log"
            terraform = fake_bin / "terraform"
            terraform.write_text(
                "#!/bin/sh\n"
                "printf '%s\\n' \"$*\" > \"$TF_LOG\"\n"
                "printf '%s\\n' \"${MULTIPASS_REAL_BIN-unset}\" \"$PATH\" >> \"$TF_LOG\"\n"
            )
            terraform.chmod(0o755)

            environment = os.environ.copy()
            environment["PATH"] = str(fake_bin)
            environment["TF_LOG"] = str(terraform_log)
            environment.pop("MULTIPASS_REAL_BIN", None)
            result = subprocess.run(
                [shutil.which("make"), "fmt"],
                cwd=root,
                env=environment,
                text=True,
                capture_output=True,
                check=False,
            )

            self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
            invocation, multipass_bin, command_path = terraform_log.read_text().splitlines()
            self.assertEqual(invocation, "-chdir=terraform fmt -check -recursive")
            self.assertEqual(multipass_bin, "unset")
            self.assertNotIn("multipass-bin", command_path)

    def test_check_tools_does_not_require_ansible_adhoc_cli_or_multipass(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            shutil.copy(PROJECT / "Makefile", root / "Makefile")
            fake_bin = root / "bin"
            fake_bin.mkdir()
            for command in ("terraform", "ansible-playbook", "ansible-vault"):
                command_path = fake_bin / command
                command_path.write_text("#!/bin/sh\nexit 0\n")
                command_path.chmod(0o755)

            result = subprocess.run(
                [shutil.which("make"), "check-tools"],
                cwd=root,
                env={**os.environ, "PATH": str(fake_bin)},
                text=True,
                capture_output=True,
                check=False,
            )

            self.assertEqual(result.returncode, 0, result.stderr + result.stdout)

    def test_configure_tool_check_requires_ansible_cli(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            shutil.copy(PROJECT / "Makefile", root / "Makefile")
            fake_bin = root / "bin"
            fake_bin.mkdir()

            result = subprocess.run(
                [shutil.which("make"), "check-ansible-tools"],
                cwd=root,
                env={**os.environ, "PATH": str(fake_bin)},
                text=True,
                capture_output=True,
                check=False,
            )

            self.assertNotEqual(result.returncode, 0)
            self.assertIn("ansible is required to run the management SSH preflight", result.stderr)

    def test_apply_requires_virt_customize_for_guest_bootstrap(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            shutil.copy(PROJECT / "Makefile", root / "Makefile")
            fake_bin = root / "bin"
            fake_bin.mkdir()
            sudo = fake_bin / "sudo"
            sudo.write_text("#!/bin/sh\n[ \"$1\" = '-n' ] && [ \"$2\" = 'true' ]\n")
            sudo.chmod(0o755)

            result = subprocess.run(
                [shutil.which("make"), "check-image-tools"],
                cwd=root,
                env={**os.environ, "PATH": str(fake_bin)},
                text=True,
                capture_output=True,
                check=False,
            )

            self.assertNotEqual(result.returncode, 0)
            self.assertIn("virt-customize is required", result.stderr)

    def test_deployment_prerequisites_are_scoped_to_their_targets(self):
        makefile = (PROJECT / "Makefile").read_text()
        self.assertRegex(makefile, r"(?m)^apply:.*check-firewall-tools")
        self.assertRegex(makefile, r"(?m)^destroy:.*check-firewall-tools")
        self.assertRegex(makefile, r"(?m)^verify:.*check-verify-tools")
        for target in ("fmt", "test", "validate"):
            self.assertNotRegex(makefile, rf"(?m)^{target}:.*check-(?:firewall|verify)-tools")

    def test_apply_starts_defined_inactive_networks_before_terraform(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            shutil.copy(PROJECT / "Makefile", root / "Makefile")
            scripts = root / "scripts"
            scripts.mkdir()
            shutil.copy(PROJECT / "scripts/libvirt_firewall.py", scripts / "libvirt_firewall.py")

            fake_bin = root / "bin"
            fake_bin.mkdir()
            terraform_log = root / "terraform.log"
            sudo_log = root / "sudo.log"
            nft_log = root / "nft.log"
            virsh_log = root / "virsh.log"
            event_log = root / "events.log"
            output_file = root / "terraform-output.json"
            output_file.write_text(json.dumps({
                "zone_firewall_config": {
                    "value": {
                    "zones": {
                            "zone-a": {"bridge": "pg-ha-zone-a", "cidr": "10.101.0.0/24"},
                            "zone-b": {"bridge": "pg-ha-zone-b", "cidr": "10.102.0.0/24"},
                            "zone-c": {"bridge": "pg-ha-zone-c", "cidr": "10.103.0.0/24"},
                        }
                    ,
                    "client": {"bridge": "pg-ha-client", "cidr": "10.99.0.0/24"}
                    }
                }
            }))

            commands = {
                "terraform": (
                    "#!/bin/sh\n"
                    "printf '%s\\n' \"$*\" >> \"$TF_LOG\"\n"
                    "printf 'terraform %s\\n' \"$*\" >> \"$EVENT_LOG\"\n"
                    "case \" $* \" in\n"
                    "  *' console -no-color '*)\n"
                    "    expression=$(cat)\n"
                    "    case \"$expression\" in\n"
                    "      var.cluster_name) printf '%s\\n' '\"qa\"' ;;\n"
                    "      var.libvirt_uri) printf '%s\\n' '\"test:///system\"' ;;\n"
                    "      *) exit 2 ;;\n"
                    "    esac ;;\n"
                    "  *' output -json '*) cat \"$TF_OUTPUT\" ;;\n"
                    "esac\n"
                ),
                "ansible-playbook": (
                    "#!/bin/sh\n"
                    "printf '%s\\n' \"$*\" >> \"$ANSIBLE_LOG\"\n"
                    "printf 'ansible-playbook %s\\n' \"$*\" >> \"$EVENT_LOG\"\n"
                    "exit 0\n"
                ),
                "ansible-vault": "#!/bin/sh\nexit 0\n",
                "ansible": "#!/bin/sh\nexit 0\n",
                "virt-customize": "#!/bin/sh\nexit 0\n",
                "sudo": (
                    "#!/bin/sh\n"
                    "printf '%s\\n' \"$*\" >> \"$SUDO_LOG\"\n"
                    "printf 'sudo %s\\n' \"$*\" >> \"$EVENT_LOG\"\n"
                    "if [ \"$1\" = '-v' ]; then exit 0; fi\n"
                    "if [ \"$1\" = '-n' ] && [ \"$2\" = 'true' ]; then exit 0; fi\n"
                    "exec \"$@\"\n"
                ),
                "nft": (
                    "#!/bin/sh\n"
                    "printf '%s\\n' \"$*\" >> \"$NFT_LOG\"\n"
                    "cat >/dev/null\n"
                ),
                "virsh": (
                    "#!/bin/sh\n"
                    "printf '%s\\n' \"$*\" >> \"$VIRSH_LOG\"\n"
                    "printf 'virsh %s\\n' \"$*\" >> \"$EVENT_LOG\"\n"
                    "case \" $* \" in\n"
                    "  *' net-list --all --name '*) printf '%s\\n' qa-client-routed qa-zone-a qa-zone-b qa-management unrelated-management ;;\n"
                    "  *' net-list --name '*) printf '%s\\n' qa-zone-a unrelated-management ;;\n"
                    "  *' net-start '*) exit 0 ;;\n"
                    "  *) exit 2 ;;\n"
                    "esac\n"
                ),
            }
            for name, contents in commands.items():
                command_path = fake_bin / name
                command_path.write_text(contents)
                command_path.chmod(0o755)

            environment = {
                **os.environ,
                "PATH": f"{fake_bin}:/usr/bin:/bin",
                "TF_LOG": str(terraform_log),
                "TF_OUTPUT": str(output_file),
                "SUDO_LOG": str(sudo_log),
                "NFT_LOG": str(nft_log),
                "VIRSH_LOG": str(virsh_log),
                "EVENT_LOG": str(event_log),
                "ANSIBLE_LOG": str(root / "ansible.log"),
            }
            apply_result = subprocess.run(
                ["make", "apply"], cwd=root, env=environment,
                text=True, capture_output=True, check=False,
            )
            self.assertEqual(apply_result.returncode, 0, apply_result.stdout + apply_result.stderr)

            destroy_result = subprocess.run(
                ["make", "destroy"], cwd=root, env=environment,
                text=True, capture_output=True, check=False,
            )
            self.assertEqual(destroy_result.returncode, 0, destroy_result.stdout + destroy_result.stderr)

            terraform_invocations = terraform_log.read_text().splitlines()
            var_file = str(root / "terraform/terraform.tfvars")
            self.assertIn(f"-chdir=terraform apply -var-file={var_file}", terraform_invocations)
            self.assertIn(f"-chdir=terraform destroy -var-file={var_file}", terraform_invocations)
            self.assertTrue(sudo_log.exists(), "firewall helper must be invoked through sudo")
            sudo_invocations = sudo_log.read_text().splitlines()
            self.assertEqual(len(sudo_invocations), 5)
            self.assertEqual(sudo_invocations[0], "-v")
            self.assertEqual(sudo_invocations[1], "-n true")
            self.assertIn("python3 scripts/libvirt_firewall.py apply", sudo_invocations[2])
            self.assertEqual(sudo_invocations[3], "-v")
            self.assertEqual(sudo_invocations[4], "python3 scripts/libvirt_firewall.py remove")
            events = event_log.read_text().splitlines()
            self.assertLess(events.index("sudo -v"), events.index(f"terraform -chdir=terraform apply -var-file={var_file}"))
            self.assertLess(events.index("sudo -v", 1), events.index(f"terraform -chdir=terraform destroy -var-file={var_file}"))
            cleanup_events = [event for event in events if event.startswith("ansible-playbook ")]
            self.assertEqual(len(cleanup_events), 1, "destroy should remove the host router drop-in")
            cleanup = cleanup_events[0]
            self.assertIn("host-network.yml", cleanup)
            self.assertIn("lab_router_state=absent", cleanup)
            self.assertLess(events.index(f"terraform -chdir=terraform destroy -var-file={var_file}"), events.index(cleanup))
            self.assertEqual(nft_log.read_text().splitlines(), ["-f -", "-f -"])
            self.assertTrue(virsh_log.exists(), "apply should inspect existing libvirt networks")
            virsh_invocations = virsh_log.read_text().splitlines()
            self.assertEqual(virsh_invocations[0], "-c test:///system net-list --all --name")
            self.assertEqual(virsh_invocations[1], "-c test:///system net-list --name")
            self.assertEqual(
                virsh_invocations[2:],
                [
                    "-c test:///system net-start qa-client-routed",
                    "-c test:///system net-start qa-zone-b",
                    "-c test:///system net-start qa-management",
                ],
            )
            self.assertLess(
                events.index("virsh -c test:///system net-start qa-client-routed"),
                events.index(f"terraform -chdir=terraform apply -var-file={var_file}"),
            )
            self.assertLess(
                events.index("virsh -c test:///system net-start qa-management"),
                events.index(f"terraform -chdir=terraform apply -var-file={var_file}"),
            )

    def test_configure_pings_management_inventory_before_running_site_playbook(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            (root / "scripts").mkdir()
            shutil.copy(PROJECT / "Makefile", root / "Makefile")
            shutil.copy(PROJECT / "scripts/render_inventory.py", root / "scripts/render_inventory.py")

            fixture = root / "terraform-output.json"
            fixture.write_text(json.dumps(valid_terraform_output()))
            fake_bin = root / "bin"
            fake_bin.mkdir()
            event_log = root / "events.log"
            ansible_log = root / "ansible.log"
            terraform = fake_bin / "terraform"
            terraform.write_text(
                "#!/bin/sh\n"
                "case \" $* \" in\n"
                "  *' output -json '*) cat \"$INVENTORY_FIXTURE\" ;;\n"
                "  *) echo \"unexpected terraform invocation: $*\" >&2; exit 1 ;;\n"
                "esac\n"
            )
            terraform.chmod(0o755)
            for command in ("ansible", "ansible-playbook"):
                command_path = fake_bin / command
                command_path.write_text(
                    "#!/bin/sh\n"
                    f"printf '%s %s\\n' '{command}' \"$*\" >> \"$ANSIBLE_LOG\"\n"
                    f"printf '%s %s\\n' '{command}' \"$*\" >> \"$EVENT_LOG\"\n"
                )
                command_path.chmod(0o755)
            ansible_vault = fake_bin / "ansible-vault"
            ansible_vault.write_text("#!/bin/sh\nexit 0\n")
            ansible_vault.chmod(0o755)

            environment = {
                **os.environ,
                "PATH": f"{fake_bin}:/usr/bin:/bin",
                "INVENTORY_FIXTURE": str(fixture),
                "ANSIBLE_LOG": str(ansible_log),
                "EVENT_LOG": str(event_log),
            }
            result = subprocess.run(
                ["make", "configure"],
                cwd=root,
                env=environment,
                text=True,
                capture_output=True,
                check=False,
            )

            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            inv_path = "ansible/inventory/generated.json"
            inv = json.loads((root / inv_path).read_text())
            database_hosts = inv["all"]["children"]["database"]["hosts"]
            self.assertEqual(database_hosts["pg1"]["ansible_host"], "10.98.0.11")
            self.assertEqual(database_hosts["pg1"]["network_ip"], "10.101.0.11")

            invocations = ansible_log.read_text().splitlines()
            self.assertEqual(len(invocations), 2)
            self.assertIn("ansible ", invocations[0])
            self.assertIn(f"-i {inv_path} all -m ansible.builtin.ping -u ubuntu", invocations[0])
            self.assertIn("ansible-playbook ", invocations[1])
            self.assertIn(f"-i {inv_path} ansible/playbooks/site.yml", invocations[1])
            self.assertIn("--ask-become-pass", invocations[1])
            events = event_log.read_text().splitlines()
            self.assertLess(events.index(invocations[0]), events.index(invocations[1]))

    def test_up_refuses_to_apply_without_an_encrypted_vault(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            shutil.copy(PROJECT / "Makefile", root / "Makefile")
            fake_bin = root / "bin"
            fake_bin.mkdir()
            terraform_log = root / "terraform.log"
            for command in ("terraform", "ansible", "ansible-playbook", "ansible-vault"):
                command_path = fake_bin / command
                command_path.write_text("#!/bin/sh\nexit 0\n")
                command_path.chmod(0o755)
            terraform = fake_bin / "terraform"
            terraform.write_text(
                "#!/bin/sh\n"
                "printf '%s\\n' \"$*\" >> \"$TF_LOG\"\n"
            )
            terraform.chmod(0o755)

            environment = os.environ.copy()
            environment["PATH"] = f"{fake_bin}:/usr/bin:/bin"
            environment["TF_LOG"] = str(terraform_log)
            result = subprocess.run(
                ["make", "up"],
                cwd=root,
                env=environment,
                text=True,
                capture_output=True,
                check=False,
            )

            self.assertNotEqual(result.returncode, 0)
            self.assertIn("before provisioning", result.stdout + result.stderr)
            self.assertFalse(terraform_log.exists(), "up must stop before Terraform is invoked")

    def test_inventory_target_creates_missing_parent_directory(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            (root / "scripts").mkdir()
            shutil.copy(PROJECT / "Makefile", root / "Makefile")
            shutil.copy(PROJECT / "scripts/render_inventory.py", root / "scripts/render_inventory.py")

            fixture = root / "terraform-output.json"
            fixture.write_text(json.dumps(valid_terraform_output()))

            fake_bin = root / "bin"
            fake_bin.mkdir()
            for command in ("terraform", "ansible", "ansible-playbook", "ansible-vault"):
                command_path = fake_bin / command
                command_path.write_text("#!/bin/sh\nexit 0\n")
                command_path.chmod(0o755)

            terraform = fake_bin / "terraform"
            terraform.write_text(
                "#!/bin/sh\n"
                "case \" $* \" in\n"
                "  *' output -json '*) cat \"$INVENTORY_FIXTURE\" ;;\n"
                "  *) echo \"unexpected terraform invocation: $*\" >&2; exit 1 ;;\n"
                "esac\n"
            )
            terraform.chmod(0o755)

            environment = os.environ.copy()
            environment["PATH"] = f"{fake_bin}:/usr/bin:/bin"
            environment["INVENTORY_FIXTURE"] = str(fixture)
            result = subprocess.run(
                ["make", "inventory"],
                cwd=root,
                env=environment,
                text=True,
                capture_output=True,
                check=False,
            )

            self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
            generated = json.loads((root / "ansible/inventory/generated.json").read_text())
            self.assertEqual(len(generated["all"]["children"]["database"]["hosts"]), 3)
