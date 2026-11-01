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
        client_subnet = ipaddress.ip_network(inventory_vars["client_subnet"], strict=False)
        zone_subnets = {
            zone: ipaddress.ip_network(cidr, strict=False)
            for zone, cidr in inventory_vars["zone_subnets"].items()
        }
        vip_address = ipaddress.ip_address(inventory_vars["vip_address"])
        vip_prefix = inventory_vars["vip_prefix"]
        cluster_name = inventory_vars["cluster_name"]
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise ValueError("inventory must define client_subnet, zone_subnets, vip_address, vip_prefix, and cluster_name") from exc
    if client_subnet.version != 4 or vip_address.version != 4:
        raise ValueError("client_subnet and vip_address must use IPv4")
    if set(zone_subnets) != APPROVED_ZONES:
        raise ValueError("zone_subnets must define exactly zone-a, zone-b, zone-c")
    if any(network.version != 4 for network in zone_subnets.values()):
        raise ValueError("zone_subnets must use IPv4")
    if not isinstance(vip_prefix, int) or isinstance(vip_prefix, bool) or not 1 <= vip_prefix <= 32:
        raise ValueError("vip_prefix must be an integer from 1 to 32")

    named_networks = [("client_subnet", client_subnet)]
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
            for key in ("ansible_user", "ansible_ssh_private_key_file"):
                if not isinstance(hostvars.get(key), str) or not hostvars[key].strip():
                    raise ValueError(f"{hostname} is missing {key}")

            address = hostvars.get("ansible_host")
            if not isinstance(address, str):
                raise ValueError(f"{hostname} is missing ansible_host")
            try:
                parsed_address = ipaddress.ip_address(address)
            except (ValueError, TypeError) as exc:
                raise ValueError(f"{hostname} has invalid ansible_host: {address!r}") from exc
            if parsed_address.version != 4:
                raise ValueError(f"{hostname} has invalid ansible_host: {address!r}")

            if group_name in ("database", "etcd"):
                service_ip = hostvars.get("service_ip")
                if not isinstance(service_ip, str):
                    raise ValueError(f"{hostname} is missing service_ip")
                try:
                    parsed_service = ipaddress.ip_address(service_ip)
                except (ValueError, TypeError) as exc:
                    raise ValueError(f"{hostname} has invalid service_ip: {service_ip!r}") from exc
                if parsed_service.version != 4:
                    raise ValueError(f"{hostname} has invalid service_ip: {service_ip!r}")
                zone = hostvars.get("zone")
                if not isinstance(zone, str) or zone not in zone_subnets:
                    raise ValueError(f"{hostname} has invalid zone: {zone!r}")
                if parsed_service not in zone_subnets[zone]:
                    raise ValueError(f"{hostname} service_ip is outside zone subnet: {service_ip}")
                if address != service_ip:
                    raise ValueError(f"{hostname} ansible_host must match service_ip")
                guest_network = zone_subnets[zone]
                expected_interface = "service0"
            else:
                if hostvars.get("service_ip") is not None or hostvars.get("zone") is not None:
                    raise ValueError(f"{hostname} must not have a service_ip or backend zone")
                guest_network = client_subnet
                expected_interface = "client0"

            if hostvars.get("network_interface") != expected_interface:
                if not isinstance(hostvars.get("network_interface"), str):
                    raise ValueError(f"{hostname} is missing network_interface")
                raise ValueError(f"{hostname} network_interface must be {expected_interface}")

            network_gateway = hostvars.get("network_gateway")
            if not isinstance(network_gateway, str):
                raise ValueError(f"{hostname} is missing network_gateway")
            try:
                parsed_gateway = ipaddress.ip_address(network_gateway)
            except (ValueError, TypeError) as exc:
                raise ValueError(f"{hostname} has invalid network_gateway: {network_gateway!r}") from exc
            if parsed_gateway.version != 4 or parsed_gateway != guest_network.network_address + 1:
                raise ValueError(f"{hostname} network_gateway must be the host gateway for its subnet")

            network_prefix = hostvars.get("network_prefix")
            if (
                not isinstance(network_prefix, int)
                or isinstance(network_prefix, bool)
                or network_prefix != guest_network.prefixlen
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
                if str(via) != network_gateway:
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
                    str(network) for zone, network in zone_subnets.items() if zone != hostvars["zone"]
                )
                expected_destinations.add(str(client_subnet))
            if route_destinations != expected_destinations:
                missing = expected_destinations - route_destinations
                extra = route_destinations - expected_destinations
                if missing:
                    required = next((zone for zone, network in zone_subnets.items() if str(network) in missing), None)
                    if required:
                        raise ValueError(f"{hostname} routes must include {required}")
                    raise ValueError(f"{hostname} routes must include the default route or client subnet")
                raise ValueError(f"{hostname} has unexpected route destinations: {sorted(extra)}")

            if group_name == "load_balancers":
                if not isinstance(hostvars.get("client_ip"), str) or not hostvars["client_ip"].strip():
                    raise ValueError(f"{hostname} is missing client_ip")
                if hostvars.get("client_interface") != "client0":
                    raise ValueError(f"{hostname} client_interface must be client0")
                client_ip = hostvars["client_ip"]
                try:
                    parsed_client = ipaddress.ip_address(client_ip)
                except (ValueError, TypeError) as exc:
                    raise ValueError(f"{hostname} has invalid client_ip: {client_ip!r}") from exc
                if parsed_client.version != 4:
                    raise ValueError(f"{hostname} has invalid client_ip: {client_ip!r}")
                if parsed_client not in client_subnet:
                    raise ValueError(f"{hostname} client_ip is outside client_subnet: {client_ip}")
                if address != client_ip:
                    raise ValueError(f"{hostname} ansible_host must match client_ip")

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
