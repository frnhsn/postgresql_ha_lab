locals {
  networks = {
    management = { cidr = var.management_subnet, id = 1, forwarding = "nat" }
    client     = { cidr = var.client_subnet, id = 2, forwarding = "none" }
    zone-a     = { cidr = var.zone_a_subnet, id = 3, forwarding = "route" }
    zone-b     = { cidr = var.zone_b_subnet, id = 4, forwarding = "route" }
    zone-c     = { cidr = var.zone_c_subnet, id = 5, forwarding = "route" }
  }

  zone_bridges = {
    "zone-a" = "pg-ha-zone-a"
    "zone-b" = "pg-ha-zone-b"
    "zone-c" = "pg-ha-zone-c"
  }

  nodes = {
    pg1   = { role = "database", zone = "zone-a", host_suffix = 11, cpus = 1, memory = 1536, client = false }
    pg2   = { role = "database", zone = "zone-b", host_suffix = 12, cpus = 1, memory = 1536, client = false }
    pg3   = { role = "database", zone = "zone-c", host_suffix = 13, cpus = 1, memory = 1536, client = false }
    etcd1 = { role = "etcd", zone = "zone-a", host_suffix = 21, cpus = 1, memory = 768, client = false }
    etcd2 = { role = "etcd", zone = "zone-b", host_suffix = 22, cpus = 1, memory = 768, client = false }
    etcd3 = { role = "etcd", zone = "zone-c", host_suffix = 23, cpus = 1, memory = 768, client = false }
    lb1   = { role = "load_balancers", zone = "zone-a", host_suffix = 31, client_suffix = 11, cpus = 1, memory = 512, client = true }
    lb2   = { role = "load_balancers", zone = "zone-b", host_suffix = 32, client_suffix = 12, cpus = 1, memory = 512, client = true }
  }

  total_vcpus      = sum([for node in values(local.nodes) : node.cpus])
  total_memory_mib = sum([for node in values(local.nodes) : node.memory])

  network_prefix  = { for name, net in local.networks : name => tonumber(split("/", net.cidr)[1]) }
  network_gateway = { for name, net in local.networks : name => cidrhost(net.cidr, 1) }
  network_first = {
    for name, net in local.networks : name => sum([for i, octet in split(".", cidrhost(cidrsubnet(net.cidr, 0, 0), 0)) : tonumber(octet) * pow(256, 3 - i)])
  }
  network_last = { for name, net in local.networks : name => local.network_first[name] + pow(2, 32 - local.network_prefix[name]) - 1 }

  overlapping_networks = flatten([
    for a in keys(local.networks) : [
      for b in keys(local.networks) : "${a}/${b}"
      if a != b && local.network_first[a] <= local.network_last[b] && local.network_first[b] <= local.network_last[a]
    ]
  ])

  vip_number           = sum([for i, octet in split(".", var.vip_address) : tonumber(octet) * pow(256, 3 - i)])
  vip_in_client_subnet = local.vip_number >= local.network_first["client"] && local.vip_number <= local.network_last["client"]
  management_ip        = { for name, node in local.nodes : name => cidrhost(local.networks["management"].cidr, node.host_suffix) }
  service_ip           = { for name, node in local.nodes : name => cidrhost(local.networks[node.zone].cidr, node.host_suffix) }
  client_ip            = { for name, node in local.nodes : name => cidrhost(local.networks["client"].cidr, node.client_suffix) if node.client }

  vip_is_guest_address = contains(concat(values(local.management_ip), values(local.service_ip), values(local.client_ip)), var.vip_address)

  mac = {
    for name, node in local.nodes : name => {
      management = format("52:54:00:%02x:%02x:01", local.networks["management"].id, node.host_suffix)
      service    = format("52:54:00:%02x:%02x:02", local.networks[node.zone].id, node.host_suffix)
      client     = node.client ? format("52:54:00:%02x:%02x:03", local.networks["client"].id, node.client_suffix) : null
    }
  }
}

