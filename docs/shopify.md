# Shopify

## What Shopify allows (checked 16 Dec 2026)

- A real extra payment method inside Shopify's checkout requires a Shopify
  payments app, which needs Partner approval (and a revenue-share agreement);
  custom payment extensions are limited to eligible Plus merchants
  (https://shopify.dev/docs/apps/build/payments). **VEY Pay is not that.**
- So VEY Pay uses the route open to everyone: a **manual payment method**
  ("Pay with VEY"), a webhook, a Thank-you page extension, and the Admin API
  `orderMarkAsPaid` mutation (scope `write_orders`; the order needs an
  outstanding balance) once the VEY invoice confirms.

## Constraints, honestly

- The order is created *before* payment, as pending. Unpaid VEY orders stay
  pending; cancel them in Shopify if the invoice expires.
- The customer pays on a second step (a button on the Thank-you page, and the
  order status page link you add to your notification email).
- The Thank-you page extension needs Shopify's checkout extensibility; check
  current plan requirements. The extension is **untested against a live shop**:
  it is a small file you should review. The gateway side is tested end to end.
- Marking as paid is irreversible from our side; a reorg after that is not
  reflected in Shopify. The order is marked at `VEYPAY_CONFIRMATIONS` depth (default 10); raise it for large orders.
- Rate is your manual GBP-per-VEY rate; other store currencies need a rate set.

## Setup

1. Shopify admin > Settings > Payments > Manual payment methods > add "Pay with VEY".
2. Create an app in the Shopify Dev Dashboard with scopes `read_orders,write_orders`;
   install it on your store. Put `VEYPAY_SHOPIFY_SHOP`, `..._CLIENT_ID`, `..._CLIENT_SECRET`
   in `.env` and restart.
3. Subscribe `orders/create` webhooks to `https://<gateway>/integrations/shopify/webhooks`
   (see `integrations/shopify/shopify.app.toml`). Requests are verified with the app secret.
4. Deploy the extension in `integrations/shopify/extensions/vey-pay-thank-you`
   (Shopify CLI: `shopify app deploy`) and add it to the Thank-you page in the checkout editor.
