# API reference

Base path `/api/v1`. Send `Authorization: Bearer vp_...`. Keys are created with
`veypay create-key` or in the admin and shown once; only a hash is stored.
Errors: `{"error": {"code": "...", "message": "..."}}`.

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | liveness, no key |
| GET | `/status` | wallet connectivity, height, view-only check |
| GET | `/rates` | your rates (currency per 1 VEY) |
| POST | `/invoices` | create an invoice (201); optional `Idempotency-Key` header |
| GET | `/invoices` | list your invoices |
| GET | `/invoices/{id}` | one invoice |
| POST | `/invoices/{id}/cancel` | cancel an unpaid invoice |
| POST/GET/DELETE | `/payment-links`, `/payment-links/{id}` | payment links |

Create body (give one amount form): `amount_vey` (string, "1.5") or
`amount_atomic`, or `fiat_amount` + `currency` (converted with your rate);
optional `description`, `external_id`, `metadata`, `expires_in` (seconds),
`confirmations`, `webhook_url`, `success_url`, `cancel_url`.

The invoice has `id`, `status`, `paid`, `address`, `amount_vey`, `due_vey`,
`received_atomic`, `confirmations`, `expires_at`, `pay_url` (hosted page),
`uri` (`veylorah:`), `payments`. Always create invoices from your server, never
from a browser: the key is a secret.

## Webhooks

`POST` JSON `{"id","type":"invoice.<status>","created","previous_status","data":{invoice}}`
to the invoice's `webhook_url` or the key's. Headers: `X-VeyPay-Signature:
t=<unix>,v1=<hex>` and `X-VeyPay-Event-Id`.

Verify: HMAC-SHA256 with your webhook secret over `"<t>." + raw body`, compare
in constant time, reject if `t` is more than 300 seconds old, and ignore event
ids you have already processed (replay protection). Answer 2xx; other answers
are retried with backoff up to 15 times. Webhook URLs must be https unless
`VEYPAY_WEBHOOK_ALLOW_HTTP=true`. Test vector: `plugins/tests/fixtures/signature-vector.json`.

Treat webhooks as a hint: fetch `GET /invoices/{id}` before shipping goods.
Deliver when `paid` is true (`confirmed` or `overpaid`).
