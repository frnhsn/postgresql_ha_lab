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
        "database": {"pg1": ("10.97.0.11", "10.10.1.11", "zone-a"), "pg2": ("10.97.0.12", "10.10.2.12", "zone-b"), "pg3": ("10.97.0.13", "10.10.3.13", "zone-c")},
        "etcd": {"etcd1": ("10.97.0.21", "10.10.1.21", "zone-a"), "etcd2": ("10.97.0.22", "10.10.2.22", "zone-b"), "etcd3": ("10.97.0.23", "10.10.3.23", "zone-c")},
        "load_balancers": {"lb1": ("10.97.0.31", "10.10.1.31", "zone-a"), "lb2": ("10.97.0.32", "10.10.2.32", "zone-b")},
    }.items():
        children[group] = {
            "hosts": {
                hostname: {
                    "ansible_host": management,
                    "service_ip": service,
                    "zone": zone,
                    "ansible_user": "ubuntu",
                    "ansible_ssh_private_key_file": "/tmp/id_rsa",
                    **({"client_ip": f"10.20.0.{40 + index}", "client_interface": "eth1"} if group == "load_balancers" else {}),
                }
                for index, (hostname, (management, service, zone)) in enumerate(members.items(), start=1)
            }
        }
    inventory = {
        "all": {
            "vars": {
                "management_subnet": "10.97.0.0/24",
                "client_subnet": "10.20.0.0/24",
                "zone_subnets": {"zone-a": "10.10.1.0/24", "zone-b": "10.10.2.0/24", "zone-c": "10.10.3.0/24"},
                "vip_address": "10.20.0.250",
                "vip_prefix": 24,
                "cluster_name": "pg-ha",
            },
            "children": children,
        }
    }
    return {"ansible_inventory": {"value": inventory}}


class MakeInventoryTests(unittest.TestCase):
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

    def test_check_tools_does_not_require_multipass(self):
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

    def test_deployment_prerequisites_are_scoped_to_their_targets(self):
        makefile = (PROJECT / "Makefile").read_text()
        self.assertRegex(makefile, r"(?m)^apply:.*check-firewall-tools")
        self.assertRegex(makefile, r"(?m)^destroy:.*check-firewall-tools")
        self.assertRegex(makefile, r"(?m)^verify:.*check-verify-tools")
        for target in ("fmt", "test", "validate"):
            self.assertNotRegex(makefile, rf"(?m)^{target}:.*check-(?:firewall|verify)-tools")

    def test_up_refuses_to_apply_without_an_encrypted_vault(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            shutil.copy(PROJECT / "Makefile", root / "Makefile")
            fake_bin = root / "bin"
            fake_bin.mkdir()
            terraform_log = root / "terraform.log"
            for command in ("terraform", "ansible-playbook", "ansible-vault"):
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
            for command in ("terraform", "ansible-playbook", "ansible-vault"):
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
