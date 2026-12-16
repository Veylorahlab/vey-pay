# WooCommerce

Needs WordPress 6.4+, WooCommerce 8+, PHP 7.4+. Works with classic and block
checkout and with HPOS.

1. Zip `plugins/woocommerce/vey-pay-for-woocommerce` and upload it (Plugins > Add New).
2. WooCommerce > Settings > Payments > VEY Pay. Enter the Gateway URL, an API key
   and the webhook secret. Currency should be GBP (or one you set a rate for).
3. Create the API key with the webhook URL shown on that settings page. The
   webhook secret is printed when the key is created.
4. Keep Stripe enabled as well: customers choose card or VEY at checkout.

The order is held until the invoice is paid, then marked processing. The
webhook is verified (signature, age, replay) and the invoice is re-fetched from
your gateway before the order changes.
