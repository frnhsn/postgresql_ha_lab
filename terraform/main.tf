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
    pg1   = { role = "database", zone = "zone-a", host_suffix = 11, client_suffix = null, management_suffix = 11, cpus = 1, memory = 1536 }
    pg2   = { role = "database", zone = "zone-b", host_suffix = 12, client_suffix = null, management_suffix = 12, cpus = 1, memory = 1536 }
    pg3   = { role = "database", zone = "zone-c", host_suffix = 13, client_suffix = null, management_suffix = 13, cpus = 1, memory = 1536 }
    etcd1 = { role = "etcd", zone = "zone-a", host_suffix = 21, client_suffix = null, management_suffix = 21, cpus = 1, memory = 768 }
    etcd2 = { role = "etcd", zone = "zone-b", host_suffix = 22, client_suffix = null, management_suffix = 22, cpus = 1, memory = 768 }
    etcd3 = { role = "etcd", zone = "zone-c", host_suffix = 23, client_suffix = null, management_suffix = 23, cpus = 1, memory = 768 }
    lb1   = { role = "load_balancers", zone = "client", host_suffix = 0, client_suffix = 11, management_suffix = 31, cpus = 1, memory = 512 }
    lb2   = { role = "load_balancers", zone = "client", host_suffix = 0, client_suffix = 12, management_suffix = 32, cpus = 1, memory = 512 }
  }

  total_vcpus      = sum([for node in values(local.nodes) : node.cpus])
  total_memory_mib = sum([for node in values(local.nodes) : node.memory])

  network_prefix     = { for name, net in local.networks : name => tonumber(split("/", net.cidr)[1]) }
  network_gateway    = { for name, net in local.networks : name => cidrhost(net.cidr, 1) }
  management_gateway = cidrhost(var.management_subnet, 1)
  node_network       = { for name, node in local.nodes : name => node.role == "load_balancers" ? "client" : node.zone }
  node_interface     = { for name, node in local.nodes : name => node.role == "load_balancers" ? "client0" : "service0" }
  network_first = {
    for name, net in local.networks : name => sum([for i, octet in split(".", cidrhost(cidrsubnet(net.cidr, 0, 0), 0)) : tonumber(octet) * pow(256, 3 - i)])
  }
  network_last = { for name, net in local.networks : name => local.network_first[name] + pow(2, 32 - local.network_prefix[name]) - 1 }

  overlap_network_cidrs = merge({ for name, net in local.networks : name => net.cidr }, { management = var.management_subnet })
  overlap_network_prefix = {
    for name, cidr in local.overlap_network_cidrs : name => tonumber(split("/", cidr)[1])
  }
  overlap_network_first = {
    for name, cidr in local.overlap_network_cidrs : name => sum([for i, octet in split(".", cidrhost(cidrsubnet(cidr, 0, 0), 0)) : tonumber(octet) * pow(256, 3 - i)])
  }
  overlap_network_last = {
    for name, cidr in local.overlap_network_cidrs : name => local.overlap_network_first[name] + pow(2, 32 - local.overlap_network_prefix[name]) - 1
  }

  overlapping_networks = flatten([
    for a in keys(local.overlap_network_cidrs) : [
      for b in keys(local.overlap_network_cidrs) : "${a}/${b}"
      if a != b && local.overlap_network_first[a] <= local.overlap_network_last[b] && local.overlap_network_first[b] <= local.overlap_network_last[a]
    ]
  ])

  vip_number           = sum([for i, octet in split(".", var.vip_address) : tonumber(octet) * pow(256, 3 - i)])
  vip_in_client_subnet = local.vip_number >= local.network_first["client"] && local.vip_number <= local.network_last["client"]
  service_ip           = { for name, node in local.nodes : name => cidrhost(local.networks[node.zone].cidr, node.host_suffix) if node.role != "load_balancers" }
  client_ip            = { for name, node in local.nodes : name => cidrhost(local.networks["client"].cidr, node.client_suffix) if node.role == "load_balancers" }
  management_ip        = { for name, node in local.nodes : name => cidrhost(var.management_subnet, node.management_suffix) }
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
  management_mac = {
    for name, node in local.nodes : name => format("52:54:00:01:00:%02x", node.management_suffix)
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

resource "libvirt_network" "management" {
  name      = "${var.cluster_name}-management"
  autostart = true
  forward   = { mode = "route" }
  bridge    = { name = "pg-ha-mgmt" }
  ips       = [{ address = local.management_gateway, prefix = tonumber(split("/", var.management_subnet)[1]) }]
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

resource "terraform_data" "guest_bootstrap" {
  for_each = local.nodes

  input = {
    disk_path = libvirt_volume.disk[each.key].path
  }

  triggers_replace = {
    base_image_identifier  = var.ubuntu_image
    base_image_volume_id   = libvirt_volume.ubuntu_base.id
    management_ip          = local.management_ip[each.key]
    management_prefix      = tonumber(split("/", var.management_subnet)[1])
    management_mac         = local.management_mac[each.key]
    public_key_fingerprint = filesha256(pathexpand(var.ssh_public_key_file))
    helper_digest          = filesha256("${path.module}/../scripts/prepare_guest_image.py")
  }

  provisioner "local-exec" {
    command = "python3 \"$HELPER\" --disk \"$DISK\" --management-ip \"$MANAGEMENT_IP\" --management-prefix \"$MANAGEMENT_PREFIX\" --management-mac \"$MANAGEMENT_MAC\" --management-interface \"$MANAGEMENT_INTERFACE\" --public-key \"$PUBLIC_KEY\""
    environment = {
      HELPER               = "${path.module}/../scripts/prepare_guest_image.py"
      DISK                 = self.input.disk_path
      MANAGEMENT_IP        = local.management_ip[each.key]
      MANAGEMENT_PREFIX    = tostring(tonumber(split("/", var.management_subnet)[1]))
      MANAGEMENT_MAC       = local.management_mac[each.key]
      MANAGEMENT_INTERFACE = "mgmt0"
      PUBLIC_KEY           = pathexpand(var.ssh_public_key_file)
    }
  }
}

resource "libvirt_domain" "node" {
  for_each   = local.nodes
  name       = "${var.cluster_name}-${each.key}"
  type       = "kvm"
  os         = { type = "hvm" }
  memory     = each.value.memory * 1024
  vcpu       = each.value.cpus
  running    = true
  autostart  = true
  depends_on = [terraform_data.guest_bootstrap]

  lifecycle {
    replace_triggered_by = [terraform_data.guest_bootstrap[each.key]]
  }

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
      { device = "disk", driver = { name = "qemu", type = "qcow2" }, source = { volume = { pool = libvirt_pool.lab.name, volume = libvirt_volume.disk[each.key].name } }, target = { dev = "vda", bus = "virtio" } },
    ]
    interfaces = [
      { model = { type = "virtio" }, source = { network = { network = libvirt_network.management.name } }, mac = { address = local.management_mac[each.key] } },
      { model = { type = "virtio" }, source = { network = { network = libvirt_network.lab[local.node_network[each.key]].name } }, mac = { address = local.mac[each.key] } },
    ]
  }
}
