# Webhook Security Design

**Implementation:** `apps/api/app/api/v1/payment_webhooks.py`, `apps/api/app/services/checkout.py`, `apps/api/app/integrations/payments/`  
**Tests:** `apps/api/tests/test_m4_gateway.py`, `tests/e2e/m4-flow.mjs` (steps 9–11)

## 1. Threat Model

Payment webhooks are public HTTP endpoints (`POST /api/v1/webhooks/payments/{school_id}/{account_id}`) because payment providers do not hold user sessions. The endpoint must defend against:

1. **Forged webhooks:** Attacker sends fake `payment.captured` payload to credit a student's ledger without paying.
2. **Cross-tenant confusion:** Attacker replays School A's signed webhook to School B's endpoint.
3. **Replay & duplicate delivery:** Provider retries a valid webhook or an attacker replays an old captured payload.
4. **Payload tampering / JSON re-serialization mismatch:** Subtle whitespace or field-order changes bypassing naive JSON signing.
5. **Resource exhaustion:** Oversized bodies or webhook floods.
6. **Client-side spoofing:** A browser redirect to `/pay/return?status=paid` attempting to confirm a payment without server verification.

## 2. Controls Implemented

| Control | Implementation |
|---|---|
| **Raw-byte HMAC-SHA256 verification** | `await request.body()` reads exact wire bytes before JSON parsing. Signatures are verified with `hmac.compare_digest` against the decrypted `webhook_secret` of the specific `(school_id, account_id)` gateway account. |
| **Tenant-bound lookup** | `{school_id}` and `{account_id}` select the exact gateway account's secret; the resulting order lookup is strictly scoped to that `school_id` and `gateway_account_id` under RLS. A signature valid for School A fails for School B. |
| **Duplicate & replay protection** | Every verified event's `provider_event_id` is inserted into `payment_events` with `UNIQUE (school_id, gateway_account_id, provider_event_id)` (`ON CONFLICT DO NOTHING`). Duplicate deliveries return `200 OK` (`{"status": "duplicate"}`) without re-running ledger logic. |
| **Timestamp freshness (Simulator)** | The simulator signs `timestamp.body` and rejects events outside the replay window (5 minutes). |
| **Idempotent payment crediting** | Even if two distinct event IDs reference the same `provider_payment_id`, `fee_payments` enforces `UNIQUE (school_id, gateway_account_id, provider_payment_id)` under the `fee_accounts` row lock. |
| **Body size & rate limits** | Hard body cap `MAX_BODY = 262_144` bytes (`413 Payload Too Large`); Redis rate limit `1200 req/min` per `gateway_account_id` (`429 Too Many Requests`). |
| **Never trust browser redirects** | `/pay/return` only reads server-verified `payment_orders.status`. It never marks an order paid. |
| **Lost-webhook recovery** | Authorized finance staff (or automated reconciliation) can invoke `POST /api/v1/fees/orders/{id}/reconcile`, which queries the provider's `GET` API directly over authenticated HTTPS and applies the same idempotent ledger transition. |
| **Messaging webhooks** | Delivery status callbacks for MSG91 (`X-SchoolOS-Webhook`), WhatsApp (`X-Hub-Signature-256`), and Amazon SES/SNS (X.509 certificate + topic ARN + RSA signature verification) are verified before updating `message_deliveries` and can never touch financial tables. |
