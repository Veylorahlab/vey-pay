# Moodle directory listing text

Name: VEY Pay
Plugin type and frankenstyle name: Payment gateway, `paygw_veypay`
Short description (one line):

Accept payments in VEY on Moodle through your own VEY Pay gateway, for Enrolment on payment and other payable items.

Full description:

VEY Pay adds a payment gateway to the Moodle payment subsystem. A learner chooses
VEY Pay at checkout, is sent to the hosted payment page of your own VEY Pay gateway
(with a QR code and payment link), and is enrolled as soon as the payment is
confirmed. It works with Enrolment on payment and with any other plugin that uses
Moodle payment accounts.

Features:
- Settings per payment account: gateway URL, API key, webhook secret, price conversion (rates set on the gateway, or a fixed rate), optional number of confirmations.
- One invoice per payment, created on your own gateway; funds go to your wallet.
- Signed webhooks (HMAC-SHA256) with a timestamp check and replay protection. The invoice is read back from the gateway before anything is delivered, and the amount is checked.
- Each paid order is delivered exactly once, even if notices repeat or arrive together.
- Privacy API support and automatic clean-up of unpaid attempts after 30 days.

Requirements: Moodle 4.1 to 5.2, and a VEY Pay gateway that you run yourself
(open source, https://github.com/Veylorahlab/vey-pay). The plugin contacts no
address other than the gateway URL you enter. No Composer or command line tools are
needed on the Moodle server.

Personal data: stores the user id, the item bought, invoice reference, amounts and
status. Sends the gateway an internal reference number, the amount and a short
description of the item; no name or email address.

Reviewer notes: a paid third-party service is not needed, but a VEY Pay gateway is.
A test gateway address, API key and webhook secret will be supplied with the
submission.

Links to give: source repository (moodle-paygw_veypay), issue tracker (GitHub
Issues of that repository), documentation (docs/moodle.md).
