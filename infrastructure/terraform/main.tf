# SchoolOS AWS Production Infrastructure (ap-south-1 Mumbai)
# Blueprint IaC — do NOT apply without explicit cloud spend & production approval.

terraform {
  required_version = ">= 1.9.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.80"
    }
  }
}

provider "aws" {
  region = var.aws_region
  default_tags {
    tags = {
      Project     = "SchoolOS"
      Environment = var.environment
      ManagedBy   = "Terraform"
    }
  }
}

# ---- KMS Customer Managed Key (RDS, S3, Secrets, CloudWatch Logs) ------------------------------
resource "aws_kms_key" "schoolos" {
  description             = "SchoolOS ${var.environment} data encryption key"
  deletion_window_in_days = 30
  enable_key_rotation     = true
}

resource "aws_kms_alias" "schoolos" {
  name          = "alias/schoolos-${var.environment}"
  target_key_id = aws_kms_key.schoolos.key_id
}

# ---- Private VPC Networking --------------------------------------------------------------------
resource "aws_vpc" "main" {
  cidr_block           = var.vpc_cidr
  enable_dns_hostnames = true
  enable_dns_support   = true
  tags                 = { Name = "schoolos-${var.environment}-vpc" }
}

resource "aws_subnet" "private_a" {
  vpc_id            = aws_vpc.main.id
  cidr_block        = cidrsubnet(var.vpc_cidr, 4, 1)
  availability_zone = "${var.aws_region}a"
  tags              = { Name = "schoolos-${var.environment}-private-a" }
}

resource "aws_subnet" "private_b" {
  vpc_id            = aws_vpc.main.id
  cidr_block        = cidrsubnet(var.vpc_cidr, 4, 2)
  availability_zone = "${var.aws_region}b"
  tags              = { Name = "schoolos-${var.environment}-private-b" }
}

# ---- Encrypted Private S3 Bucket for Attachments & Backups -------------------------------------
resource "aws_s3_bucket" "attachments" {
  bucket = "schoolos-${var.environment}-attachments-${var.account_suffix}"
}

resource "aws_s3_bucket_public_access_block" "attachments" {
  bucket                  = aws_s3_bucket.attachments.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_versioning" "attachments" {
  bucket = aws_s3_bucket.attachments.id
  versioning_configuration { status = "Enabled" }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "attachments" {
  bucket = aws_s3_bucket.attachments.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm     = "aws:kms"
      kms_master_key_id = aws_kms_key.schoolos.arn
    }
    bucket_key_enabled = true
  }
}

# ---- Managed PostgreSQL 17 (RDS) with Automated Backups & PITR ---------------------------------
resource "aws_db_subnet_group" "postgres" {
  name       = "schoolos-${var.environment}-db-subnets"
  subnet_ids = [aws_subnet.private_a.id, aws_subnet.private_b.id]
}

resource "aws_security_group" "postgres" {
  name        = "schoolos-${var.environment}-pg-sg"
  description = "Restrict PostgreSQL 5432 to ECS application security group only"
  vpc_id      = aws_vpc.main.id
}

resource "aws_db_instance" "postgres" {
  identifier                      = "schoolos-${var.environment}-pg"
  engine                          = "postgres"
  engine_version                  = "17"
  instance_class                  = var.db_instance_class
  allocated_storage               = var.db_allocated_storage_gb
  max_allocated_storage           = var.db_max_storage_gb
  storage_type                    = "gp3"
  storage_encrypted               = true
  kms_key_id                      = aws_kms_key.schoolos.arn
  db_name                         = "schoolos"
  username                        = "schoolos"
  manage_master_user_password     = true
  master_user_secret_kms_key_id   = aws_kms_key.schoolos.key_id
  multi_az                        = var.environment == "production"
  publicly_accessible             = false
  db_subnet_group_name            = aws_db_subnet_group.postgres.name
  vpc_security_group_ids          = [aws_security_group.postgres.id]
  backup_retention_period         = var.environment == "production" ? 30 : 7
  deletion_protection             = var.environment == "production"
  skip_final_snapshot             = var.environment != "production"
  final_snapshot_identifier       = var.environment == "production" ? "schoolos-prod-final" : null
  auto_minor_version_upgrade      = true
  performance_insights_enabled    = true
  performance_insights_kms_key_id = aws_kms_key.schoolos.arn
}

# ---- Secrets Manager (Application Root Secret & Provider Credentials) --------------------------
resource "aws_secretsmanager_secret" "app_secrets" {
  name                    = "schoolos/${var.environment}/app"
  kms_key_id              = aws_kms_key.schoolos.arn
  recovery_window_in_days = 30
}

# ---- CloudWatch Log Groups (Encrypted, 90-day retention) ---------------------------------------
resource "aws_cloudwatch_log_group" "api" {
  name              = "/schoolos/${var.environment}/api"
  retention_in_days = var.environment == "production" ? 90 : 30
  kms_key_id        = aws_kms_key.schoolos.arn
}

# ---- Container Registry (ECR with scan-on-push) ------------------------------------------------
resource "aws_ecr_repository" "api" {
  name                 = "schoolos-${var.environment}-api"
  image_tag_mutability = "IMMUTABLE"
  image_scanning_configuration { scan_on_push = true }
  encryption_configuration {
    encryption_type = "KMS"
    kms_key         = aws_kms_key.schoolos.arn
  }
}

resource "aws_ecr_repository" "web" {
  name                 = "schoolos-${var.environment}-web"
  image_tag_mutability = "IMMUTABLE"
  image_scanning_configuration { scan_on_push = true }
  encryption_configuration {
    encryption_type = "KMS"
    kms_key         = aws_kms_key.schoolos.arn
  }
}
