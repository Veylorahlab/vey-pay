import '@shopify/ui-extensions/preact';
import {render} from 'preact';

// Shows a "Pay with VEY" button on the Thank you page when the buyer chose the
// manual payment method. The button opens the gateway, which looks the order
// up by its ID and confirmation number and redirects to the invoice.
export default function extension() {
  render(<ThankYou />, document.body);
}

function ThankYou() {
  const {gateway_url: gateway, payment_method: method = 'Pay with VEY'} = shopify.settings.value;
  const order = shopify.orderConfirmation.value;
  const gateways = shopify.selectedPaymentOptions?.value ?? [];
  if (!gateway || !order) return null;
  const chosen = gateways.some((option) => option.type === 'manualPayment' || option.handle === method);
  if (!chosen) return null;
  const url = new URL('/integrations/shopify/pay', gateway);
  url.searchParams.set('order', order.order.id);
  url.searchParams.set('key', order.number);
  return (
    <s-banner heading="Complete your payment in VEY" tone="info">
      <s-paragraph>Your order is reserved until the invoice expires.</s-paragraph>
      <s-button href={url.toString()} target="_blank">Pay with VEY</s-button>
    </s-banner>
  );
}
