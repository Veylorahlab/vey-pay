# Security and threat model

**Assets:** merchant funds (never held by the gateway), invoice data, API keys,
webhook secrets, admin access.

| Threat | Mitigation |
|---|---|
| Server compromise steals funds | Only a view-only wallet is loaded; startup fails if the wallet can spend. Never put seed words or the spend key on the server. A compromise still exposes payment history. |
| Stolen API key | Keys are 256-bit, stored as SHA-256 hashes, shown once, revocable; scoped to their own invoices. |
| Forged webhook to your shop | HMAC-SHA256 over `t.body`, 5-minute tolerance, event-id replay protection, constant-time compare. Shop plugins also re-fetch the invoice. |
| Webhook sending abused (SSRF) | Webhook URLs are set only by the holder of an API key or the admin, and must be https unless explicitly allowed. The gateway does not block private addresses, so run it with no access to internal services you do not want it to call. |
| Fake payment | Status comes from the wallet only, never from the browser or a redirect. Per-invoice subaddress, exact amount checks, confirmation depth. |
| Reorg / double spend | Confirmed payments are re-checked each poll; invoices move back and emit a webhook; Shopify orders are marked paid at the configured confirmation depth (`VEYPAY_CONFIRMATIONS`, default 10); raise it for large orders. |
| Under/over/late payment | Explicit `underpaid` / `overpaid` states, tolerance setting, late-payment window; the merchant decides on refunds. |
| Admin takeover | scrypt salted password hash, signed session cookies (HttpOnly, SameSite, Secure over https), CSRF tokens, login rate limit. |
| Abuse / scraping | Per-IP and per-key rate limits; unguessable invoice ids. |
| Clickjacking / XSS | CSP and frame headers; frame embedding only via `VEYPAY_FRAME_ANCESTORS`. |

Out of scope: a compromised customer wallet, a malicious node you connect to
(run your own), and refunds (done manually from your normal wallet). Privacy
note: the payment page and webhooks carry order data, so serve over https and
keep the wallet RPC and database private. Report vulnerabilities privately to
security@veylorah.co.uk.
