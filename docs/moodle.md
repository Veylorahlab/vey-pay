# Moodle

Needs Moodle 4.1 to 5.2 and your own VEY Pay gateway. The plugin is `paygw_veypay`
(`plugins/moodle/paygw_veypay`). It works with Enrolment on payment and any other
payable area.

1. On your computer (Ubuntu/WSL), from the repo root, run `scripts/package-moodle.sh zip dist`.
2. In Moodle as site admin: Site administration > Plugins > Install plugins, upload `dist/paygw_veypay-<version>.zip`, then continue through the upgrade.
3. In Moodle as site admin: Plugins > Payment gateways > Manage payment gateways, enable VEY Pay.
4. In Moodle as site admin: Site administration > Payments > Payment accounts, open (or create) an account, click the VEY Pay gateway.
5. In that form enter the Gateway URL (https), the API key and the webhook secret.
6. In the same form choose Price conversion: "Rates set on the gateway" (uses the rate you set with `veypay set-rate GBP ...`), or "Fixed rate set here" (price of 1 VEY in the course currency, up to 6 decimals).
7. Optionally set Confirmations; leave it empty to use the gateway default.
8. On your gateway server, create the key with Moodle's webhook URL: `docker compose exec gateway veypay create-key "moodle" --webhook-url https://YOUR-MOODLE/payment/gateway/veypay/webhook.php`.
9. In Moodle as site admin: enable Enrolment on payment (Plugins > Enrolments > Manage enrol plugins), then add the "Enrolment on payment" method to a course, choose the payment account and set the fee and currency.
10. In Moodle as a test learner: open the course, press the payment button, pick VEY Pay, pay the invoice on the hosted page.

Notes:

- Supported currencies are listed in the plugin; the gateway needs a rate for the one you use, or use the fixed rate.
- Moodle blocks requests to private network addresses by default (Site administration > General > Security > HTTP security). If your gateway is on a private address, allow it there.
- Late or repeated notices cannot enrol twice: each payment is delivered once. A reorganisation after delivery is recorded in the payment status but does not remove the enrolment; review it by hand.
- Refunds are made by hand from your own wallet.
- Moodle 4.1 to 5.0 install into `payment/gateway/veypay`, 5.1 and later into `public/payment/gateway/veypay`; the ZIP installer handles both.
- Security: see [security.md](security.md). Webhook scheme: [api.md](api.md).

Run the plugin tests: `php plugins/tests/run.php` (logic, no Moodle needed). The
Moodle PHPUnit tests and code style checks run in CI with moodle-plugin-ci.
