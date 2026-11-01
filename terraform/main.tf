locals {
  networks = {
    client = { cidr = var.client_subnet, id = 2, forwarding = "route" }
    zone-a = { cidr = var.zone_a_subnet, id = 3, forwarding = "route" }
    zone-b = { cidr = var.zone_b_subnet, id = 4, forwarding = "route" }
    zone-c = { cidr = var.zone_c_subnet, id = 5, forwarding = "route" }
  }

  network_bridges = {
    client   = "pg-ha-client"
    "zone-a" = "pg-ha-zone-a"
    "zone-b" = "pg-ha-zone-b"
    "zone-c" = "pg-ha-zone-c"
  }

  nodes = {
    pg1   = { role = "database", zone = "zone-a", host_suffix = 11, client_suffix = null, cpus = 1, memory = 1536 }
    pg2   = { role = "database", zone = "zone-b", host_suffix = 12, client_suffix = null, cpus = 1, memory = 1536 }
    pg3   = { role = "database", zone = "zone-c", host_suffix = 13, client_suffix = null, cpus = 1, memory = 1536 }
    etcd1 = { role = "etcd", zone = "zone-a", host_suffix = 21, client_suffix = null, cpus = 1, memory = 768 }
    etcd2 = { role = "etcd", zone = "zone-b", host_suffix = 22, client_suffix = null, cpus = 1, memory = 768 }
    etcd3 = { role = "etcd", zone = "zone-c", host_suffix = 23, client_suffix = null, cpus = 1, memory = 768 }
    lb1   = { role = "load_balancers", zone = "client", host_suffix = 0, client_suffix = 11, cpus = 1, memory = 512 }
    lb2   = { role = "load_balancers", zone = "client", host_suffix = 0, client_suffix = 12, cpus = 1, memory = 512 }
  }

  total_vcpus      = sum([for node in values(local.nodes) : node.cpus])
  total_memory_mib = sum([for node in values(local.nodes) : node.memory])

  network_prefix  = { for name, net in local.networks : name => tonumber(split("/", net.cidr)[1]) }
  network_gateway = { for name, net in local.networks : name => cidrhost(net.cidr, 1) }
  node_network    = { for name, node in local.nodes : name => node.role == "load_balancers" ? "client" : node.zone }
  node_interface  = { for name, node in local.nodes : name => node.role == "load_balancers" ? "client0" : "service0" }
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
  service_ip           = { for name, node in local.nodes : name => cidrhost(local.networks[node.zone].cidr, node.host_suffix) if node.role != "load_balancers" }
  client_ip            = { for name, node in local.nodes : name => cidrhost(local.networks["client"].cidr, node.client_suffix) if node.role == "load_balancers" }
  node_ip              = { for name, node in local.nodes : name => node.role == "load_balancers" ? local.client_ip[name] : local.service_ip[name] }
  node_routes = {
    for name, node in local.nodes : name => node.role == "load_balancers" ?
    [for zone in ["zone-a", "zone-b", "zone-c"] : local.networks[zone].cidr] :
    concat(
      [for zone in ["zone-a", "zone-b", "zone-c"] : local.networks[zone].cidr if zone != node.zone],
      [local.networks["client"].cidr],
    )
  }

  vip_is_guest_address = contains(concat(values(local.service_ip), values(local.client_ip)), var.vip_address)

  mac = {
    for name, node in local.nodes : name => format(
      "52:54:00:%02x:%02x:%02x",
      local.networks[local.node_network[name]].id,
      node.role == "load_balancers" ? node.client_suffix : node.host_suffix,
      node.role == "load_balancers" ? 3 : 2,
    )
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
  for_each  = local.networks
  name      = each.key == "client" ? "${var.cluster_name}-client-routed" : "${var.cluster_name}-${each.key}"
  autostart = true
  forward   = { mode = each.value.forwarding }
  bridge    = { name = local.network_bridges[each.key] }
  ips       = [{ address = local.network_gateway[each.key], prefix = local.network_prefix[each.key] }]

  lifecycle {
    create_before_destroy = true
  }
}

resource "libvirt_pool" "lab" {
  name = "${var.cluster_name}-images"
  type = "dir"
  target = {
    path = var.libvirt_image_dir
  }
}

resource "libvirt_volume" "ubuntu_base" {
  name   = "${var.cluster_name}-ubuntu-base.qcow2"
  pool   = libvirt_pool.lab.name
  target = { format = { type = "qcow2" } }
  create = { content = { url = var.ubuntu_image } }
}

resource "libvirt_volume" "disk" {
  for_each = local.nodes
  name     = "${var.cluster_name}-${each.key}.qcow2"
  pool     = libvirt_pool.lab.name
  capacity = 10 * 1024 * 1024 * 1024
  target   = { format = { type = "qcow2" } }
  backing_store = {
    path   = libvirt_volume.ubuntu_base.path
    format = { type = "qcow2" }
  }
}

resource "libvirt_cloudinit_disk" "config" {
  for_each  = local.nodes
  name      = "${var.cluster_name}-${each.key}-cloudinit.iso"
  meta_data = yamlencode({ instance-id = each.key, local-hostname = each.key })
  user_data = templatefile("${path.module}/cloud-init.yaml.tftpl", { ssh_public_key = trimspace(file(pathexpand(var.ssh_public_key_file))) })
  network_config = yamlencode({ version = 2, ethernets = {
    (local.node_interface[each.key]) = {
      match       = { macaddress = local.mac[each.key] }
      set-name    = local.node_interface[each.key]
      dhcp4       = false
      addresses   = ["${local.node_ip[each.key]}/${local.network_prefix[local.node_network[each.key]]}"]
      nameservers = { addresses = [local.network_gateway[local.node_network[each.key]]] }
    }
  } })
}

resource "libvirt_domain" "node" {
  for_each  = local.nodes
  name      = "${var.cluster_name}-${each.key}"
  type      = "kvm"
  os        = { type = "hvm" }
  memory    = each.value.memory * 1024
  vcpu      = each.value.cpus
  running   = true
  autostart = true
  devices = {
    serials = [{
      source = { pty = { path = "" } }
      target = {
        type = "isa-serial"
        port = 0
      }
    }]

    consoles = [{
      target = {
        type = "serial"
        port = 0
      }
    }]

    channels = [{
      source = { unix = { mode = "bind" } }
      target = { virt_io = { name = "org.qemu.guest_agent.0" } }
    }]

    disks = [
      { device = "disk", source = { volume = { pool = libvirt_pool.lab.name, volume = libvirt_volume.disk[each.key].name } }, target = { dev = "vda", bus = "virtio" } },
      { device = "cdrom", source = { file = { file = libvirt_cloudinit_disk.config[each.key].path } }, target = { dev = "sda", bus = "sata" } },
    ]
    interfaces = [
      { model = { type = "virtio" }, source = { network = { network = libvirt_network.lab[local.node_network[each.key]].name } }, mac = { address = local.mac[each.key] } },
    ]
  }
}
