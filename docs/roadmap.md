# Roadmap

v1: gateway, WooCommerce, LearnPress, payment links, Shopify connector, docs.
Moodle payment gateway added (`paygw_veypay`, see docs/moodle.md); publishing
it in the Moodle plugins directory follows docs/moodle-release.md.

Next, roughly in order, no dates promised:
- Automated browser tests for the payment page and plugin checkout flows.
- Test the Shopify extension against a live development store.
- Refund helper (shows the payer-side steps; the gateway stays view-only).
- More store platforms and a small JavaScript client library.
- Optional price-feed plugin (off by default; v1 uses only your manual rate).
- Postgres option for high volume.
