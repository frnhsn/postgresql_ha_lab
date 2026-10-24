locals {
  ansible_hostvars = {
    for name, instance in multipass_instance.node : name => {
      ansible_host                 = instance.ipv4
      ansible_user                 = "ubuntu"
      ansible_ssh_private_key_file = pathexpand(var.ssh_private_key_file)
    }
  }
}

output "ansible_inventory" {
  description = "Ansible inventory for the eight cluster guests."
  value = {
    all = {
      vars = {
        ansible_python_interpreter = "/usr/bin/python3"
        patroni_cluster_name       = var.cluster_name
        lab_subnet                 = var.lab_subnet
        vip_address                = var.vip_address
        vip_prefix                 = var.vip_prefix
      }
      children = {
        database = {
          hosts = {
            for name, hostvars in local.ansible_hostvars : name => hostvars
            if local.nodes[name].role == "database"
          }
        }
        etcd = {
          hosts = {
            for name, hostvars in local.ansible_hostvars : name => hostvars
            if local.nodes[name].role == "etcd"
          }
        }
        load_balancers = {
          hosts = {
            for name, hostvars in local.ansible_hostvars : name => hostvars
            if local.nodes[name].role == "load_balancers"
          }
        }
      }
    }
  }
}

output "resource_budget" {
  description = "Approved VM resource allocation for this lab."
  value = {
    vcpus      = local.total_vcpus
    memory_mib = local.total_memory_mib
  }
}

output "vip_address" {
  description = "Client endpoint managed by Keepalived and HAProxy."
  value       = var.vip_address
}
