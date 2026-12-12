#!/usr/bin/env python3
"""Render and explicitly manage the PostgreSQL HA lab's nftables table."""

from __future__ import annotations

import argparse
import ipaddress
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any


TABLE_NAME = "pg_ha_lab"
ZONE_NAMES = ("zone-a", "zone-b", "zone-c")
CLIENT_NAME = "client"
BRIDGE_NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,14}\Z")


def _network_config(terraform_output: dict[str, Any]) -> dict[str, dict[str, dict[str, str]]]:
    try:
        firewall = terraform_output["zone_firewall_config"]["value"]
        client = firewall[CLIENT_NAME]
        zones = firewall["zones"]
    except (KeyError, TypeError) as exc:
        raise ValueError("Terraform output must contain client and zones in zone_firewall_config.value") from exc
    if not isinstance(zones, dict) or set(zones) != set(ZONE_NAMES):
        raise ValueError("zone_firewall_config must define exactly zone-a, zone-b, and zone-c")

    validated: dict[str, dict[str, dict[str, str]]] = {CLIENT_NAME: {}, "zones": {}}
    networks: list[tuple[str, ipaddress.IPv4Network]] = []
    bridges: set[str] = set()
    for name, item in [(CLIENT_NAME, client), *[(zone, zones[zone]) for zone in ZONE_NAMES]]:
        if not isinstance(item, dict):
            raise ValueError(f"{name} must contain bridge and cidr strings")
        bridge = item.get("bridge")
        cidr = item.get("cidr")
        if not isinstance(bridge, str) or not BRIDGE_NAME.fullmatch(bridge):
            raise ValueError(f"{name} bridge must be a valid Linux interface name (1-15 safe characters)")
        if bridge in bridges:
            raise ValueError(f"duplicate lab bridge name: {bridge}")
        if not isinstance(cidr, str):
            raise ValueError(f"{name} cidr must be a string IPv4 network")
        try:
            network = ipaddress.ip_network(cidr, strict=True)
        except ValueError as exc:
            raise ValueError(f"{name} cidr is invalid: {cidr!r}") from exc
        if not isinstance(network, ipaddress.IPv4Network):
            raise ValueError(f"{name} cidr must be IPv4")
        for other_name, other in networks:
            if network.overlaps(other):
                raise ValueError(f"{name} cidr overlaps {other_name}")
        networks.append((name, network))
        bridges.add(bridge)
        item_config = {"bridge": bridge, "cidr": str(network)}
        if name == CLIENT_NAME:
            validated[CLIENT_NAME] = item_config
        else:
            validated["zones"][name] = item_config
    return validated


def render_nftables(terraform_output: dict[str, Any]) -> str:
    """Return an atomic, lab-scoped routing, egress, and NAT nft batch."""
    config = _network_config(terraform_output)
    client = config[CLIENT_NAME]
    zones = config["zones"]
    bridges = [client["bridge"], *(zones[zone]["bridge"] for zone in ZONE_NAMES)]
    cidrs = [client["cidr"], *(zones[zone]["cidr"] for zone in ZONE_NAMES)]
    lines = [
        f"destroy table inet {TABLE_NAME}",
        f"table inet {TABLE_NAME} {{",
        "  set lab_bridges {",
        "    type ifname",
        "    elements = { " + ", ".join(json.dumps(bridge) for bridge in bridges) + " }",
        "  }",
        "  set lab_cidrs {",
        "    type ipv4_addr",
        "    flags interval",
        "    elements = { " + ", ".join(cidrs) + " }",
        "  }",
        "  chain forward {",
        "    type filter hook forward priority filter; policy accept;",
        "    iifname @lab_bridges ct state established,related accept",
        "    oifname @lab_bridges ct state established,related accept",
    ]
    for source in ZONE_NAMES:
        for destination in ZONE_NAMES:
            if source == destination:
                continue
            lines.append(
                "    iifname {source_bridge} oifname {destination_bridge} "
                "ip saddr {source_cidr} ip daddr {destination_cidr} counter accept".format(
                    source_bridge=json.dumps(zones[source]["bridge"]),
                    destination_bridge=json.dumps(zones[destination]["bridge"]),
                    source_cidr=zones[source]["cidr"],
                    destination_cidr=zones[destination]["cidr"],
                )
            )
    for zone in ZONE_NAMES:
        lines.append(
            "    iifname {zone_bridge} oifname {zone_bridge} "
            "ip saddr {zone_cidr} ip daddr {zone_cidr} counter accept".format(
                zone_bridge=json.dumps(zones[zone]["bridge"]),
                zone_cidr=zones[zone]["cidr"],
            )
        )
    for zone in ZONE_NAMES:
        lines.append(
            '    iifname {client_bridge} oifname {zone_bridge} ip saddr {client_cidr} '
            'ip daddr {zone_cidr} tcp dport {{ 5432, 8008, 2379 }} counter accept'.format(
                client_bridge=json.dumps(client["bridge"]),
                zone_bridge=json.dumps(zones[zone]["bridge"]),
                client_cidr=client["cidr"],
                zone_cidr=zones[zone]["cidr"],
            )
        )
    lines.extend((
        "    iifname @lab_bridges oifname != @lab_bridges ip saddr @lab_cidrs udp dport { 53, 123 } counter accept",
        "    iifname @lab_bridges oifname != @lab_bridges ip saddr @lab_cidrs tcp dport { 53, 80, 443 } counter accept",
        "    iifname @lab_bridges drop",
        "    oifname @lab_bridges drop",
        "  }",
        "  chain postrouting {",
        "    type nat hook postrouting priority srcnat; policy accept;",
        "    ip saddr @lab_cidrs oifname != @lab_bridges counter masquerade",
        "  }",
        "}",
        "",
    ))
    return "\n".join(lines)


def _run_nft(payload: str) -> None:
    executable = shutil.which("nft")
    if executable is None:
        raise RuntimeError("nft command not found; refusing to change firewall state")
    subprocess.run([executable, "-f", "-"], input=payload, text=True, check=True)


def _read_output(path: str) -> dict[str, Any]:
    try:
        return json.loads(Path(path).read_text())
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read Terraform output JSON {path!r}: {exc}") from exc


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    apply_parser = commands.add_parser("apply", help="atomically install/replace the lab forwarding table")
    apply_parser.add_argument("terraform_output", help="path to `terraform output -json` data")
    commands.add_parser("remove", help=f"remove only the inet {TABLE_NAME} table")
    args = parser.parse_args(argv)

    try:
        if args.command == "apply":
            output = _read_output(args.terraform_output)
            payload = render_nftables(output)
        else:
            payload = f"destroy table inet {TABLE_NAME}\n"
        _run_nft(payload)
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(f"libvirt firewall error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
