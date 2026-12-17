# VEY Pay

Free, self-hosted payment gateway for accepting Veylorah (VEY) on your own
website. You run it on your own server, next to your own **view-only** wallet.
Payments go straight to your wallet; the gateway can see incoming payments but
can never spend them. There is no hosted service, no fee and no price feed: you
set your own GBP-per-VEY rate.

VEY Pay sits **beside** Stripe at checkout. Stripe cannot take VEY, so offer
both and let the customer choose.

What is in the box:

- `gateway/` the server: invoices (one subaddress each), confirmations, expiry,
  under/overpayment, reorg handling, REST API, signed webhooks, hosted payment
  page with QR code, payment links, admin, optional Shopify connector.
- `plugins/woocommerce` WooCommerce gateway (classic and block checkout, HPOS).
- `plugins/learnpress` native LearnPress payment gateway.
- `plugins/moodle` Moodle payment gateway (`paygw_veypay`), for Enrolment on payment and other payable items.
- `integrations/shopify` Thank-you page extension for the Shopify connector.
- `docs/` install guides, API reference, URI format, security, roadmap.

## Quick start

Needs Docker and a view-only wallet RPC (see [docs/install.md](docs/install.md)).

Run on your server (Ubuntu or any Linux with Docker):

```
git clone https://github.com/Veylorahlab/vey-pay.git
```
```
cd vey-pay
```
```
cp .env.example .env
```

Run on your server, to make a secret for `VEYPAY_SECRET_KEY` and put it in `.env`:

```
docker compose run --rm gateway veypay generate-secret
```

Run on your server, to hash an admin password for `VEYPAY_ADMIN_PASSWORD_HASH`:

```
docker compose run --rm gateway veypay hash-password
```

Run on your server, to start the gateway:

```
docker compose up -d --build
```

Run on your server, to set your price of 1 VEY in GBP (you choose it; there is no price feed):

```
docker compose exec gateway veypay set-rate GBP 0.50
```

Run on your server, to create an API key for your shop plugin:

```
docker compose exec gateway veypay create-key "my shop" --webhook-url https://shop.example.com/wp-json/vey-pay/v1/webhook
```

Then follow the guide for your shop: [WooCommerce](docs/woocommerce.md),
[LearnPress](docs/learnpress.md), [Moodle](docs/moodle.md), [Shopify](docs/shopify.md), or call the
[API](docs/api.md) directly. Payment links need no code: see
[docs/payment-links.md](docs/payment-links.md).

## Development

Run on your computer (Ubuntu/WSL), from the repo root:

```
python3 -m venv .venv && . .venv/bin/activate && pip install -e 'gateway[dev]'
```
```
pytest gateway/tests
```
```
php plugins/tests/run.php
```

The end-to-end test builds a private offline network from the release
binaries and pays real invoices; see [docs/testing.md](docs/testing.md).

Docs: [security](docs/security.md) · [roadmap](docs/roadmap.md) · [payment URI](docs/uri.md)

Licence: BSD-3-Clause.
