#!/usr/bin/env python3
"""Validate and render the Terraform inventory output as Ansible JSON."""

from __future__ import annotations

import ipaddress
import json
import sys
from typing import Any


EXPECTED_GROUP_COUNTS = {"database": 3, "etcd": 3, "load_balancers": 2}


def render_inventory(terraform_outputs: dict[str, Any]) -> dict[str, Any]:
    """Return Ansible inventory after checking the approved eight-node shape."""
    try:
        inventory = terraform_outputs["ansible_inventory"]["value"]
        groups = inventory["all"]["children"]
    except (KeyError, TypeError) as exc:
        raise ValueError("Terraform output is missing ansible_inventory.value.all.children") from exc

    if set(groups) != set(EXPECTED_GROUP_COUNTS):
        raise ValueError(
            "inventory groups must be exactly: "
            + ", ".join(sorted(EXPECTED_GROUP_COUNTS))
        )

    try:
        inventory_vars = inventory["all"]["vars"]
        lab_network = ipaddress.ip_network(inventory_vars["lab_subnet"], strict=False)
        vip_address = ipaddress.ip_address(inventory_vars["vip_address"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("inventory must define a valid lab_subnet and vip_address") from exc
    if lab_network.version != 4 or vip_address.version != 4:
        raise ValueError("lab_subnet and vip_address must use IPv4")

    seen_addresses: set[str] = set()
    for group_name, expected_count in EXPECTED_GROUP_COUNTS.items():
        hosts = groups[group_name].get("hosts")
        if not isinstance(hosts, dict) or len(hosts) != expected_count:
            raise ValueError(f"{group_name} must contain {expected_count} hosts")

        for hostname, hostvars in hosts.items():
            if not isinstance(hostvars, dict):
                raise ValueError(f"{hostname} has invalid host variables")
            address = hostvars.get("ansible_host")
            if not isinstance(address, str):
                raise ValueError(f"{hostname} has invalid IPv4 address: {address!r}")
            try:
                parsed_address = ipaddress.ip_address(address)
            except (ValueError, TypeError) as exc:
                raise ValueError(f"{hostname} has invalid IPv4 address: {address!r}") from exc
            if parsed_address.version != 4:
                raise ValueError(f"{hostname} has invalid IPv4 address: {address!r}")
            if parsed_address not in lab_network:
                raise ValueError(f"{hostname} address is outside lab_subnet: {address}")
            if address in seen_addresses:
                raise ValueError(f"duplicate address in inventory: {address}")
            seen_addresses.add(address)

            for key in ("ansible_user", "ansible_ssh_private_key_file"):
                if not isinstance(hostvars.get(key), str) or not hostvars[key].strip():
                    raise ValueError(f"{hostname} is missing {key}")

    if vip_address not in lab_network:
        raise ValueError("VIP must be inside lab_subnet")
    if str(vip_address) in seen_addresses:
        raise ValueError("VIP overlaps an instance address")

    return inventory


def main() -> int:
    try:
        output = json.load(sys.stdin)
        inventory = render_inventory(output)
    except (json.JSONDecodeError, ValueError) as exc:
        print(f"inventory error: {exc}", file=sys.stderr)
        return 2

    json.dump(inventory, sys.stdout, indent=2, sort_keys=True)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