resource "terraform_data" "topology_guard" {
  input = {
    total_vcpus      = local.total_vcpus
    total_memory_mib = local.total_memory_mib
  }

  lifecycle {
    precondition {
      condition     = local.total_vcpus <= 8
      error_message = "The lab exceeds its approved 8-vCPU guest budget."
    }
    precondition {
      condition     = local.total_memory_mib <= 7936
      error_message = "The lab exceeds its approved 7,936-MiB guest memory budget."
    }
    precondition {
      condition     = length(local.overlapping_networks) == 0
      error_message = "Lab network CIDRs must not overlap: ${join(", ", local.overlapping_networks)}."
    }
    precondition {
      condition     = local.vip_in_client_subnet
      error_message = "vip_address must be inside client_subnet."
    }
    precondition {
      condition     = !local.vip_is_guest_address
      error_message = "vip_address must not equal a guest address."
    }
  }
}

resource "libvirt_network" "lab" {
  for_each = local.networks
  name     = "${var.cluster_name}-${each.key}"
  forward  = each.value.forwarding == "none" ? null : { mode = each.value.forwarding }
  bridge   = contains(keys(local.zone_bridges), each.key) ? { name = local.zone_bridges[each.key] } : null
  ips      = [{ address = local.network_gateway[each.key], prefix = local.network_prefix[each.key] }]
}

resource "libvirt_volume" "disk" {
  for_each = local.nodes
  name     = "${var.cluster_name}-${each.key}.qcow2"
  pool     = "default"
  capacity = 10 * 1024 * 1024 * 1024
  target   = { format = { type = "qcow2" } }
  create   = { content = { url = var.ubuntu_image } }
}

resource "libvirt_cloudinit_disk" "config" {
  for_each  = local.nodes
  name      = "${var.cluster_name}-${each.key}-cloudinit.iso"
  meta_data = yamlencode({ instance-id = each.key, local-hostname = each.key })
  user_data = templatefile("${path.module}/cloud-init.yaml.tftpl", { ssh_public_key = trimspace(file(pathexpand(var.ssh_public_key_file))) })
  network_config = yamlencode({ version = 2, ethernets = merge(
    {
      mgmt0 = {
        match       = { macaddress = local.mac[each.key].management }
        set-name    = "mgmt0"
        dhcp4       = false
        addresses   = ["${local.management_ip[each.key]}/${local.network_prefix["management"]}"]
        routes      = [{ to = "default", via = local.network_gateway["management"] }]
        nameservers = { addresses = [local.network_gateway["management"]] }
      }
      service0 = {
        match     = { macaddress = local.mac[each.key].service }
        set-name  = "service0"
        dhcp4     = false
        addresses = ["${local.service_ip[each.key]}/${local.network_prefix[each.value.zone]}"]
        routes = [
          for zone, network in local.networks : {
            to  = network.cidr
            via = local.network_gateway[each.value.zone]
          }
          if startswith(zone, "zone-") && zone != each.value.zone
        ]
      }
    },
    each.value.client ? {
      client0 = {
        match     = { macaddress = local.mac[each.key].client }
        set-name  = "client0"
        dhcp4     = false
        addresses = ["${local.client_ip[each.key]}/${local.network_prefix["client"]}"]
      }
    } : {}
  ) })
}

resource "libvirt_domain" "node" {
  for_each = local.nodes
  name     = "${var.cluster_name}-${each.key}"
  type     = "kvm"
  memory   = each.value.memory * 1024
  vcpu     = each.value.cpus
  devices = {
    disks = [
      { device = "disk", source = { volume = { pool = "default", volume = libvirt_volume.disk[each.key].name } }, target = { dev = "vda", bus = "virtio" } },
      { device = "cdrom", source = { file = { file = libvirt_cloudinit_disk.config[each.key].path } }, target = { dev = "sda", bus = "sata" } },
    ]
    interfaces = concat([
      { model = { type = "virtio" }, source = { network = { network = libvirt_network.lab["management"].name } }, mac = { address = local.mac[each.key].management } },
      { model = { type = "virtio" }, source = { network = { network = libvirt_network.lab[each.value.zone].name } }, mac = { address = local.mac[each.key].service } },
    ], each.value.client ? [{ model = { type = "virtio" }, source = { network = { network = libvirt_network.lab["client"].name } }, mac = { address = local.mac[each.key].client } }] : [])
  }
}
