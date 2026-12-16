<?php
/**
 * LearnPress payment gateway: Pay with VEY.
 *
 * Uses LearnPress's own gateway API (LP_Gateway_Abstract), so course checkout
 * works without WooCommerce.
 *
 * @package VEY_Pay
 */

defined( 'ABSPATH' ) || exit;

/**
 * Creates an invoice on the merchant's VEY Pay gateway for a LearnPress order.
 */
class LP_Gateway_VEY_Pay extends LP_Gateway_Abstract {

	const META_INVOICE_ID = '_vey_pay_invoice_id';
	const META_AMOUNT     = '_vey_pay_amount_atomic';

	/**
	 * Gateway ID. LearnPress stores the settings in the option learn_press_vey-pay.
	 *
	 * @var string
	 */
	public $id = 'vey-pay';

	/**
	 * Constructor.
	 */
	public function __construct() {
		parent::__construct();

		$this->method_title       = __( 'VEY Pay', 'vey-pay' );
		$this->method_description = __( 'Accept Veylorah (VEY) through your own self-hosted VEY Pay gateway.', 'vey-pay' );
		$this->title              = $this->settings->get( 'title', __( 'Pay with VEY', 'vey-pay' ) );
		$this->description        = $this->settings->get( 'description', __( 'Pay with Veylorah (VEY). You are shown an address and QR code to pay from your wallet.', 'vey-pay' ) );
		$this->enabled            = $this->settings->get( 'enable', 'no' );
	}

	/**
	 * Settings shown under LearnPress > Settings > Payments > VEY Pay.
	 *
	 * @return array
	 */
	public function get_settings() {
		return array(
			array(
				'type' => 'title',
			),
			array(
				'title'   => __( 'Enable', 'vey-pay' ),
				'id'      => '[enable]',
				'default' => 'no',
				'type'    => 'checkbox',
			),
			array(
				'title'   => __( 'Title', 'vey-pay' ),
				'id'      => '[title]',
				'default' => __( 'Pay with VEY', 'vey-pay' ),
				'type'    => 'text',
			),
			array(
				'title'   => __( 'Description', 'vey-pay' ),
				'id'      => '[description]',
				'default' => __( 'Pay with Veylorah (VEY). You are shown an address and QR code to pay from your wallet.', 'vey-pay' ),
				'type'    => 'textarea',
			),
			array(
				'title' => __( 'Gateway URL', 'vey-pay' ),
				'id'    => '[gateway_url]',
				'type'  => 'text',
				'desc'  => __( 'Address of your VEY Pay server, for example https://pay.example.com', 'vey-pay' ),
			),
			array(
				'title' => __( 'API key', 'vey-pay' ),
				'id'    => '[api_key]',
				'type'  => 'text',
				'desc'  => __( 'Created on the API keys page of your VEY Pay server. Starts with vp_.', 'vey-pay' ),
			),
			array(
				'title' => __( 'Webhook secret', 'vey-pay' ),
				'id'    => '[webhook_secret]',
				'type'  => 'text',
				'desc'  => sprintf(
					/* translators: %s: webhook URL of this site. */
					__( 'Shown together with the API key. Starts with whsec_. This site receives webhooks at %s (sent automatically with each invoice).', 'vey-pay' ),
					'<code>' . esc_html( VEY_Pay_LP_Webhook::url() ) . '</code>'
				),
			),
			array(
				'type' => 'sectionend',
			),
		);
	}

	/**
	 * Read one setting.
	 *
	 * @param string $key Setting name.
	 * @return string
	 */
	public function setting( $key ) {
		return trim( (string) $this->settings->get( $key, '' ) );
	}

	/**
	 * API client built from the settings.
	 *
	 * @return VEY_Pay_Client
	 */
	public function client() {
		return new VEY_Pay_Client( $this->setting( 'gateway_url' ), $this->setting( 'api_key' ) );
	}

	/**
	 * Only offer the method once it is fully configured.
	 *
	 * @return bool
	 */
	public function is_enabled() {
		return 'yes' === $this->enabled && $this->client()->is_configured() && '' !== $this->setting( 'webhook_secret' );
	}

	/**
	 * Text shown under the method at checkout.
	 *
	 * @return string
	 */
	public function get_payment_form() {
		return wp_kses_post( $this->description );
	}

	/**
	 * Create the invoice and send the learner to the payment page.
	 *
	 * @param int $order_id LearnPress order ID.
	 * @return array
	 * @throws Exception When the invoice cannot be created; LearnPress shows the message.
	 */
	public function process_payment( $order_id ) {
		$order = learn_press_get_order( $order_id );
		if ( ! $order ) {
			throw new Exception( esc_html__( 'The order could not be found.', 'vey-pay' ) );
		}
		$client   = $this->client();
		$currency = $order->get_currency() ? $order->get_currency() : learn_press_get_currency();
		$total    = number_format( (float) $order->get_total(), 2, '.', '' );

		$invoice     = null;
		$existing_id = (string) get_post_meta( $order_id, self::META_INVOICE_ID, true );
		if ( '' !== $existing_id ) {
			$existing = $client->get_invoice( $existing_id );
			if ( ! is_wp_error( $existing ) && VEY_Pay_Client::is_reusable( $existing, $total, $currency ) ) {
				$invoice = $existing;
			}
		}

		if ( null === $invoice ) {
			$args = array(
				'description' => sprintf(
					/* translators: 1: order number, 2: site name. */
					__( 'Order %1$s at %2$s', 'vey-pay' ),
					$order->get_order_number(),
					wp_specialchars_decode( get_bloginfo( 'name' ), ENT_QUOTES )
				),
				'external_id' => (string) $order_id,
				'metadata'    => array(
					'platform' => 'learnpress',
					'order_id' => (string) $order_id,
				),
				'webhook_url' => VEY_Pay_LP_Webhook::url(),
				'success_url' => $this->get_return_url( $order ),
				'cancel_url'  => learn_press_get_page_link( 'checkout' ),
			);
			if ( 'VEY' === $currency ) {
				$args['amount_vey'] = $total;
			} else {
				$args['fiat_amount'] = $total;
				$args['currency']    = $currency;
			}
			$invoice = $client->create_invoice( $args, 'lp-' . $order_id . '-' . wp_generate_password( 12, false ) );
			if ( is_wp_error( $invoice ) || empty( $invoice['id'] ) ) {
				$order->add_note(
					sprintf(
						/* translators: %s: error message. */
						__( 'VEY Pay: the invoice could not be created. %s', 'vey-pay' ),
						is_wp_error( $invoice ) ? $invoice->get_error_message() : ''
					)
				);
				throw new Exception( esc_html__( 'VEY payments are unavailable right now. Please choose another payment method or try again shortly.', 'vey-pay' ) );
			}
			update_post_meta( $order_id, self::META_INVOICE_ID, sanitize_text_field( $invoice['id'] ) );
			update_post_meta( $order_id, self::META_AMOUNT, sanitize_text_field( $invoice['amount_atomic'] ) );
			$order->add_note(
				sprintf(
					/* translators: %s: amount in VEY. */
					__( 'VEY Pay invoice created for %s VEY. Awaiting payment.', 'vey-pay' ),
					sanitize_text_field( $invoice['amount_vey'] )
				)
			);
		}

		return array(
			'result'   => 'success',
			'redirect' => $client->payment_url( $invoice['id'] ),
		);
	}
}
