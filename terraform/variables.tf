variable "cluster_name" {
  description = "Prefix used for Multipass instance names and Patroni scope."
  type        = string
  default     = "pg-ha"

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{1,20}$", var.cluster_name))
    error_message = "cluster_name must be 2-21 lowercase letters, digits, or hyphens and start with a letter."
  }
}

variable "ubuntu_image" {
  description = "Multipass Ubuntu image alias for the guest VMs."
  type        = string
  default     = "24.04"
}

variable "ssh_public_key_file" {
  description = "Host public key injected into the Ubuntu guest account."
  type        = string
  default     = "~/.ssh/id_rsa.pub"
}

variable "ssh_private_key_file" {
  description = "Host private key Ansible uses to connect to the guests."
  type        = string
  default     = "~/.ssh/id_rsa"
}

variable "lab_subnet" {
  description = "IPv4 subnet used by the Multipass guests."
  type        = string
  default     = "10.97.0.0/24"

  validation {
    condition     = can(cidrnetmask(var.lab_subnet))
    error_message = "lab_subnet must be a valid IPv4 CIDR."
  }
}

variable "vip_address" {
  description = "Unused IPv4 address, reserved outside the Multipass DHCP pool."
  type        = string

  validation {
    condition = can(cidrnetmask("${var.vip_address}/32")) && (
      cidrhost("${var.vip_address}/${var.vip_prefix}", 0) == cidrhost(var.lab_subnet, 0)
    )
    error_message = "vip_address must be IPv4 and belong to lab_subnet using vip_prefix."
  }
}

variable "vip_prefix" {
  description = "Prefix length for the Keepalived virtual IP."
  type        = number
  default     = 24

  validation {
    condition     = var.vip_prefix >= 1 && var.vip_prefix <= 32
    error_message = "vip_prefix must be between 1 and 32."
  }
}
