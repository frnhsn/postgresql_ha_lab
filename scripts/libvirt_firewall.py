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
BRIDGE_NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,14}\Z")


def _zone_config(terraform_output: dict[str, Any]) -> dict[str, dict[str, str]]:
    try:
        zones = terraform_output["zone_firewall_config"]["value"]["zones"]
    except (KeyError, TypeError) as exc:
        raise ValueError("Terraform output must contain zone_firewall_config.value.zones") from exc
    if not isinstance(zones, dict) or set(zones) != set(ZONE_NAMES):
        raise ValueError("zone_firewall_config must define exactly zone-a, zone-b, and zone-c")

    validated: dict[str, dict[str, str]] = {}
    networks: list[ipaddress.IPv4Network] = []
    bridges: set[str] = set()
    for zone in ZONE_NAMES:
        item = zones[zone]
        if not isinstance(item, dict):
            raise ValueError(f"{zone} must contain bridge and cidr strings")
        bridge = item.get("bridge")
        cidr = item.get("cidr")
        if not isinstance(bridge, str) or not BRIDGE_NAME.fullmatch(bridge):
            raise ValueError(f"{zone} bridge must be a valid Linux interface name (1-15 safe characters)")
        if bridge in bridges:
            raise ValueError(f"duplicate zone bridge name: {bridge}")
        if not isinstance(cidr, str):
            raise ValueError(f"{zone} cidr must be a string IPv4 network")
        try:
            network = ipaddress.ip_network(cidr, strict=True)
        except ValueError as exc:
            raise ValueError(f"{zone} cidr is invalid: {cidr!r}") from exc
        if not isinstance(network, ipaddress.IPv4Network):
            raise ValueError(f"{zone} cidr must be IPv4")
        if any(network.overlaps(other) for other in networks):
            raise ValueError(f"{zone} cidr overlaps another zone network")
        networks.append(network)
        bridges.add(bridge)
        validated[zone] = {"bridge": bridge, "cidr": str(network)}
    return validated


def render_nftables(terraform_output: dict[str, Any]) -> str:
    """Return one atomic nft batch allowing only directed peer-zone traffic."""
    zones = _zone_config(terraform_output)
    lines = [
        f"destroy table inet {TABLE_NAME}",
        f"table inet {TABLE_NAME} {{",
        "  chain forward {",
        "    type filter hook forward priority filter; policy accept;",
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
        bridge = json.dumps(zones[zone]["bridge"])
        lines.append(f"    iifname {bridge} drop")
    for zone in ZONE_NAMES:
        bridge = json.dumps(zones[zone]["bridge"])
        lines.append(f"    oifname {bridge} drop")
    lines.extend(("  }", "}", ""))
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
