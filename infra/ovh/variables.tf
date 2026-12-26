variable "state_passphrase" {
  description = "Encrypts the state and plan files. TF_VAR_state_passphrase, never a file."
  type        = string
  sensitive   = true
  validation {
    condition     = length(var.state_passphrase) >= 40
    error_message = "Use at least 40 random characters."
  }
}

variable "environment" {
  description = "prod, or staging: made to try a version and deleted afterwards. Each in its own Public Cloud project, with its own state and passphrase."
  type        = string
  default     = "prod"
  validation {
    condition     = contains(["prod", "staging"], var.environment)
    error_message = "Use prod or staging."
  }
}

variable "servers" {
  description = "Whether the servers exist. A server that is switched off costs the same, so staging deletes them; its buckets and keys stay."
  type        = bool
  default     = true
  validation {
    condition     = var.servers || var.environment == "staging"
    error_message = "Only staging can be without servers."
  }
}

variable "project_id" {
  description = "Public Cloud project id (OVH calls it service name)."
  type        = string
}

variable "compute_region" {
  description = "Region of the servers. Only the countries the ENS certificate covers and the EU: France, Germany, Poland."
  type        = string
  default     = "GRA11"
  validation {
    condition     = can(regex("^(GRA|SBG|RBX|EU-WEST-PAR|DE|WAW)[0-9]*$", var.compute_region))
    error_message = "Use a region in France, Germany or Poland."
  }
}

variable "storage_region" {
  description = "Region of the evidence bucket."
  type        = string
  default     = "GRA"
  validation {
    condition     = contains(["GRA", "SBG", "RBX", "EU-WEST-PAR", "DE", "WAW"], var.storage_region)
    error_message = "Use a region in France, Germany or Poland."
  }
}

variable "backup_region" {
  description = "Region of the copies of the database and of the evidence: another site than the servers'."
  type        = string
  default     = "DE"
  validation {
    condition     = contains(["GRA", "SBG", "RBX", "EU-WEST-PAR", "DE", "WAW"], var.backup_region)
    error_message = "Use a region in France, Germany or Poland."
  }
  validation {
    condition     = var.backup_region != var.storage_region && !startswith(var.compute_region, var.backup_region)
    error_message = "Backups must be in another region than the servers and the evidence."
  }
}

variable "admin_cidrs" {
  description = "Addresses that may open SSH. No default: never the whole internet."
  type        = list(string)
  validation {
    condition     = length(var.admin_cidrs) > 0 && alltrue([for c in var.admin_cidrs : can(cidrhost(c, 0)) && tonumber(split("/", c)[1]) >= 24])
    error_message = "Give at least one IPv4 range, /24 or smaller."
  }
}

variable "ssh_public_key" {
  type = string
}

variable "image" {
  type    = string
  default = "Debian 13"
}

variable "flavor" {
  description = "Per server. app: web, API, portal and database. jobs: worker, scans and antivirus. Without a value: the cheapest that is enough to start (docs/specs/eu-hosting.md, sizes)."
  type        = object({ app = string, jobs = string })
  default     = null
}

variable "database_gb" {
  type    = number
  default = 30
}

locals {
  name = "atesta-${var.environment}"
  prod = var.environment == "prod"
  # b2-7: 2 cores of its own, 7 GB. d2-8: 4 shared cores, 8 GB. Both can be paid by the month.
  flavor = coalesce(var.flavor, { app = local.prod ? "b2-7" : "d2-8", jobs = "d2-8" })
}

variable "volume_type" {
  description = "Encrypted at rest (LUKS), with a key managed by OVHcloud."
  type        = string
  default     = "high-speed-luks"
  validation {
    condition     = endswith(var.volume_type, "-luks")
    error_message = "The database volume must be an encrypted (-luks) type."
  }
}
