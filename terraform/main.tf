locals {
  nodes = {
    pg1 = {
      role   = "database"
      cpus   = 1
      memory = "1536MiB"
    }
    pg2 = {
      role   = "database"
      cpus   = 1
      memory = "1536MiB"
    }
    pg3 = {
      role   = "database"
      cpus   = 1
      memory = "1536MiB"
    }
    etcd1 = {
      role   = "etcd"
      cpus   = 1
      memory = "768MiB"
    }
    etcd2 = {
      role   = "etcd"
      cpus   = 1
      memory = "768MiB"
    }
    etcd3 = {
      role   = "etcd"
      cpus   = 1
      memory = "768MiB"
    }
    lb1 = {
      role   = "load_balancers"
      cpus   = 1
      memory = "512MiB"
    }
    lb2 = {
      role   = "load_balancers"
      cpus   = 1
      memory = "512MiB"
    }
  }

  total_vcpus = sum([for node in values(local.nodes) : node.cpus])
  total_memory_mib = sum([
    3 * 1536,
    3 * 768,
    2 * 512,
  ])
}

resource "local_file" "cloud_init" {
  for_each = local.nodes

  filename = "${path.module}/.generated/cloud-init-${each.key}.yaml"
  content = templatefile("${path.module}/cloud-init.yaml.tftpl", {
    ssh_public_key = trimspace(file(pathexpand(var.ssh_public_key_file)))
  })
  file_permission = "0600"
}

resource "multipass_instance" "node" {
  for_each = local.nodes

  name           = "${var.cluster_name}-${each.key}"
  image          = var.ubuntu_image
  cpus           = each.value.cpus
  memory         = each.value.memory
  disk           = "20GiB"
  cloudinit_file = local_file.cloud_init[each.key].filename

  lifecycle {
    precondition {
      condition     = local.total_vcpus <= 8
      error_message = "The lab exceeds its approved 8-vCPU guest budget."
    }
    precondition {
      condition     = local.total_memory_mib <= 8192
      error_message = "The lab exceeds its approved 8-GiB guest memory budget."
    }
  }
}
