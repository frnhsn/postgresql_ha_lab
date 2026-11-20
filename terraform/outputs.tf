locals {
  hostvars = {
    for name, node in local.nodes : name => {
      ansible_host                 = local.management_ip[name]
      ansible_user                 = "ubuntu"
      ansible_ssh_private_key_file = pathexpand(var.ssh_private_key_file)
      network_ip                   = local.node_ip[name]
      network_subnet               = local.networks[local.node_network[name]].cidr
      service_ip                   = lookup(local.service_ip, name, null)
      zone                         = node.role == "load_balancers" ? null : node.zone
      client_ip                    = lookup(local.client_ip, name, null)
      network_interface            = local.node_interface[name]
      network_mac                  = local.mac[name]
      network_gateway              = local.network_gateway[local.node_network[name]]
      network_prefix               = local.network_prefix[local.node_network[name]]
      routes = concat(
        [for cidr in local.node_routes[name] : { to = cidr, via = local.network_gateway[local.node_network[name]] }],
        [{ to = "0.0.0.0/0", via = local.network_gateway[local.node_network[name]] }],
      )
      client_interface = node.role == "load_balancers" ? "client0" : null
    }
  }
}

output "ansible_inventory" {
  value = {
    all = {
      vars = {
        ansible_python_interpreter = "/usr/bin/python3"
        ansible_user               = "ubuntu"
        patroni_cluster_name       = var.cluster_name
        cluster_name               = var.cluster_name
        management_subnet          = var.management_subnet
        client_subnet              = var.client_subnet
        zone_subnets               = { for zone in ["zone-a", "zone-b", "zone-c"] : zone => local.networks[zone].cidr }
        vip_address                = var.vip_address
        vip_prefix                 = local.network_prefix["client"]
      }
      children = {
        database       = { hosts = { for name, host in local.hostvars : name => host if local.nodes[name].role == "database" } }
        etcd           = { hosts = { for name, host in local.hostvars : name => host if local.nodes[name].role == "etcd" } }
        load_balancers = { hosts = { for name, host in local.hostvars : name => host if local.nodes[name].role == "load_balancers" } }
      }
    }
  }
}

output "resource_budget" {
  value = { vcpus = local.total_vcpus, memory_mib = local.total_memory_mib }
}

output "vip_address" {
  value = var.vip_address
}

output "zone_firewall_config" {
  description = "Input for scripts/libvirt_firewall.py; stable host bridges and service CIDRs."
  value = {
    client = {
      bridge = local.network_bridges["client"]
      cidr   = local.networks["client"].cidr
    }
    zones = {
      for zone in ["zone-a", "zone-b", "zone-c"] : zone => {
        bridge = local.network_bridges[zone]
        cidr   = local.networks[zone].cidr
      }
    }
  }
}
