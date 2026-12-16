<?php
/**
 * Receives signed webhooks from the VEY Pay gateway and updates LearnPress orders.
 *
 * @package VEY_Pay
 */

defined( 'ABSPATH' ) || exit;

/**
 * Webhook endpoint: /wp-json/vey-pay-lp/v1/webhook
 */
class VEY_Pay_LP_Webhook {

	/**
	 * Address the gateway should send webhooks to.
	 *
	 * @return string
	 */
	public static function url() {
		return rest_url( 'vey-pay-lp/v1/webhook' );
	}

	/**
	 * Register the REST route.
	 */
	public static function register_route() {
		register_rest_route(
			'vey-pay-lp/v1',
			'/webhook',
			array(
				'methods'             => 'POST',
				'callback'            => array( __CLASS__, 'handle' ),
				// Requests are authenticated by their HMAC signature instead of a WordPress login.
				'permission_callback' => '__return_true',
			)
		);
	}

	/**
	 * Handle one webhook.
	 *
	 * @param WP_REST_Request $request Request.
	 * @return WP_REST_Response
	 */
	public static function handle( WP_REST_Request $request ) {
		$gateway = class_exists( 'LP_Gateways' ) ? LP_Gateways::instance()->get_gateway( 'vey-pay' ) : false;
		if ( ! $gateway instanceof LP_Gateway_VEY_Pay ) {
			return new WP_REST_Response( array( 'error' => 'gateway unavailable' ), 503 );
		}

		$payload = $request->get_body();
		$header  = (string) $request->get_header( 'x_veypay_signature' );
		if ( ! VEY_Pay_Client::verify_signature( $payload, $header, $gateway->setting( 'webhook_secret' ) ) ) {
			return new WP_REST_Response( array( 'error' => 'bad signature' ), 401 );
		}

		$event = json_decode( $payload, true );
		if ( ! is_array( $event ) || empty( $event['id'] ) || empty( $event['data']['id'] ) || ! isset( $event['data']['external_id'] ) ) {
			return new WP_REST_Response( array( 'error' => 'bad payload' ), 400 );
		}
		$event_id   = sanitize_text_field( $event['id'] );
		$invoice_id = sanitize_text_field( $event['data']['id'] );
		$order_id   = absint( $event['data']['external_id'] );

		$order = $order_id && LP_ORDER_CPT === get_post_type( $order_id ) ? learn_press_get_order( $order_id ) : false;
		if ( ! $order || ! hash_equals( (string) get_post_meta( $order_id, LP_Gateway_VEY_Pay::META_INVOICE_ID, true ), $invoice_id ) ) {
			return new WP_REST_Response( array( 'ignored' => 'no matching order' ), 200 );
		}

		// Replay protection: each signed event is acted on once.
		if ( ! VEY_Pay_Client::remember_event( $event_id ) ) {
			return new WP_REST_Response( array( 'duplicate' => true ), 200 );
		}

		// Ask the gateway for the invoice as it stands now instead of trusting the event body.
		$invoice = $gateway->client()->get_invoice( $invoice_id );
		if ( is_wp_error( $invoice ) || ! isset( $invoice['status'], $invoice['amount_atomic'] ) ) {
			VEY_Pay_Client::forget_event( $event_id );
			return new WP_REST_Response( array( 'error' => 'could not confirm the invoice' ), 503 );
		}
		if ( ! hash_equals( (string) get_post_meta( $order_id, LP_Gateway_VEY_Pay::META_AMOUNT, true ), (string) $invoice['amount_atomic'] ) ) {
			$order->add_note( __( 'VEY Pay: the invoice amount does not match this order. Nothing was changed; check the order by hand.', 'vey-pay' ) );
			return new WP_REST_Response( array( 'error' => 'amount mismatch' ), 200 );
		}

		self::apply( $order, $invoice );
		return new WP_REST_Response( array( 'ok' => true ), 200 );
	}

	/**
	 * Bring a LearnPress order in line with its invoice.
	 *
	 * @param LP_Order $order   Order.
	 * @param array    $invoice Invoice as returned by the gateway API.
	 */
	public static function apply( $order, array $invoice ) {
		$status = (string) $invoice['status'];
		$txid   = isset( $invoice['payments'][0]['txid'] ) ? sanitize_text_field( $invoice['payments'][0]['txid'] ) : '';

		if ( VEY_Pay_Client::is_paid_status( $status ) ) {
			if ( $order->has_status( LP_ORDER_COMPLETED ) ) {
				return;
			}
			if ( ! $order->has_status( array( LP_ORDER_PENDING, LP_ORDER_PROCESSING ) ) ) {
				$order->add_note( __( 'VEY Pay: a payment confirmed for this order after it was cancelled. Complete or refund it by hand.', 'vey-pay' ) );
				return;
			}
			if ( 'overpaid' === $status ) {
				$order->add_note( __( 'VEY Pay: the learner paid more than the invoice amount. You may want to return the difference.', 'vey-pay' ) );
			}
			$order->add_note( __( 'VEY Pay: payment confirmed.', 'vey-pay' ) );
			$order->payment_complete( $txid );
			return;
		}

		switch ( $status ) {
			case 'seen':
				if ( $order->has_status( LP_ORDER_PENDING ) ) {
					$order->update_status( LP_ORDER_PROCESSING );
					$order->add_note( __( 'VEY Pay: payment detected, waiting for confirmations.', 'vey-pay' ) );
				} elseif ( $order->has_status( LP_ORDER_COMPLETED ) ) {
					$order->add_note( __( 'VEY Pay: WARNING - a confirmed payment lost its confirmations (chain reorganisation). Review this order.', 'vey-pay' ) );
				}
				break;
			case 'underpaid':
				$order->add_note( __( 'VEY Pay: only part of the amount has been received so far.', 'vey-pay' ) );
				break;
			case 'expired':
				if ( $order->has_status( LP_ORDER_PENDING ) ) {
					$order->update_status( LP_ORDER_CANCELLED );
					$order->add_note( __( 'VEY Pay: the invoice expired without payment.', 'vey-pay' ) );
				}
				break;
			case 'pending':
				if ( $order->has_status( array( LP_ORDER_PROCESSING, LP_ORDER_COMPLETED ) ) ) {
					$order->add_note( __( 'VEY Pay: WARNING - a payment that had been detected is no longer on the chain. Review this order.', 'vey-pay' ) );
				}
				break;
		}
	}
}
