# SMS Provider: MSG91 (India)

**Status:** Decision approved 2026-12-14 (TD-018). **Implementation is scheduled for P1. No SMS code exists yet.**

## 1. Decision

- **MSG91** is the initial SMS provider, chosen for India-focused delivery and DLT support.
- All sending goes through a **provider-neutral abstraction**, so other providers (Gupshup, Kaleyra, Twilio, AWS SNS / Pinpoint, …) can be added later without touching business code.
- **SchoolOS generates and verifies OTPs itself.** MSG91 is used only as a delivery channel (Flow / template API), not as the OTP authority. This keeps rate limits, attempt counting, expiry and audit under our control and makes providers interchangeable.
- SMS delivery stays in **development mode** until production credentials and DLT approvals exist.

## 2. Provider abstraction (P1 design)

```python
# apps/api/app/integrations/sms/base.py  (P1)
class SmsMessage(BaseModel):
    to_e164: str                    # +91XXXXXXXXXX
    template_key: str               # e.g. "parent_login_otp" — our key, not the provider's
    variables: dict[str, str]       # values for the DLT template variables
    purpose: Literal["otp", "transactional", "service"]

class SmsSendResult(BaseModel):
    accepted: bool
    provider: str
    provider_message_id: str | None
    error_code: str | None          # normalised: "invalid_number", "template_rejected", "rate_limited", "provider_unavailable"

class SmsProvider(Protocol):
    name: str
    async def send(self, message: SmsMessage) -> SmsSendResult: ...
```

| Implementation | When used | Behaviour |
|---|---|---|
| `DevelopmentSmsProvider` | `SCHOOLOS_SMS_PROVIDER=development` (**default**; the only one allowed outside production unless explicitly configured) | Sends nothing. Writes the message to a **development outbox** (Redis key with a short TTL) readable only through a dev-only endpoint that does not exist in staging or production. The OTP value is **never written to logs**. |
| `Msg91SmsProvider` | `SCHOOLOS_SMS_PROVIDER=msg91` | Calls the MSG91 v5 Flow API with the DLT-mapped flow/template for `template_key`. Credentials come only from environment or Secrets Manager. |
| Future providers | — | Implement the same protocol, plus a template mapping. |

- **Template registry:** a configuration mapping of `template_key → {provider_template_id (MSG91 flow ID), dlt_template_id, variables}` per provider, loaded from config. IDs are not secrets but stay out of code.
- **Delivery runs in the background worker** with retries and backoff for `provider_unavailable`; OTP sends use a short timeout and at most one retry.
- **Startup validation:** in production, `SCHOOLOS_SMS_PROVIDER=development` is **refused**, and `msg91` without an auth key or sender ID is refused (the same pattern as the existing database and CORS validators).

### Configuration (P1, none of these values are committed)

| Variable | Example (placeholder) | Secret |
|---|---|---|
| `SCHOOLOS_SMS_PROVIDER` | `development` \| `msg91` | no |
| `SCHOOLOS_MSG91_AUTH_KEY` | *(Secrets Manager)* | **yes** |
| `SCHOOLOS_MSG91_SENDER_ID` | `SCHLOS` (6 chars, DLT-approved header) | no |
| `SCHOOLOS_MSG91_DLT_ENTITY_ID` | PE ID from the DLT portal | no |
| `SCHOOLOS_SMS_TEMPLATES` | JSON template registry (or a mounted file) | no |

## 3. India DLT requirements (TRAI TCCCPR 2018 and later directions)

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

## 4. Pre-production checklist

- [ ] Company PE registration on a DLT portal; PE ID recorded
- [ ] Header `SCHLOS` (or the chosen 6-character ID) approved
- [ ] `parent_login_otp` template approved; DLT Template ID recorded
- [ ] MSG91 account created and KYC complete; PE ID and header added; Flow created and mapped
- [ ] Auth key stored in AWS Secrets Manager, scoped to the API task role; never in code, `.env.example`, logs or tickets
- [ ] IP allow-listing on the MSG91 auth key where supported
- [ ] Spend and volume alerts configured in MSG91
- [ ] Data processing agreement with MSG91 (DPDP processor obligations)
- [ ] Staging end-to-end test on approved templates, then switch production to `msg91`

## Sources

- MSG91 Help: [DLT Debugging Checklist](https://msg91.com/help/dlt-debugging-checklist) · [Map approved DLT Template ID with Flow ID](https://msg91.com/help/map-approved-dlt-template-id-with-respective-flow-id-on-msg91-panel) · [DLT key points for B2B platforms](https://msg91.com/help/MSG91/dlt-key-points-for-b2b-platforms) · [Flow](https://msg91.com/help/flow)
- TRAI: [Direction, 18 Nov 2025 (variable pre-tagging)](https://trai.gov.in/sites/default/files/2025-11/Directions_18112025_0.PDF) · [Press release No. 133 of 2025](https://trai.gov.in/sites/default/files/2025-11/PR_No.133_of_2025.PDF) · [Direction, 20 Aug 2024 (URL whitelisting)](https://trai.gov.in/sites/default/files/Direction_20082024.pdf)
- Secondary: [WebEngage: TRAI DLT regulations](https://docs.webengage.com/docs/trai-sms-dlt-regulations-india)

> MSG91's v5 API request format must be confirmed against MSG91's current API reference when it is implemented in P1. This document deliberately does not hard-code it.
