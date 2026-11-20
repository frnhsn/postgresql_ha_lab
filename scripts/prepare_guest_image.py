#!/usr/bin/env python3
"""Prepare one disposable guest disk for cloud-init-free provisioning."""

from __future__ import annotations

import argparse
import base64
import ipaddress
import json
import re
import subprocess
import sys
from pathlib import Path


MAC_PATTERN = re.compile(r"^[0-9a-fA-F]{2}(?::[0-9a-fA-F]{2}){5}$")
INTERFACE_PATTERN = re.compile(r"^[A-Za-z0-9_.-]{1,15}$")
GUEST_KEY_PATH = "/home/ubuntu/.ssh/authorized_keys"


def _public_key(path: Path) -> str:
    try:
        lines = [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    except (OSError, UnicodeError) as exc:
        raise ValueError(f"cannot read public key file: {path}") from exc
    if len(lines) != 1 or len(lines[0]) > 16_384:
        raise ValueError("public key file must contain exactly one OpenSSH public key")

    fields = lines[0].split()
    if len(fields) < 2 or not fields[0].startswith(("ssh-", "ecdsa-", "sk-")):
        raise ValueError("public key file does not contain a supported OpenSSH public key")
    try:
        decoded_key = base64.b64decode(fields[1], validate=True)
    except (ValueError, base64.binascii.Error) as exc:
        raise ValueError("public key file contains invalid key data") from exc
    if len(decoded_key) < 5:
        raise ValueError("public key file contains a truncated key blob")
    algorithm_length = int.from_bytes(decoded_key[:4], "big")
    algorithm_end = 4 + algorithm_length
    if algorithm_length == 0 or algorithm_end >= len(decoded_key):
        raise ValueError("public key file contains a malformed key blob")
    try:
        blob_algorithm = decoded_key[4:algorithm_end].decode("ascii")
    except UnicodeDecodeError as exc:
        raise ValueError("public key file contains a malformed key algorithm") from exc
    if blob_algorithm != fields[0]:
        raise ValueError("public key type does not match its key data")
    return lines[0]


def _netplan_config(address: str, prefix: int, mac: str, interface: str) -> str:
    # JSON strings are valid YAML strings and safely quote caller-provided names.
    return (
        "network:\n"
        "  version: 2\n"
        "  ethernets:\n"
        "    management:\n"
        "      match:\n"
        f"        macaddress: {json.dumps(mac)}\n"
        f"      set-name: {interface}\n"
        "      dhcp4: false\n"
        "      dhcp6: false\n"
        "      addresses:\n"
        f"        - {address}/{prefix}\n"
    )


def _run_command(command: str) -> list[str]:
    return ["--run-command", command]


def build_command(
    disk: Path,
    address: ipaddress.IPv4Address,
    prefix: int,
    mac: str,
    interface: str,
    public_key: str,
) -> list[str]:
    """Build the single virt-customize invocation for the supplied guest disk."""
    encoded_key = base64.b64encode(public_key.encode("utf-8")).decode("ascii")
    encoded_netplan = base64.b64encode(
        _netplan_config(str(address), prefix, mac, interface).encode("utf-8")
    ).decode("ascii")

    account_and_key = (
        "set -eu; "
        "getent passwd ubuntu >/dev/null 2>&1 || useradd --create-home --shell /bin/bash ubuntu; "
        "usermod --shell /bin/bash --home /home/ubuntu ubuntu; "
        "install -d -o ubuntu -g ubuntu -m 0750 /home/ubuntu; "
        "install -d -o ubuntu -g ubuntu -m 0700 /home/ubuntu/.ssh; "
        f"printf '%s' '{encoded_key}' | base64 -d > {GUEST_KEY_PATH}; "
        f"chown ubuntu:ubuntu {GUEST_KEY_PATH}; "
        f"chmod 0600 {GUEST_KEY_PATH}"
    )
    guest_sudoers = (
        "set -eu; install -d -o root -g root -m 0755 /etc/sudoers.d; "
        "printf '%s\\n' 'ubuntu ALL=(ALL) NOPASSWD:ALL' "
        "> /etc/sudoers.d/90-ubuntu-ansible; "
        "chown root:root /etc/sudoers.d/90-ubuntu-ansible; "
        "chmod 0440 /etc/sudoers.d/90-ubuntu-ansible; "
        "visudo -cf /etc/sudoers.d/90-ubuntu-ansible"
    )
    netplan = (
        "set -eu; install -d -m 0755 /etc/netplan; "
        "rm -f /etc/netplan/*.yaml /etc/netplan/*.yml; "
        f"printf '%s' '{encoded_netplan}' | base64 -d > /etc/netplan/60-management.yaml; "
        "chmod 0600 /etc/netplan/60-management.yaml"
    )

    command = [
        "sudo",
        "-n",
        "virt-customize",
        "-a",
        str(disk),
        "--install",
        "sudo,openssh-server,python3",
    ]
    command.extend(_run_command(account_and_key))
    command.extend(_run_command(guest_sudoers))
    command.extend(_run_command("set -eu; systemctl enable ssh"))
    command.extend(_run_command("set -eu; rm -f /etc/ssh/ssh_host_*; ssh-keygen -A"))
    command.extend(_run_command(netplan))
    command.extend(
        _run_command(
            "set -eu; install -d -m 0755 /etc/cloud; "
            "install -m 0644 /dev/null /etc/cloud/cloud-init.disabled"
        )
    )
    return command


def _parse_inputs(args: argparse.Namespace) -> tuple[Path, ipaddress.IPv4Address, int, str, str, str]:
    disk = Path(args.disk).expanduser()
    if disk.is_symlink():
        raise ValueError("disk path must not be a symbolic link")
    try:
        disk = disk.resolve(strict=True)
    except OSError as exc:
        raise ValueError(f"disk does not exist: {args.disk}") from exc
    if not disk.is_file():
        raise ValueError(f"disk is not a regular file: {args.disk}")

    try:
        address = ipaddress.ip_address(args.management_ip)
    except ValueError as exc:
        raise ValueError(f"invalid management IP: {args.management_ip}") from exc
    if not isinstance(address, ipaddress.IPv4Address):
        raise ValueError("management IP must be IPv4")
    if address.is_unspecified or address.is_multicast:
        raise ValueError("management IP must be a unicast IPv4 address")

    try:
        prefix = int(args.management_prefix, 10)
    except ValueError as exc:
        raise ValueError("management prefix must be an integer from 1 to 32") from exc
    if not 1 <= prefix <= 32:
        raise ValueError("management prefix must be an integer from 1 to 32")

    if not MAC_PATTERN.fullmatch(args.management_mac):
        raise ValueError("management MAC must contain six hexadecimal octets")
    mac = args.management_mac.lower()

    if (
        not INTERFACE_PATTERN.fullmatch(args.management_interface)
        or args.management_interface in {".", ".."}
    ):
        raise ValueError("management interface name must be 1-15 safe interface-name characters")

    key_path = Path(args.public_key).expanduser()
    if not key_path.is_file():
        raise ValueError(f"public key file does not exist: {args.public_key}")
    key = _public_key(key_path)
    return disk, address, prefix, mac, args.management_interface, key


def _argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--disk", required=True, help="disposable guest disk image to customize")
    parser.add_argument("--management-ip", required=True, help="static IPv4 management address")
    parser.add_argument("--management-prefix", required=True, help="management IPv4 prefix length (1-32)")
    parser.add_argument("--management-mac", required=True, help="management NIC MAC address")
    parser.add_argument("--management-interface", required=True, help="guest management interface name")
    parser.add_argument("--public-key", required=True, help="path to one OpenSSH public key")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _argument_parser().parse_args(argv)
    try:
        disk, address, prefix, mac, interface, key = _parse_inputs(args)
        command = build_command(disk, address, prefix, mac, interface, key)
    except ValueError as exc:
        print(f"guest image error: {exc}", file=sys.stderr)
        return 2

    try:
        result = subprocess.run(command, check=False)
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"guest image error: could not run sudo -n virt-customize: {exc}", file=sys.stderr)
        return 1
    if result.returncode != 0:
        print(f"guest image error: virt-customize failed (exit status {result.returncode})", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
