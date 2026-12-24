# WhatsApp Provider Integration — Meta WhatsApp Cloud API

**Implementation:** `apps/api/app/integrations/whatsapp.py`  
**Tests:** `apps/api/tests/test_m4_providers.py`

## 1. Verification Status

| Mode | Status | Evidence |
|---|---|---|
| `development` | ✅ Verified | Writes to Redis dev outbox; zero real WhatsApp messages sent |
| `disabled` | ✅ Verified | Refuses WhatsApp sends cleanly |
| `cloud` (Meta WhatsApp Cloud API) | 🧪 Contract-tested against mocked HTTP transport only | `test_m4_providers.py` verifies Graph API request shape, Bearer auth, template-only payloads, country allowlist, opt-in enforcement, and `X-Hub-Signature-256` webhook verification. **Not exercised against a live Meta Business account.** |

## 2. Official Integration Approach & Safety Rules

- Uses **only** Meta's official **WhatsApp Cloud API** (`POST https://graph.facebook.com/{version}/{phone_number_id}/messages`). Unofficial WhatsApp Web automation or third-party scraping libraries are strictly prohibited.
- **Approved templates only:** Free-form text messages are not supported by the adapter. Every message sends a versioned, pre-approved Meta `template` with allowlisted body parameters (`school` only).
- **Parent opt-in consent required:** Messages are sent only to verified parent phone numbers with explicit `contact_preferences.whatsapp_opt_in = true`. Marketing messages are not sent.
- **Country & spend controls:** Enforces `SCHOOLOS_SMS_ALLOWED_COUNTRY_CODES` (default `["91"]`) and per-person daily limits.
- **Webhook verification:** Delivery/failure status callbacks (`POST /api/v1/webhooks/communication/whatsapp`) verify `X-Hub-Signature-256` (`sha256=<hex HMAC-SHA256>` over exact raw bytes with `SCHOOLOS_WHATSAPP_APP_SECRET`) using constant-time comparison.

## 3. Configuration Variables

| Variable | Notes |
|---|---|
| `SCHOOLOS_WHATSAPP_PROVIDER` | `development` (refused in production), `disabled`, or `cloud` |
| `SCHOOLOS_WHATSAPP_PHONE_NUMBER_ID` | Meta Business phone number ID |
| `SCHOOLOS_WHATSAPP_ACCESS_TOKEN` | Permanent System User token (from secret manager) |
| `SCHOOLOS_WHATSAPP_APP_SECRET` | Meta App Secret for `X-Hub-Signature-256` verification |
| `SCHOOLOS_WHATSAPP_TEMPLATES` | JSON map of SchoolOS template keys to Meta-approved template names |

## 4. Production Prerequisites

Before setting `SCHOOLOS_WHATSAPP_PROVIDER=cloud`:
- Complete Meta Business verification and register a dedicated sender phone number.
- Submit and obtain Utility-category approval for all 6 SchoolOS templates (`fee_invoice`, `fee_reminder`, `payment_update`, `announcement`, `academic_update`, `school_message`).
- Configure webhook subscription in Meta Developer Console pointing to `https://<api>/api/v1/webhooks/communication/whatsapp`.
- Complete live test delivery and status-callback verification in staging.
