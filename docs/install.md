# Install the gateway

You need a Veylorah node, a wallet RPC holding a **view-only** wallet, and the
gateway. The gateway refuses to start with a wallet that can spend
(`VEYPAY_REQUIRE_VIEW_ONLY=true`, the default).

Use release v0.19.0.0-fcmp24000 or later:
https://github.com/Veylorahlab/veylorah/releases/tag/v0.19.0.0-fcmp24000
(SHA-256 `4be19e4e5fc9a5f88cae1250e51f84af766d6f3b78ab2e033c909445f93c63ad`).
Check the hash of what you download. FCMP++ activates at block 24,000.

1. Run `veylorahd` and let it sync (on the server).
2. Start `veylorah-wallet-rpc` bound to 127.0.0.1 with `--rpc-login user:password`
   and `--wallet-dir /var/lib/vey-pay-wallet` (on the server). Never expose this port.
3. In your normal wallet, show your **address** and **secret view key** only.
   Never give the gateway your seed words or spend key.
4. Create the view-only wallet (on the server):
   `docker compose run --rm gateway veypay wallet-create-view-only <address> --restore-height <height>`
   It asks for the view key without echoing it.
5. Check it (on the server): `docker compose run --rm gateway veypay wallet-check`
   shows `view-only: True`.
6. Fill `.env` from `.env.example`, start with `docker compose up -d --build`.
7. Put a TLS reverse proxy in front (the gateway listens on 127.0.0.1:8080).
   Set `VEYPAY_PUBLIC_URL` to the public https address.

Rate: `veypay set-rate GBP 0.50` means 1 VEY = 0.50 GBP. It is entirely your own
number; nothing is fetched from the internet. Update it when you want to.
Invoices fix the VEY amount at creation, so later changes do not affect them.

Settings are environment variables prefixed `VEYPAY_`; see `.env.example` and
`gateway/veypay/config.py` (confirmations, expiry, tolerance, late-payment
window, rate limits). Any setting can instead be read from a file with a
`_FILE` suffix (for Docker secrets).

Invoice states: `pending`, `seen` (in the mempool or not yet deep enough),
`confirmed`, `overpaid` (counts as paid), `underpaid`, `expired`. A paid
invoice moves back if a reorg removes its payment, and a webhook says so.
