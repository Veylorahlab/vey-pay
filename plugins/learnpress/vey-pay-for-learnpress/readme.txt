=== VEY Pay for LearnPress ===
Contributors: veylorah
Tags: veylorah, vey, payments, learnpress, lms
Requires at least: 6.4
Tested up to: 6.8
Requires PHP: 7.4
Stable tag: 1.0.0
License: BSD-3-Clause

Sell LearnPress courses for Veylorah (VEY) through your own self-hosted VEY Pay gateway.

== Description ==

Adds "Pay with VEY" to the LearnPress checkout as a native LearnPress payment
gateway. WooCommerce is not needed. It sits next to the other LearnPress
payment methods (PayPal, Stripe add-on, offline payment).

When a learner chooses VEY, the plugin creates an invoice on your own VEY Pay
server and sends them to its payment page. When the payment has confirmed, a
signed webhook completes the order and LearnPress enrols the learner.

You need a running VEY Pay gateway. See the install guides in the VEY Pay
repository.

== Installation ==

1. Upload the plugin folder to /wp-content/plugins/ or install the zip.
2. Activate it (LearnPress must be active).
3. Go to LearnPress > Settings > Payments > VEY Pay.
4. Enter your gateway URL, API key and webhook secret, then enable the method.

== Changelog ==

= 1.0.0 =
* First release.
