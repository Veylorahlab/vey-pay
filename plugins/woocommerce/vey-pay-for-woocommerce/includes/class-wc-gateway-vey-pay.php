<?php
/**
 * WooCommerce payment gateway: Pay with VEY.
 *
 * @package VEY_Pay
 */

defined( 'ABSPATH' ) || exit;

/**
 * Creates an invoice on the merchant's VEY Pay gateway and sends the buyer to
 * its payment page. The order is marked as paid by the webhook handler.
 */
class WC_Gateway_VEY_Pay extends WC_Payment_Gateway {

	const META_INVOICE_ID = '_vey_pay_invoice_id';
	const META_AMOUNT     = '_vey_pay_amount_atomic';
	const META_AMOUNT_VEY = '_vey_pay_amount_vey';

	/**
	 * Constructor.
	 */
	public function __construct() {
		$this->id                 = 'vey_pay';
		$this->method_title       = __( 'VEY Pay', 'vey-pay' );
		$this->method_description = __( 'Accept Veylorah (VEY) through your own self-hosted VEY Pay gateway. Payments go straight to your wallet.', 'vey-pay' );
		$this->has_fields         = false;
		$this->supports           = array( 'products' );

		$this->init_form_fields();
		$this->init_settings();

		$this->title       = $this->get_option( 'title' );
		$this->description = $this->get_option( 'description' );

		add_action( 'woocommerce_update_options_payment_gateways_' . $this->id, array( $this, 'process_admin_options' ) );
		add_action( 'woocommerce_thankyou_' . $this->id, array( $this, 'thankyou_page' ) );
	}

	/**
	 * Settings shown under WooCommerce > Settings > Payments.
	 */
	public function init_form_fields() {
		$this->form_fields = array(
			'enabled'        => array(
				'title'   => __( 'Enable/Disable', 'vey-pay' ),
				'type'    => 'checkbox',
				'label'   => __( 'Enable Pay with VEY', 'vey-pay' ),
				'default' => 'no',
			),
			'title'          => array(
				'title'   => __( 'Title', 'vey-pay' ),
				'type'    => 'text',
				'default' => __( 'Pay with VEY', 'vey-pay' ),
			),
			'description'    => array(
				'title'   => __( 'Description', 'vey-pay' ),
				'type'    => 'textarea',
				'default' => __( 'Pay with Veylorah (VEY). After placing the order you are shown an address and QR code to pay from your wallet.', 'vey-pay' ),
			),
			'gateway_url'    => array(
				'title'       => __( 'Gateway URL', 'vey-pay' ),
				'type'        => 'text',
				'description' => __( 'Address of your VEY Pay server, for example https://pay.example.com', 'vey-pay' ),
				'default'     => '',
			),
			'api_key'        => array(
				'title'       => __( 'API key', 'vey-pay' ),
				'type'        => 'password',
				'description' => __( 'Created on the API keys page of your VEY Pay server. Starts with vp_.', 'vey-pay' ),
				'default'     => '',
			),
			'webhook_secret' => array(
				'title'       => __( 'Webhook secret', 'vey-pay' ),
				'type'        => 'password',
				'description' => sprintf(
					/* translators: %s: webhook URL of this shop. */
					__( 'Shown together with the API key. Starts with whsec_. This shop receives webhooks at %s (sent automatically with each invoice).', 'vey-pay' ),
					'<code>' . esc_html( VEY_Pay_WC_Webhook::url() ) . '</code>'
				),
				'default'     => '',
			),
		);
	}

	/**
	 * API client built from the settings.
	 *
	 * @return VEY_Pay_Client
	 */
	public function client() {
		return new VEY_Pay_Client( $this->get_option( 'gateway_url' ), $this->get_option( 'api_key' ) );
	}

	/**
	 * Only offer the method once it is fully configured.
	 *
	 * @return bool
	 */
	public function is_available() {
		return parent::is_available() && $this->client()->is_configured() && '' !== (string) $this->get_option( 'webhook_secret' );
	}

