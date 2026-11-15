variable "cluster_name" {
  type        = string
  description = "Prefix used for guest names and the Patroni scope."
  default     = "pg-ha"
}

variable "libvirt_uri" {
  type        = string
  description = "Libvirt connection URI."
  default     = "qemu:///system"
}

variable "ubuntu_image" {
  type        = string
  description = "Pinned Ubuntu 24.04 cloud image URL."
  default     = "https://cloud-images.ubuntu.com/releases/noble/release-20261017/ubuntu-24.04-server-cloudimg-amd64.img"
}

variable "ssh_public_key_file" {
  type        = string
  description = "Host public key injected into guests."
  default     = "~/.ssh/id_rsa.pub"
}

variable "ssh_private_key_file" {
  type        = string
  description = "Private key used by Ansible."
  default     = "~/.ssh/id_rsa"
}

variable "client_subnet" {
  type    = string
  default = "10.99.0.0/24"
  validation {
    condition     = can(cidrnetmask(var.client_subnet))
    error_message = "client_subnet must be a valid IPv4 CIDR."
  }
}

variable "management_subnet" {
  type    = string
  default = "10.98.0.0/24"
  validation {
    condition     = can(cidrnetmask(var.management_subnet))
    error_message = "management_subnet must be a valid IPv4 CIDR."
  }
}

variable "zone_a_subnet" {
  type    = string
  default = "10.101.0.0/24"
  validation {
    condition     = can(cidrnetmask(var.zone_a_subnet))
    error_message = "zone_a_subnet must be a valid IPv4 CIDR."
  }
}

variable "zone_b_subnet" {
  type    = string
  default = "10.102.0.0/24"
  validation {
    condition     = can(cidrnetmask(var.zone_b_subnet))
    error_message = "zone_b_subnet must be a valid IPv4 CIDR."
  }
}

variable "zone_c_subnet" {
  type    = string
  default = "10.103.0.0/24"
  validation {
    condition     = can(cidrnetmask(var.zone_c_subnet))
    error_message = "zone_c_subnet must be a valid IPv4 CIDR."
  }
}

variable "vip_address" {
  type        = string
  description = "Keepalived VIP on client_subnet; must not equal a guest address."
  default     = "10.99.0.10"
  validation {
    condition     = can(cidrhost("${var.vip_address}/32", 0))
    error_message = "vip_address must be a valid IPv4 address."
  }
}

variable "libvirt_image_dir" {
  description = "Directory for PostgreSQL HA VM images"
  type        = string
  default     = "/mnt/vm-storage/pg-ha"
}
