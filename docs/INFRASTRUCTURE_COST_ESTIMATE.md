# Infrastructure Cost Estimate (AWS `ap-south-1` Mumbai)

**Date:** 2026-12-25 · **Currency:** USD/month (approx. INR at ₹85/USD) · **Status:** Planning estimate only — **no paid cloud resources have been provisioned**.

## 1. Monthly Cloud Cost Tiers (Fixed + Estimated Usage)

| Component | Small Pilot (1–3 schools, ≤2k students) | Growing (10–25 schools, ≤15k students) | Multi-School SaaS (100+ schools, ≤100k students) |
|---|---|---|---|
| **Compute (ECS Fargate: API, Worker, Web)** | \$45 (3× 0.5 vCPU / 1 GB) | \$135 (6× 1 vCPU / 2 GB, Multi-AZ) | \$420 (autoscaled 2–4 vCPU tasks) |
| **Database (RDS PostgreSQL 17, gp3)** | \$55 (`db.t4g.medium` Single-AZ, 50 GB) | \$145 (`db.t4g.medium` Multi-AZ, 100 GB) | \$520 (`db.r6g.large` Multi-AZ + Read Replica, 500 GB) |
| **Redis (ElastiCache Redis 7 TLS)** | \$15 (`cache.t4g.micro`) | \$45 (`cache.t4g.small` Multi-AZ) | \$160 (`cache.r6g.large` Multi-AZ) |
| **Object Storage (S3 + KMS)** | \$3 (50 GB) | \$15 (300 GB) | \$65 (2 TB) |
| **ALB + WAFv2 + NAT Gateway** | \$58 (ALB \$18 + WAF \$10 + 1 NAT \$30) | \$65 (ALB + WAF + NAT) | \$115 (Multi-AZ NAT + WAF rules) |
| **Backups, CloudWatch Logs, ECR, Secrets, KMS** | \$18 | \$42 | \$120 |
| **ClamAV Scanner Sidecar / Task** | \$18 (0.5 vCPU / 2 GB) | \$36 (1 vCPU / 2 GB) | \$72 (2 tasks) |
| **Domain (Route 53) + ACM TLS** | \$1 (ACM free) | \$2 | \$5 |
| **Estimated Cloud Subtotal** | **~\$213 / mo (~₹18,100)** | **~\$485 / mo (~₹41,200)** | **~\$1,477 / mo (~₹1,25,500)** |

## 2. Variable Messaging & Payment Gateway Costs (Separate)

- **SMS (MSG91 India DLT):** ~₹0.15–₹0.25 per SMS (OTP + opted-in notices; protected by `SCHOOLOS_SMS_DAILY_BUDGET`).
- **WhatsApp (Meta Cloud API India Utility):** ~₹0.12–₹0.15 per utility conversation (opt-in only).
- **Email (Amazon SES):** \$0.10 per 1,000 emails.
- **Payments (Razorpay):** Standard merchant MDR (~2% on cards/wallets, 0% on standard UPI per NPCI/Razorpay schedule), settled directly to each school's merchant account.

## 3. Assumptions
- Prices reflect standard AWS `ap-south-1` on-demand rates (Savings Plans / Reserved Instances reduce compute & RDS by 25–35%).
- Bandwidth assumes ~100 GB/mo (pilot), 500 GB/mo (growing), and 2 TB/mo (SaaS) egress.
