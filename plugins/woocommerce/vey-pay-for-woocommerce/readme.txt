=== VEY Pay for WooCommerce ===
Contributors: veylorah
Tags: veylorah, vey, payments, woocommerce, self-hosted
Requires at least: 6.4
Tested up to: 6.8
Requires PHP: 7.4
Stable tag: 1.0.0
License: BSD-3-Clause

Accept Veylorah (VEY) in WooCommerce through your own self-hosted VEY Pay gateway.

== Description ==

Adds a "Pay with VEY" payment method to WooCommerce. It works next to your
other payment methods (cards through Stripe, PayPal and so on); buyers simply
pick the one they want.

When a buyer chooses VEY, the plugin creates an invoice on your own VEY Pay
server and sends the buyer to its payment page. Your server watches your
view-only wallet and tells the shop, with a signed webhook, when the payment
has confirmed. Funds go straight to your wallet; nobody holds them for you.

* Classic checkout and block checkout
* Compatible with High-Performance Order Storage (HPOS)
* Prices in your shop currency converted at the rate you set on your gateway,
  or priced directly in VEY (the plugin adds VEY as a WooCommerce currency)

You need a running VEY Pay gateway. See the install guides in the VEY Pay
repository.

== Installation ==

1. Upload the plugin folder to /wp-content/plugins/ or install the zip.
2. Activate it.
3. Go to WooCommerce > Settings > Payments > VEY Pay.
4. Enter your gateway URL, API key and webhook secret, then enable the method.

== Changelog ==

= 1.0.0 =
* First release.
