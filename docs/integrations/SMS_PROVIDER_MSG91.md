# SMS Provider: MSG91 (India)

**Status:** Implemented in P1 (TD-018). The development provider is the default and is what every test and the E2E run use.
**Production SMS has NOT been verified.** No MSG91 credentials, DLT registration or approved template exist yet, so no real SMS has been sent. The adapter is verified only against MSG91's published contract using a mocked HTTP transport (15 tests). Do not describe production SMS as working until the staging check in §6 has passed.

## 1. Decision

- **MSG91** is the initial SMS provider, chosen for India-focused delivery and DLT support.
- All sending goes through a **provider-neutral interface** (`SmsProvider`), so other providers (Gupshup, Kaleyra, Twilio, AWS SNS / Pinpoint, …) can be added with a new adapter and a template mapping. Business code never imports MSG91.
- **SchoolOS generates and verifies OTPs itself.** MSG91 is only a delivery channel (Flow / template API), not the OTP authority. Expiry, attempt counting, rate limits and audit stay under our control.
- SMS delivery stays in **development mode** until production credentials and DLT approvals exist. Production and staging **refuse to start** with the development provider.

## 2. Code

| File | Purpose |
|---|---|
| `apps/api/app/integrations/sms/base.py` | `SmsMessage` (`to_e164`, `template_key`, `variables` (excluded from `repr`), `purpose`, `correlation_id`), `SmsSendResult` (`accepted`, `provider`, `provider_message_id`, normalised `error_code`, `safe_to_retry`), `SmsProvider` protocol |
| `apps/api/app/integrations/sms/development.py` | `DevelopmentSmsProvider`: sends nothing; stores the message in a Redis outbox (10-minute TTL) readable only via `GET /api/v1/dev/outbox/sms?phone=…`, which is mounted **only** when `SCHOOLOS_ENVIRONMENT` is `development` or `test`. Logs only the masked number and template key |
| `apps/api/app/integrations/sms/msg91.py` | `Msg91SmsProvider`: the v5 Flow request below |
| `apps/api/app/integrations/sms/factory.py` | Chooses the provider from `SCHOOLOS_SMS_PROVIDER` |
| `apps/api/tests/test_sms_provider.py` | 15 tests: exact request (URL, headers, body), success parsing, error classification, retry policy, unmapped template, no OTP/auth key in logs or `repr`, production config refusals |

### Request contract (verified against the official reference)

Source: MSG91 API reference, "Send SMS" (`https://docs.msg91.com/sms/send-sms`), retrieved 2026-12-14 from the page's published data (endpoint, headers, body schema and sample response).

```http
POST https://control.msg91.com/api/v5/flow
authkey: <SCHOOLOS_MSG91_AUTH_KEY>
accept: application/json
content-type: application/json

{
  "template_id": "<MSG91 template/flow id for parent_login_otp>",
  "short_url": "0",
  "CRQID": "<our correlation id, echoed in MSG91 delivery reports>",
  "recipients": [{ "mobiles": "91XXXXXXXXXX", "otp": "<6 digits>" }]
}
```

Success: HTTP 200 `{"type": "success", "message": "<request id>"}`. Variable names are **case-sensitive** and must match `##otp##` in the template configured in the MSG91 panel (MSG91 uses `##var##` in its template; DLT uses `{#var#}`, see §3).

### Behaviour

| Concern | Behaviour |
|---|---|
| When sent | After `POST /api/v1/auth/otp/request` returns 202, as a FastAPI background task, so response timing does not reveal whether the number is registered. Unregistered numbers get an identical response and **no SMS** |
| Timeouts | Connect 3 s, total `SCHOOLOS_MSG91_TIMEOUT_SECONDS` (default 8 s) |
| Retries | One retry **only** if the connection could not be established. Read timeouts and 5xx are **not** retried, because MSG91 may already have accepted the message; the user can resend after the 60 s cooldown |
| Error mapping | `auth_failed`, `rate_limited`, `provider_unavailable`, `template_rejected`, `invalid_number`, `unknown` |
| Logging | Masked number, template key, correlation id, status and our error code only. Never the OTP, the auth key, or MSG91's response text (which may echo the number) |
| Unmapped template | Refused before any HTTP call (`template_rejected`) |

