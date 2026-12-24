# Payment Gateway Integration Guide

**Implementation:** `apps/api/app/integrations/payments/` (`base.py`, `simulator.py`, `razorpay.py`, `__init__.py`), `apps/api/app/services/checkout.py`  
**Tests:** `apps/api/tests/test_m4_gateway.py`, `tests/e2e/m4-flow.mjs` (steps 2, 8–11)

## 1. Provider-Neutral Architecture

All payment gateways sit behind the `PaymentProvider` protocol (`apps/api/app/integrations/payments/base.py`):

- `create_order(request) -> CreatedOrder`
- `fetch_order(provider_order_id) -> OrderState`
- `refund(payment_id, amount_minor, *, reference) -> RefundState`
- `fetch_refund(payment_id, refund_id) -> RefundState`
- `verify(body, headers) -> bool`
- `parse(body, headers) -> ProviderEvent`

**Zero PCI-DSS cardholder data scope:** SchoolOS uses **provider-hosted checkout pages** (e.g., Razorpay Payment Links). Neither the web app nor the mobile app ever collects, transmits, or stores card numbers, CVVs, UPI PINs, or netbanking credentials.

## 2. Integration Verification Status

| Provider | Mode | Status | Evidence |
|---|---|---|---|
| Built-in **Simulator** (`simulator`) | Sandbox / dev / E2E | ✅ Verified end-to-end | `test_m4_gateway.py` + `tests/e2e/m4-flow.mjs` (hosted simulator checkout, signed HMAC webhook, replay/forged rejection, declined flow, lost-webhook reconciliation, refund) |
| **Razorpay Payment Links** (`razorpay`) | Test / Live | 🧪 Contract-tested against mocked HTTP transport only | `test_m4_gateway.py` verifies exact request payloads, Basic auth, `X-Razorpay-Signature`, `x-razorpay-event-id`, and `X-Refund-Idempotency` against Razorpay's official documentation (checked 2026-12-16). **Not exercised against a live or sandbox Razorpay account** (no merchant account available). |

## 3. Razorpay Adapter Contract

Checked against Razorpay's official Payment Links, Refunds, and Webhooks documentation (2026-12-16):

- **Create Payment Link:** `POST https://api.razorpay.com/v1/payment_links/`
  - Auth: HTTP Basic (`key_id`, `key_secret`).
  - Body: `amount` (integer paise), `currency`, `accept_partial`, `expire_by`, `reference_id`, `description`, `notify` (disabled so SchoolOS controls notifications), `reminder_enable: false`, `notes` (tenant/order IDs only — no student PII), `callback_url`, `callback_method: "get"`.
  - Response: `{id, short_url, status}`.
- **Fetch / Reconcile Order:** `GET https://api.razorpay.com/v1/payment_links/{id}`
  - Used to recover from lost webhooks or interrupted browser/app returns.
- **Idempotent Refund:** `POST https://api.razorpay.com/v1/payments/{payment_id}/refund`
  - Header: `X-Refund-Idempotency: <refund_id>`
  - Body: `{amount, notes}`.
- **Webhook Verification:**
  - `X-Razorpay-Signature`: hex HMAC-SHA256 of the raw request body using the school's `webhook_secret`.
  - `x-razorpay-event-id`: stable per-event identifier stored in `payment_events` for deduplication.

## 4. Credential Storage & Live-Mode Safety Gate

- Each school configures its own `payment_gateway_accounts` record via `/app/fees/settings` (`fees.gateway.manage`, `school_admin` only).
- Provider secrets (`key_secret`, `webhook_secret`) are **encrypted at rest** using a key derived from `SCHOOLOS_SECRET_KEY` and are never returned in API responses or logs.
- **Live payment safety gate:** `SCHOOLOS_PAYMENTS_LIVE_ENABLED` defaults to `false`.
  - Outside `SCHOOLOS_ENVIRONMENT=production`, setting `SCHOOLOS_PAYMENTS_LIVE_ENABLED=true` is refused at startup.
  - Creating or activating a `mode="live"` gateway account is refused unless `SCHOOLOS_PAYMENTS_LIVE_ENABLED=true`.

## 5. Checkout Flow (Web & Mobile)

1. Parent initiates payment for one or more invoices (full or partial, if `allow_partial_online = true` and `>= min_online_minor`) with a client-generated idempotency key.
2. Backend locks `fee_accounts`, validates guardian link and payable amount, creates `payment_orders`, and calls `provider.create_order()`.
3. Client opens the provider's hosted `checkout_url` (or in-app browser on mobile).
4. On return to `/pay/return` (or mobile deep link), **SchoolOS never treats the redirect as payment confirmation**. The UI polls the backend order status (`GET /api/v1/fees/orders/{id}`), showing "Pending confirmation" until the backend records confirmation via signed webhook or provider status query.
5. On confirmation, `ledger.py` atomically inserts `fee_payments`, `fee_allocations`, `fee_ledger_entries`, and `fee_receipts`, and enqueues the receipt notification.

## 6. Going Live Checklist (Before Enabling Real Payments)

Real money processing must remain disabled (`SCHOOLOS_PAYMENTS_LIVE_ENABLED=false`) until all items are completed:

- [ ] Merchant KYC & Razorpay live account approved for the legal entity.
- [ ] Sandbox end-to-end test executed against Razorpay's real Test Mode API (create link, pay via UPI/card test instruments, receive real signed webhook, reconcile, refund).
- [ ] Production HTTPS endpoint configured (`SCHOOLOS_PUBLIC_API_URL=https://...`) with valid TLS and webhook URL registered in Razorpay Dashboard.
- [ ] `SCHOOLOS_SECRET_KEY` stored in a managed secret manager with key rotation plan.
- [ ] Independent security review & DPDP compliance sign-off completed.
- [ ] Finance reconciliation SOP and refund escalation contacts established with the school.
