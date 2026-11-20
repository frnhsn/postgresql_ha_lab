import base64
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts.prepare_guest_image import main


PUBLIC_KEY = "ssh-ed25519 " + base64.b64encode(
    len(b"ssh-ed25519").to_bytes(4, "big") + b"ssh-ed25519" + bytes(range(32))
).decode("ascii") + " guest@example"


class PrepareGuestImageTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)
        self.root = Path(self.temporary_directory.name)
        self.disk = self.root / "guest.qcow2"
        self.disk.write_bytes(b"disposable disk placeholder")
        self.key = self.root / "id_ed25519.pub"
        self.key.write_text(PUBLIC_KEY + "\n")

    def arguments(self, disk=None, **overrides):
        values = {
            "--disk": str(disk or self.disk),
            "--management-ip": "192.0.2.44",
            "--management-prefix": "24",
            "--management-mac": "52:54:00:ab:cd:ef",
            "--management-interface": "ens3",
            "--public-key": str(self.key),
        }
        values.update(overrides)
        return [part for pair in values.items() for part in pair]

    @patch("scripts.prepare_guest_image.subprocess.run")
    def test_customizes_only_the_requested_disk_and_builds_guest_configuration(self, run):
        run.return_value.returncode = 0

        self.assertEqual(main(self.arguments()), 0)

        command = run.call_args.args[0]
        self.assertEqual(command[:5], ["sudo", "-n", "virt-customize", "-a", str(self.disk)])
        self.assertEqual(command[5:7], ["--install", "sudo,openssh-server,python3"])
        self.assertEqual(command.count("-a"), 1)
        self.assertIn("--run-command", command)
        commands = [command[index + 1] for index, value in enumerate(command[:-1]) if value == "--run-command"]
        all_commands = "\n".join(commands)
        self.assertIn("useradd --create-home --shell /bin/bash ubuntu", all_commands)
        self.assertIn("usermod --shell /bin/bash --home /home/ubuntu ubuntu", all_commands)
        self.assertIn("/home/ubuntu/.ssh/authorized_keys", all_commands)
        self.assertIn("chmod 0600 /home/ubuntu/.ssh/authorized_keys", all_commands)
        self.assertIn("install -d -o root -g root -m 0755 /etc/sudoers.d", all_commands)
        self.assertIn("ubuntu ALL=(ALL) NOPASSWD:ALL", all_commands)
        self.assertIn("chmod 0440 /etc/sudoers.d/90-ubuntu-ansible", all_commands)
        self.assertIn("visudo -cf /etc/sudoers.d/90-ubuntu-ansible", all_commands)
        self.assertIn("systemctl enable ssh", all_commands)
        self.assertIn("rm -f /etc/ssh/ssh_host_*", all_commands)
        self.assertIn("ssh-keygen -A", all_commands)
        self.assertIn("/etc/cloud/cloud-init.disabled", all_commands)
        self.assertEqual(run.call_args.kwargs.get("check"), False)

        netplan_command = next(value for value in commands if "/etc/netplan/" in value)
        encoded_yaml = netplan_command.split("printf '%s' ", 1)[1].split(" | base64 -d", 1)[0]
        netplan = base64.b64decode(encoded_yaml).decode()
        self.assertEqual(
            netplan,
            "network:\n"
            "  version: 2\n"
            "  ethernets:\n"
            "    management:\n"
            "      match:\n"
            '        macaddress: "52:54:00:ab:cd:ef"\n'
            "      set-name: ens3\n"
            "      dhcp4: false\n"
            "      dhcp6: false\n"
            "      addresses:\n"
            "        - 192.0.2.44/24\n",
        )
        self.assertIn(base64.b64encode(PUBLIC_KEY.encode()).decode(), all_commands)
        self.assertIn("rm -f /etc/netplan/*.yaml /etc/netplan/*.yml", all_commands)
        self.assertNotIn("cloud-init.disabled", netplan)
        self.assertFalse(any("seed" in argument.lower() for argument in command))

    @patch("scripts.prepare_guest_image.subprocess.run")
    def test_two_invocations_are_isolated_to_their_supplied_disks(self, run):
        run.return_value.returncode = 0
        second_disk = self.root / "another-guest.qcow2"
        second_disk.write_bytes(b"another disposable disk")

        self.assertEqual(main(self.arguments()), 0)
        first_command = run.call_args.args[0]
        self.assertEqual(main(self.arguments(disk=second_disk)), 0)
        second_command = run.call_args.args[0]

        self.assertEqual(first_command[first_command.index("-a") + 1], str(self.disk))
        self.assertEqual(second_command[second_command.index("-a") + 1], str(second_disk))
        self.assertNotIn(str(self.disk), second_command)
        self.assertNotIn(str(second_disk), first_command)

    def test_rejects_invalid_inputs_before_running_customization(self):
        invalid_arguments = (
            {"--management-ip": "2001:db8::44"},
            {"--management-ip": "not-an-ip"},
            {"--management-prefix": "33"},
            {"--management-prefix": "0"},
            {"--management-prefix": "nope"},
            {"--management-mac": "52:54:00:ab:cd"},
            {"--management-interface": "interface/name"},
        )
        for override in invalid_arguments:
            with self.subTest(override=override), patch("scripts.prepare_guest_image.subprocess.run") as run:
                with redirect_stderr(StringIO()):
                    self.assertEqual(main(self.arguments(**override)), 2)
                run.assert_not_called()

    def test_rejects_missing_disk_and_invalid_public_key_before_running_customization(self):
        missing_disk = self.root / "missing.qcow2"
        with patch("scripts.prepare_guest_image.subprocess.run") as run:
            with redirect_stderr(StringIO()):
                self.assertEqual(main(self.arguments(disk=missing_disk)), 2)
            run.assert_not_called()

        self.key.write_text("not an OpenSSH public key\n")
        with patch("scripts.prepare_guest_image.subprocess.run") as run:
            with redirect_stderr(StringIO()):
                self.assertEqual(main(self.arguments()), 2)
            run.assert_not_called()

        self.key.write_text("ssh-ed25519 YWJjZGVmZ2hpamtsbW5vcA== invalid-blob\n")
        with patch("scripts.prepare_guest_image.subprocess.run") as run:
            with redirect_stderr(StringIO()):
                self.assertEqual(main(self.arguments()), 2)
            run.assert_not_called()

    @patch("scripts.prepare_guest_image.subprocess.run")
    def test_nonzero_customization_fails_closed(self, run):
        run.return_value.returncode = 1
        stderr = StringIO()

        with redirect_stderr(stderr):
            self.assertEqual(main(self.arguments()), 1)

        self.assertIn("virt-customize failed", stderr.getvalue())
        self.assertEqual(run.call_count, 1)

    @patch("scripts.prepare_guest_image.subprocess.run", side_effect=FileNotFoundError("sudo not found"))
    def test_unavailable_sudo_fails_closed(self, run):
        stderr = StringIO()
        with redirect_stderr(stderr):
            self.assertEqual(main(self.arguments()), 1)

        self.assertTrue(run.called)
        self.assertIn("could not run", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