## 3. Configuration

None of these values are committed. In production they come from AWS Secrets Manager / task environment.

| Variable | Example (placeholder) | Secret | Notes |
|---|---|---|---|
| `SCHOOLOS_SMS_PROVIDER` | `development` \| `msg91` | no | Default `development`; refused in production/staging |
| `SCHOOLOS_MSG91_AUTH_KEY` | *(Secrets Manager)* | **yes** | Required when the provider is `msg91` |
| `SCHOOLOS_MSG91_TEMPLATES` | `{"parent_login_otp": "<template id>"}` | no | JSON map of our template keys to MSG91 template ids; `parent_login_otp` is required |
| `SCHOOLOS_MSG91_SENDER_ID` | `SCHLOS` | no | Documentation and operator reference; the sender is bound to the template in the MSG91 panel |
| `SCHOOLOS_MSG91_BASE_URL` | `https://control.msg91.com` | no | Override only for testing |
| `SCHOOLOS_MSG91_TIMEOUT_SECONDS` | `8` | no | |
| `SCHOOLOS_SMS_ALLOWED_COUNTRY_CODES` | `["91"]` | no | Spend guard (TD-029, `app/integrations/sms/guard.py`): messages to other country codes are never sent, and such parents can't be added |
| `SCHOOLOS_SMS_HOURLY_BUDGET` | `500` | no | Global cap on messages per hour across all schools; over-budget messages are refused, audited `denied` and logged `sms_guard_refused` |
| `SCHOOLOS_SMS_DAILY_BUDGET` | `3000` | no | Global cap per 24 h; size to the pilot and alert on refusals |

The DLT Entity (PE) ID and DLT template ID are entered in the MSG91 panel (§4), not in SchoolOS.

## 4. India DLT requirements (TRAI TCCCPR 2018 and later directions)

Every business SMS to Indian numbers is scrubbed against the **Distributed Ledger Technology (DLT)** registry run by telecom operators. Unregistered traffic is blocked.

| Step | Who | What |
|---|---|---|
| 1. Principal Entity (PE) registration | SchoolOS (the business sending the SMS) | Register on an operator DLT portal (e.g. Jio, Airtel, Vi, BSNL) with company documents. Receive a **PE ID (Entity ID)** |
| 2. Header (Sender ID) | SchoolOS | Register a **6-character header**, e.g. `SCHLOS`, for transactional/service traffic. It must relate to the brand name |
| 3. Content templates | SchoolOS | Register each message text with variables written as **`{#var#}`**. Each variable must carry a **descriptive pre-tag from TRAI's approved list** (TRAI direction of 18 Nov 2025). Keep variables to the minimum (TRAI earlier directed at most two per template; confirm the current limit at registration). Choose the correct category (service-implicit for OTP and transactional notices). Receive a **DLT Template ID** per template |
| 4. URL / call-back whitelisting | SchoolOS | Any URL, APK link or call-back number in a template must be whitelisted on DLT. For URLs with fixed and variable parts, the fixed part is whitelisted (TRAI direction, Aug 2024). Avoid URLs in OTP messages |
| 5. Map in MSG91 | SchoolOS | Add the PE ID and header in the MSG91 panel; create a **Flow** per template and enter the approved DLT Template ID. The text and sender ID must match DLT exactly |
| 6. Test | SchoolOS | Send to test numbers. Common scrubbing errors: missing or invalid template ID; PE ID missing or header not approved |

### Initial template set (to register before the pilot)

