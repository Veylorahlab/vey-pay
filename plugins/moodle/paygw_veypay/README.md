# VEY Pay payment gateway for Moodle (paygw_veypay)

Lets learners pay in VEY through your own VEY Pay gateway. It plugs into the Moodle
payment subsystem, so it works with Enrolment on payment (enrol_fee) and with any other
plugin that sells something through payment accounts.

Each payment gets its own invoice on your gateway. The learner is sent to the hosted
payment page (QR code and payment link). When the gateway reports the invoice as paid,
Moodle delivers the purchase, exactly once.

## Requirements

- Moodle 4.1 to 5.2 (see `$plugin->supported` in `version.php`), PHP 7.4 or newer as required by your Moodle.
- A VEY Pay gateway that you run yourself (https://github.com/Veylorahlab/vey-pay), reachable over https from your Moodle server, and Moodle able to be reached by the gateway for webhooks.
- No Composer or other command is needed on the Moodle server.

## Install

1. Moodle site administration > Plugins > Install plugins: upload the ZIP (the folder inside is `veypay`), or unzip it to `payment/gateway/veypay` (to `public/payment/gateway/veypay` on Moodle 5.1 and later).
2. Site administration > Plugins > Payment gateways > Manage payment gateways: enable VEY Pay.
3. Site administration > Payments > Payment accounts: create or open an account, choose VEY Pay, and fill in the gateway URL, API key and webhook secret.
4. Create the API key on your gateway with the webhook URL `https://YOUR-MOODLE/payment/gateway/veypay/webhook.php`.

Full guide: [docs/moodle.md](https://github.com/Veylorahlab/vey-pay/blob/main/docs/moodle.md).

## How it stays safe

- Webhooks carry an HMAC-SHA256 signature over the timestamp and body. The plugin refuses bad signatures, timestamps more than 5 minutes off, and repeated event ids.
- The webhook is only a hint: the plugin reads the invoice from your gateway before delivering anything, and checks that the amount matches what it asked for.
- Delivery happens under a lock and inside a database transaction, and is recorded once per payment, so a repeated or parallel notice cannot deliver twice.
- The gateway address is the only external address the plugin contacts. Moodle's own blocked-host settings apply to those calls.

## Privacy

Stores the invoice reference, amounts, status, user id and the item bought, in table `paygw_veypay`. Sends the gateway an internal reference number, the amount and a short description. No name or email address is sent. Implements the Moodle Privacy API. Unpaid attempts are removed after 30 days.

## Licence

GNU GPL v3 or later. Copyright The Veylorah Project.