	/**
	 * Create (or reuse) the invoice and send the buyer to the payment page.
	 *
	 * @param int $order_id Order ID.
	 * @return array
	 */
	public function process_payment( $order_id ) {
		$order = wc_get_order( $order_id );
		if ( ! $order ) {
			wc_add_notice( __( 'The order could not be found.', 'vey-pay' ), 'error' );
			return array( 'result' => 'failure' );
		}
		$client   = $this->client();
		$currency = $order->get_currency();
		$total    = wc_format_decimal( $order->get_total(), wc_get_price_decimals() );

		$invoice     = null;
		$existing_id = (string) $order->get_meta( self::META_INVOICE_ID );
		if ( '' !== $existing_id ) {
			$existing = $client->get_invoice( $existing_id );
			if ( ! is_wp_error( $existing ) && VEY_Pay_Client::is_reusable( $existing, $total, $currency ) ) {
				$invoice = $existing;
			}
		}

		if ( null === $invoice ) {
			$args = array(
				'description' => sprintf(
					/* translators: 1: order number, 2: shop name. */
					__( 'Order %1$s at %2$s', 'vey-pay' ),
					$order->get_order_number(),
					wp_specialchars_decode( get_bloginfo( 'name' ), ENT_QUOTES )
				),
				'external_id' => (string) $order->get_id(),
				'metadata'    => array(
					'platform' => 'woocommerce',
					'order_id' => (string) $order->get_id(),
				),
				'webhook_url' => VEY_Pay_WC_Webhook::url(),
				'success_url' => $this->get_return_url( $order ),
				'cancel_url'  => wc_get_checkout_url(),
			);
			if ( 'VEY' === $currency ) {
				$args['amount_vey'] = $total;
			} else {
				$args['fiat_amount'] = $total;
				$args['currency']    = $currency;
			}
			$invoice = $client->create_invoice( $args, 'wc-' . $order->get_id() . '-' . wp_generate_password( 12, false ) );
			if ( is_wp_error( $invoice ) || empty( $invoice['id'] ) ) {
				wc_get_logger()->error(
					'Could not create an invoice for order ' . $order->get_id() . ': ' . ( is_wp_error( $invoice ) ? $invoice->get_error_message() : 'unexpected answer' ),
					array( 'source' => 'vey-pay' )
				);
				wc_add_notice( __( 'VEY payments are unavailable right now. Please choose another payment method or try again shortly.', 'vey-pay' ), 'error' );
				return array( 'result' => 'failure' );
			}
			$order->update_meta_data( self::META_INVOICE_ID, sanitize_text_field( $invoice['id'] ) );
			$order->update_meta_data( self::META_AMOUNT, sanitize_text_field( $invoice['amount_atomic'] ) );
			$order->update_meta_data( self::META_AMOUNT_VEY, sanitize_text_field( $invoice['amount_vey'] ) );
			$order->add_order_note(
				sprintf(
					/* translators: %s: amount in VEY. */
					__( 'VEY Pay invoice created for %s VEY. Awaiting payment.', 'vey-pay' ),
					sanitize_text_field( $invoice['amount_vey'] )
				)
			);
			$order->save();
		}

		return array(
			'result'   => 'success',
			'redirect' => $client->payment_url( $invoice['id'] ),
		);
	}

	/**
	 * Remind the buyer how to finish paying when they return before the payment confirms.
	 *
	 * @param int $order_id Order ID.
	 */
	public function thankyou_page( $order_id ) {
		$order = wc_get_order( $order_id );
		if ( ! $order || $order->is_paid() ) {
			return;
		}
		$invoice_id = (string) $order->get_meta( self::META_INVOICE_ID );
		if ( '' === $invoice_id ) {
			return;
		}
		if ( $order->has_status( 'on-hold' ) ) {
			echo '<p>' . esc_html__( 'Your VEY payment has been detected. The order is completed automatically once the payment is confirmed.', 'vey-pay' ) . '</p>';
			return;
		}
		if ( $order->has_status( 'pending' ) ) {
			printf(
				'<p>%s <a class="button" href="%s">%s</a></p>',
				esc_html__( 'This order is waiting for your VEY payment.', 'vey-pay' ),
				esc_url( $this->client()->payment_url( $invoice_id ) ),
				esc_html__( 'Open the payment page', 'vey-pay' )
			);
		}
	}
}
