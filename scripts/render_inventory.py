#!/usr/bin/env python3
"""Validate and render the Terraform inventory output as Ansible JSON."""

from __future__ import annotations

import ipaddress
import json
import sys
from typing import Any


EXPECTED_GROUP_COUNTS = {"database": 3, "etcd": 3, "load_balancers": 2}
APPROVED_ZONES = {"zone-a", "zone-b", "zone-c"}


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
        management_subnet = ipaddress.ip_network(inventory_vars["management_subnet"], strict=False)
        client_subnet = ipaddress.ip_network(inventory_vars["client_subnet"], strict=False)
        zone_subnets = {
            zone: ipaddress.ip_network(cidr, strict=False)
            for zone, cidr in inventory_vars["zone_subnets"].items()
        }
        vip_address = ipaddress.ip_address(inventory_vars["vip_address"])
        vip_prefix = inventory_vars["vip_prefix"]
        cluster_name = inventory_vars["cluster_name"]
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise ValueError("inventory must define management_subnet, client_subnet, zone_subnets, vip_address, vip_prefix, and cluster_name") from exc
    if management_subnet.version != 4 or client_subnet.version != 4 or vip_address.version != 4:
        raise ValueError("management_subnet, client_subnet, and vip_address must use IPv4")
    if set(zone_subnets) != APPROVED_ZONES:
        raise ValueError("zone_subnets must define exactly zone-a, zone-b, zone-c")
    if any(network.version != 4 for network in zone_subnets.values()):
        raise ValueError("zone_subnets must use IPv4")
    if not isinstance(vip_prefix, int) or isinstance(vip_prefix, bool) or not 1 <= vip_prefix <= 32:
        raise ValueError("vip_prefix must be an integer from 1 to 32")

    named_networks = [("management_subnet", management_subnet), ("client_subnet", client_subnet)]
    named_networks.extend(sorted(zone_subnets.items()))
    for index, (left_name, left_network) in enumerate(named_networks):
        for right_name, right_network in named_networks[index + 1:]:
            if left_network.overlaps(right_network):
                raise ValueError(f"{left_name} overlaps {right_name}")

    seen_addresses: set[str] = set()
    for group_name, expected_count in EXPECTED_GROUP_COUNTS.items():
        group = groups[group_name]
        hosts = group.get("hosts") if isinstance(group, dict) else None
        if not isinstance(hosts, dict) or len(hosts) != expected_count:
            raise ValueError(f"{group_name} must contain {expected_count} hosts")

        for hostname, hostvars in hosts.items():
            if not isinstance(hostvars, dict):
                raise ValueError(f"{hostname} has invalid host variables")
            for key in ("ansible_host", "service_ip"):
                ip_value = hostvars.get(key)
                if not isinstance(ip_value, str):
                    raise ValueError(f"{hostname} is missing {key}")
                try:
                    parsed_ip = ipaddress.ip_address(ip_value)
                except (ValueError, TypeError) as exc:
                    raise ValueError(f"{hostname} has invalid {key}: {ip_value!r}") from exc
                if parsed_ip.version != 4:
                    raise ValueError(f"{hostname} has invalid {key}: {ip_value!r}")
            address = hostvars["ansible_host"]
            parsed_address = ipaddress.ip_address(address)
            service_ip = hostvars["service_ip"]
            parsed_service = ipaddress.ip_address(service_ip)
            if parsed_address not in management_subnet:
                raise ValueError(f"{hostname} ansible_host is outside management_subnet: {address}")
            for key in ("ansible_user", "ansible_ssh_private_key_file"):
                if not isinstance(hostvars.get(key), str) or not hostvars[key].strip():
                    raise ValueError(f"{hostname} is missing {key}")
            zone = hostvars.get("zone")
            if not isinstance(zone, str) or zone not in zone_subnets:
                raise ValueError(f"{hostname} has invalid zone: {zone!r}")
            if parsed_service not in zone_subnets[zone]:
                raise ValueError(f"{hostname} service_ip is outside zone subnet: {service_ip}")
            if group_name == "load_balancers":
                if not isinstance(hostvars.get("client_ip"), str) or not hostvars["client_ip"].strip():
                    raise ValueError(f"{hostname} is missing client_ip")
                if not isinstance(hostvars.get("client_interface"), str) or not hostvars["client_interface"].strip():
                    raise ValueError(f"{hostname} is missing client_interface")
                client_ip = hostvars["client_ip"]
                try:
                    parsed_client = ipaddress.ip_address(client_ip)
                except (ValueError, TypeError) as exc:
                    raise ValueError(f"{hostname} has invalid client_ip: {client_ip!r}") from exc
                if parsed_client.version != 4:
                    raise ValueError(f"{hostname} has invalid client_ip: {client_ip!r}")
                if parsed_client not in client_subnet:
                    raise ValueError(f"{hostname} client_ip is outside client_subnet: {client_ip}")
            for ip_text in (address, service_ip):
                if ip_text in seen_addresses:
                    raise ValueError(f"duplicate address in inventory: {ip_text}")
                seen_addresses.add(ip_text)
            if group_name == "load_balancers" and client_ip in seen_addresses:
                raise ValueError(f"duplicate address in inventory: {client_ip}")
            if group_name == "load_balancers":
                seen_addresses.add(client_ip)

    if vip_address not in client_subnet:
        raise ValueError("VIP must be inside client_subnet")
    if str(vip_address) in seen_addresses:
        raise ValueError("VIP overlaps an instance address")
    if cluster_name is None or not str(cluster_name).strip():
        raise ValueError("cluster_name is required")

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