| Template key | Draft content (variables shown as pre-tagged `{#var#}`) | Category |
|---|---|---|
| `parent_login_otp` | `{#var#} is your SchoolOS login code. It expires in 5 minutes. Do not share it with anyone. - SchoolOS` | Service implicit (OTP) |
| `absence_alert` *(P2)* | `{#var#} was marked absent today at {#var#}. Please contact the school if this is unexpected. - SchoolOS` | Service implicit |

Templates name **no child data beyond what the purpose needs**. The absence alert may need to use a first name only, or a neutral "Your child", depending on DPDP review.

**Who owns registration in production:** SchoolOS sends as a platform, so SchoolOS registers as the PE with its own header. Per-school headers (a school's own sender ID) are a possible later feature that needs each school's own DLT registration.

### MSG91 Flow / template setup

1. In the MSG91 panel add the PE ID and approved header (sender ID).
2. Create the SMS template with exactly the DLT-approved text, using `##otp##` where DLT has `{#var#}`, and enter the **DLT Template ID**.
3. Copy the MSG91 template id into `SCHOOLOS_MSG91_TEMPLATES` under `parent_login_otp`.
4. **URL whitelisting:** the OTP template contains no URL or call-back number. If one is ever added, whitelist it on DLT first, and keep `short_url` at `"0"` unless MSG91 short links are also whitelisted.
5. **API security:** enable IP allow-listing for the auth key where MSG91 supports it (the NAT gateway egress IPs of the API), and set spend/volume alerts.

## 5. Pre-production checklist

- [ ] Company PE registration on a DLT portal; PE ID recorded
- [ ] Header `SCHLOS` (or the chosen 6-character ID) approved
- [ ] `parent_login_otp` template approved; DLT Template ID recorded
- [ ] MSG91 account created and KYC complete; PE ID and header added; template created and mapped to the DLT Template ID
- [ ] Auth key stored in AWS Secrets Manager, scoped to the API task role; never in code, `.env` files in Git, logs or tickets
- [ ] IP allow-listing on the auth key; spend and volume alerts configured
- [ ] Data processing agreement with MSG91 (DPDP processor obligations)
- [ ] `SCHOOLOS_SMS_PROVIDER=msg91`, `SCHOOLOS_MSG91_TEMPLATES` set in staging
- [ ] **Staging provider test (§6) passed and recorded** — only then switch production

## 6. Staging verification (required before claiming production SMS works)

1. Deploy to staging with the MSG91 variables set. Startup fails fast if the key or the `parent_login_otp` mapping is missing.
2. Register a test parent with a team member's phone and call `POST /api/v1/auth/otp/request`.
3. Confirm: the log line `msg91_accepted` with a `provider_message_id`; the SMS arrives with the approved text and header; the code signs in once and fails on reuse.
4. Check the MSG91 delivery report for the `CRQID` correlation id.
5. Record date, tester and message id in `docs/TESTING_REPORT.md`.

## Sources

- MSG91 API reference: [Send SMS (v5 flow)](https://docs.msg91.com/sms/send-sms) — request contract implemented in `msg91.py`
- MSG91 Help: [DLT Debugging Checklist](https://msg91.com/help/dlt-debugging-checklist) · [Map approved DLT Template ID with Flow ID](https://msg91.com/help/map-approved-dlt-template-id-with-respective-flow-id-on-msg91-panel) · [DLT key points for B2B platforms](https://msg91.com/help/MSG91/dlt-key-points-for-b2b-platforms) · [Flow](https://msg91.com/help/flow)
- TRAI: [Direction, 18 Nov 2025 (variable pre-tagging)](https://trai.gov.in/sites/default/files/2025-11/Directions_18112025_0.PDF) · [Press release No. 133 of 2025](https://trai.gov.in/sites/default/files/2025-11/PR_No.133_of_2025.PDF) · [Direction, 20 Aug 2024 (URL whitelisting)](https://trai.gov.in/sites/default/files/Direction_20082024.pdf)
- Secondary: [WebEngage: TRAI DLT regulations](https://docs.webengage.com/docs/trai-sms-dlt-regulations-india)

