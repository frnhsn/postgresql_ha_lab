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
        "database": {"pg1": "10.97.0.11", "pg2": "10.97.0.12", "pg3": "10.97.0.13"},
        "etcd": {"etcd1": "10.97.0.21", "etcd2": "10.97.0.22", "etcd3": "10.97.0.23"},
        "load_balancers": {"lb1": "10.97.0.31", "lb2": "10.97.0.32"},
    }.items():
        children[group] = {
            "hosts": {
                hostname: {
                    "ansible_host": address,
                    "ansible_user": "ubuntu",
                    "ansible_ssh_private_key_file": "/tmp/id_rsa",
                }
                for hostname, address in members.items()
            }
        }
    inventory = {
        "all": {
            "vars": {
                "lab_subnet": "10.97.0.0/24",
                "vip_address": "10.97.0.250",
                "vip_prefix": 24,
            },
            "children": children,
        }
    }
    return {"ansible_inventory": {"value": inventory}}


class MakeInventoryTests(unittest.TestCase):
    def test_up_refuses_to_apply_without_an_encrypted_vault(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            shutil.copy(PROJECT / "Makefile", root / "Makefile")
            fake_bin = root / "bin"
            fake_bin.mkdir()
            terraform_log = root / "terraform.log"
            for command in ("multipass", "ansible-playbook", "ansible-vault"):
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
            for command in ("multipass", "ansible-playbook", "ansible-vault"):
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
