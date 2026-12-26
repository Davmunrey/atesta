# Production and staging on OVHcloud, inside the EU (eu-hosting spec, ADR-022). Providers are pinned exactly,
# as in the AWS code. Credentials come from the environment only: OVH_* and OS_* for the
# providers, AWS_* for the state bucket's own user.

terraform {
  required_version = ">= 1.13.12"

  required_providers {
    ovh = {
      source  = "ovh/ovh"
      version = "= 2.27.0"
    }
    openstack = {
      source  = "terraform-provider-openstack/openstack"
      version = "= 3.6.0"
    }
  }

  # bucket and region come from -backend-config, like the AWS environments.
  backend "s3" {
    key                         = "ovh/terraform.tfstate"
    use_lockfile                = true
    skip_credentials_validation = true
    skip_region_validation      = true
    skip_requesting_account_id  = true
    skip_s3_checksum            = true
  }

  # The state holds the S3 users' secret keys, so it is encrypted before it leaves the machine
  # that runs tofu, whatever the bucket does. `enforced` refuses to read or write it in clear.
  # Losing the passphrase loses the state: docs/runbooks/deploy-ovh.md, "The state passphrase".
  encryption {
    key_provider "pbkdf2" "state" {
      passphrase               = var.state_passphrase
      encrypted_metadata_alias = "atesta-ovh"
    }
    method "aes_gcm" "state" {
      keys = key_provider.pbkdf2.state
    }
    state {
      method   = method.aes_gcm.state
      enforced = true
    }
    plan {
      method   = method.aes_gcm.state
      enforced = true
    }
  }
}

provider "ovh" {
  endpoint = "ovh-eu"
}

provider "openstack" {
  auth_url = "https://auth.cloud.ovh.net/v3"
  region   = var.compute_region
}
