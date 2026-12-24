# Email Provider Integration — Amazon SES (v2)

**Implementation:** `apps/api/app/integrations/email/__init__.py`, `apps/api/app/integrations/email/ses.py`  
**Tests:** `apps/api/tests/test_m4_providers.py`

## 1. Verification Status

| Mode | Status | Evidence |
|---|---|---|
| `development` | ✅ Verified | Writes to Redis dev outbox; zero real emails sent; used in API tests and E2E |
| `disabled` | ✅ Verified | Displays one-time activation/invite links to admins in UI; sends nothing |
| `ses` (Amazon SES API v2 + SNS) | 🧪 Contract-tested against mocked HTTP transport & test X.509 cert only | `test_m4_providers.py` verifies AWS SigV4 signing, request JSON, `MessageId` parsing, and SNS RSA/X.509 bounce/delivery signature verification. **Not exercised against a live AWS account.** |

## 2. Protocol Contract (Checked 2026-12-16)

- **Endpoint:** `POST https://email.{region}.amazonaws.com/v2/email/outbound-emails`
- **Authentication:** AWS Signature Version 4 (`AWS4-HMAC-SHA256`) implemented directly in `ses.py` without requiring `boto3`.
- **Response:** `{"MessageId": "..."}` stored as `message_deliveries.provider_message_id`.
- **Delivery / Bounce / Complaint Webhooks (Amazon SNS):**
  - `verify_sns()` validates `SigningCertURL` host (`^sns\.[a-z0-9-]+\.amazonaws\.com$`), verifies the `TopicArn` matches `SCHOOLOS_SES_SNS_TOPIC_ARN`, fetches/caches the X.509 certificate, and verifies the RSA-SHA1/SHA256 signature over the canonical SNS string-to-sign.
  - Updates `message_deliveries` to `delivered` or `bounced`.

## 3. Configuration Variables

| Variable | Notes |
|---|---|
| `SCHOOLOS_EMAIL_PROVIDER` | `development` (refused in production), `disabled`, or `ses` |
| `SCHOOLOS_SES_REGION` | e.g., `ap-south-1` |
| `SCHOOLOS_SES_ACCESS_KEY_ID` | IAM user/role with `ses:SendEmail` only |
| `SCHOOLOS_SES_SECRET_ACCESS_KEY` | Stored in secret manager; never committed |
| `SCHOOLOS_SES_FROM_ADDRESS` | Verified domain identity in SES |
| `SCHOOLOS_SES_CONFIGURATION_SET` | Optional SES configuration set routing events to SNS |
| `SCHOOLOS_SES_SNS_TOPIC_ARN` | Expected SNS topic ARN for bounce/delivery callbacks |

## 4. Production Prerequisites

Before setting `SCHOOLOS_EMAIL_PROVIDER=ses` in production:
- Verify sender domain (SPF, DKIM, DMARC) in Amazon SES and move out of SES Sandbox.
- Configure SNS event destination pointing to `POST /api/v1/webhooks/communication/ses`.
- Execute live staging delivery, hard-bounce, and complaint verification tests.
