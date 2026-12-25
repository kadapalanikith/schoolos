variable "aws_region" {
  type        = string
  default     = "ap-south-1"
  description = "Primary AWS region (Mumbai, India)."
}

variable "environment" {
  type        = string
  description = "Deployment environment: staging or production."
  validation {
    condition     = contains(["staging", "production"], var.environment)
    error_message = "Environment must be staging or production."
  }
}

variable "account_suffix" {
  type        = string
  description = "Globally unique suffix for S3 bucket names."
}

variable "vpc_cidr" {
  type    = string
  default = "10.42.0.0/16"
}

variable "db_instance_class" {
  type    = string
  default = "db.t4g.medium"
}

variable "db_allocated_storage_gb" {
  type    = number
  default = 50
}

variable "db_max_storage_gb" {
  type    = number
  default = 200
}
