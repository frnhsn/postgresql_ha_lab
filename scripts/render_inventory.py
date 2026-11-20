#!/usr/bin/env python3
"""Validate and render the Terraform inventory output as Ansible JSON."""

from __future__ import annotations

import ipaddress
import json
import re
import sys
from typing import Any


EXPECTED_HOSTS = {
    "database": {"pg1", "pg2", "pg3"},
    "etcd": {"etcd1", "etcd2", "etcd3"},
    "load_balancers": {"lb1", "lb2"},
}
APPROVED_ZONES = {"zone-a", "zone-b", "zone-c"}
MAC_ADDRESS = re.compile(r"^(?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}$")


def render_inventory(terraform_outputs: dict[str, Any]) -> dict[str, Any]:
    """Return Ansible inventory after checking addresses and the approved eight-node shape."""
    try:
        inventory = terraform_outputs["ansible_inventory"]["value"]
        groups = inventory["all"]["children"]
    except (KeyError, TypeError) as exc:
        raise ValueError("Terraform output is missing ansible_inventory.value.all.children") from exc

    if set(groups) != set(EXPECTED_HOSTS):
        raise ValueError("inventory groups must be exactly: " + ", ".join(sorted(EXPECTED_HOSTS)))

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
        raise ValueError(
            "inventory must define management_subnet, client_subnet, zone_subnets, "
            "vip_address, vip_prefix, and cluster_name"
        ) from exc

    if any(network.version != 4 for network in (management_subnet, client_subnet)) or vip_address.version != 4:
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
        for right_name, right_network in named_networks[index + 1 :]:
            if left_network.overlaps(right_network):
                raise ValueError(f"{left_name} overlaps {right_name}")

    seen_addresses: set[str] = set()
    seen_macs: set[str] = set()
    for group_name, expected_hosts in EXPECTED_HOSTS.items():
        group = groups[group_name]
        hosts = group.get("hosts") if isinstance(group, dict) else None
        if not isinstance(hosts, dict) or set(hosts) != expected_hosts:
            expected = ", ".join(sorted(expected_hosts))
            raise ValueError(f"{group_name} must contain exactly hosts: {expected}")

        for hostname, hostvars in hosts.items():
            if not isinstance(hostvars, dict):
                raise ValueError(f"{hostname} has invalid host variables")
            for key in ("ansible_user", "ansible_ssh_private_key_file"):
                if not isinstance(hostvars.get(key), str) or not hostvars[key].strip():
                    raise ValueError(f"{hostname} is missing {key}")

            management_ip = _parse_ipv4(hostvars.get("ansible_host"), hostname, "ansible_host")
            if management_ip not in management_subnet:
                raise ValueError(f"{hostname} ansible_host is outside management_subnet")

            if group_name in ("database", "etcd"):
                if hostvars.get("service_ip") is None:
                    raise ValueError(f"{hostname} is missing service_ip")
                service_ip = _parse_ipv4(hostvars.get("service_ip"), hostname, "service_ip")
                zone = hostvars.get("zone")
                if not isinstance(zone, str) or zone not in zone_subnets:
                    raise ValueError(f"{hostname} has invalid zone: {zone!r}")
                expected_subnet = zone_subnets[zone]
                expected_interface = "service0"
                expected_address_name = "service_ip"
            else:
                if hostvars.get("service_ip") is not None or hostvars.get("zone") is not None:
                    raise ValueError(f"{hostname} must not have a service_ip or backend zone")
                if hostvars.get("client_ip") is None:
                    raise ValueError(f"{hostname} is missing client_ip")
                service_ip = _parse_ipv4(hostvars.get("client_ip"), hostname, "client_ip")
                if service_ip not in client_subnet:
                    raise ValueError(f"{hostname} client_ip is outside client_subnet: {service_ip}")
                if hostvars.get("client_interface") != "client0":
                    raise ValueError(f"{hostname} client_interface must be client0")
                expected_subnet = client_subnet
                expected_interface = "client0"
                expected_address_name = "client_ip"

            if service_ip not in expected_subnet:
                raise ValueError(f"{hostname} {expected_address_name} is outside its workload subnet: {service_ip}")

            for key in ("network_ip", "network_subnet", "network_interface", "network_mac"):
                if not isinstance(hostvars.get(key), str) or not hostvars[key].strip():
                    raise ValueError(f"{hostname} is missing {key}")

            network_ip = _parse_ipv4(hostvars["network_ip"], hostname, "network_ip")
            if network_ip not in expected_subnet:
                raise ValueError(f"{hostname} network_ip is outside network_subnet")
            try:
                network_subnet = ipaddress.ip_network(hostvars["network_subnet"], strict=False)
            except ValueError as exc:
                raise ValueError(f"{hostname} has invalid network_subnet: {hostvars['network_subnet']!r}") from exc
            if network_subnet != expected_subnet:
                expected_name = "client_subnet" if group_name == "load_balancers" else f"{zone} subnet"
                raise ValueError(f"{hostname} network_subnet must match {expected_name}")
            if hostvars["network_interface"] != expected_interface:
                raise ValueError(f"{hostname} network_interface must be {expected_interface}")
            if network_ip != service_ip:
                raise ValueError(f"{hostname} network_ip must match {expected_address_name}")

            mac = hostvars["network_mac"]
            if not MAC_ADDRESS.fullmatch(mac):
                raise ValueError(f"{hostname} has invalid network_mac: {mac!r}")
            normalized_mac = mac.lower()
            if normalized_mac in seen_macs:
                raise ValueError(f"duplicate workload MAC in inventory: {mac}")
            seen_macs.add(normalized_mac)

            network_gateway = hostvars.get("network_gateway")
            gateway = _parse_ipv4(network_gateway, hostname, "network_gateway")
            if gateway != expected_subnet.network_address + 1:
                raise ValueError(f"{hostname} network_gateway must be the host gateway for its subnet")

            network_prefix = hostvars.get("network_prefix")
            if (
                not isinstance(network_prefix, int)
                or isinstance(network_prefix, bool)
                or network_prefix != expected_subnet.prefixlen
            ):
                raise ValueError(f"{hostname} network_prefix must match its subnet")

            routes = hostvars.get("routes")
            if not isinstance(routes, list):
                raise ValueError(f"{hostname} routes must include the default route")
            route_destinations: set[str] = set()
            for route in routes:
                if not isinstance(route, dict) or not isinstance(route.get("to"), str):
                    raise ValueError(f"{hostname} has an invalid route")
                try:
                    destination = ipaddress.ip_network(route["to"], strict=False)
                    via = ipaddress.ip_address(route.get("via"))
                except (ValueError, TypeError) as exc:
                    raise ValueError(f"{hostname} has an invalid route") from exc
                if destination.version != 4 or via.version != 4:
                    raise ValueError(f"{hostname} routes must use IPv4")
                if via != gateway:
                    raise ValueError(f"{hostname} route gateway must match network_gateway")
                destination_text = str(destination)
                if destination_text in route_destinations:
                    raise ValueError(f"{hostname} has duplicate route destination: {destination_text}")
                route_destinations.add(destination_text)

            expected_destinations = {"0.0.0.0/0"}
            if group_name == "load_balancers":
                expected_destinations.update(str(network) for network in zone_subnets.values())
            else:
                expected_destinations.update(
                    str(network) for zone_name, network in zone_subnets.items() if zone_name != zone
                )
                expected_destinations.add(str(client_subnet))
            if route_destinations != expected_destinations:
                missing = expected_destinations - route_destinations
                extra = route_destinations - expected_destinations
                if missing:
                    required = next((name for name, network in zone_subnets.items() if str(network) in missing), None)
                    if required:
                        raise ValueError(f"{hostname} routes must include {required}")
                    raise ValueError(f"{hostname} routes must include the default route or client subnet")
                raise ValueError(f"{hostname} has unexpected route destinations: {sorted(extra)}")

            for address in (str(management_ip), str(network_ip)):
                if address in seen_addresses:
                    raise ValueError(f"duplicate address in inventory: {address}")
                seen_addresses.add(address)

    if vip_address not in client_subnet:
        raise ValueError("VIP must be inside client_subnet")
    if str(vip_address) in seen_addresses:
        raise ValueError("VIP overlaps an instance address")
    if cluster_name is None or not str(cluster_name).strip():
        raise ValueError("cluster_name is required")

    return inventory


def _parse_ipv4(value: Any, hostname: str, field: str) -> ipaddress.IPv4Address:
    if not isinstance(value, str):
        raise ValueError(f"{hostname} is missing {field}")
    try:
        address = ipaddress.ip_address(value)
    except ValueError as exc:
        raise ValueError(f"{hostname} has invalid {field}: {value!r}") from exc
    if address.version != 4:
        raise ValueError(f"{hostname} has invalid {field}: {value!r}")
    return address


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
