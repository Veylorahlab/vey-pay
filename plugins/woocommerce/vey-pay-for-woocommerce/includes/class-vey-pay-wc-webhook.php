<?php
/**
 * Receives signed webhooks from the VEY Pay gateway and updates orders.
 *
 * @package VEY_Pay
 */

defined( 'ABSPATH' ) || exit;

/**
 * Webhook endpoint: /wp-json/vey-pay/v1/webhook
 */
class VEY_Pay_WC_Webhook {

	/**
	 * Address the gateway should send webhooks to.
	 *
	 * @return string
	 */
	public static function url() {
		return rest_url( 'vey-pay/v1/webhook' );
	}

	/**
	 * Register the REST route.
	 */
	public static function register_route() {
		register_rest_route(
			'vey-pay/v1',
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
		$gateways = WC()->payment_gateways()->payment_gateways();
		$gateway  = isset( $gateways['vey_pay'] ) ? $gateways['vey_pay'] : null;
		if ( ! $gateway instanceof WC_Gateway_VEY_Pay ) {
			return new WP_REST_Response( array( 'error' => 'gateway unavailable' ), 503 );
		}

		$payload = $request->get_body();
		$header  = (string) $request->get_header( 'x_veypay_signature' );
		if ( ! VEY_Pay_Client::verify_signature( $payload, $header, (string) $gateway->get_option( 'webhook_secret' ) ) ) {
			return new WP_REST_Response( array( 'error' => 'bad signature' ), 401 );
		}

		$event = json_decode( $payload, true );
		if ( ! is_array( $event ) || empty( $event['id'] ) || empty( $event['data']['id'] ) || ! isset( $event['data']['external_id'] ) ) {
			return new WP_REST_Response( array( 'error' => 'bad payload' ), 400 );
		}
		$event_id   = sanitize_text_field( $event['id'] );
		$invoice_id = sanitize_text_field( $event['data']['id'] );

		$order = wc_get_order( absint( $event['data']['external_id'] ) );
		if ( ! $order || ! hash_equals( (string) $order->get_meta( WC_Gateway_VEY_Pay::META_INVOICE_ID ), $invoice_id ) ) {
			// An older invoice of an order that has since been given a new one, or not ours.
			return new WP_REST_Response( array( 'ignored' => 'no matching order' ), 200 );
		}

		// Replay protection: each signed event is acted on once.
		if ( ! VEY_Pay_Client::remember_event( $event_id ) ) {
			return new WP_REST_Response( array( 'duplicate' => true ), 200 );
		}

		// Never trust the event body for the outcome: ask the gateway for the
		// invoice as it stands now. This also makes late or reordered events harmless.
		$invoice = $gateway->client()->get_invoice( $invoice_id );
		if ( is_wp_error( $invoice ) || ! isset( $invoice['status'], $invoice['amount_atomic'] ) ) {
			VEY_Pay_Client::forget_event( $event_id );
			return new WP_REST_Response( array( 'error' => 'could not confirm the invoice' ), 503 );
		}
		if ( ! hash_equals( (string) $order->get_meta( WC_Gateway_VEY_Pay::META_AMOUNT ), (string) $invoice['amount_atomic'] ) ) {
			$order->add_order_note( __( 'VEY Pay: the invoice amount does not match this order. Nothing was changed; check the order by hand.', 'vey-pay' ) );
			return new WP_REST_Response( array( 'error' => 'amount mismatch' ), 200 );
		}

		self::apply( $order, $invoice );
		return new WP_REST_Response( array( 'ok' => true ), 200 );
	}

	/**
	 * Bring an order in line with its invoice.
	 *
	 * @param WC_Order $order   Order.
	 * @param array    $invoice Invoice as returned by the gateway API.
	 */
	public static function apply( $order, array $invoice ) {
		$status   = (string) $invoice['status'];
		$received = isset( $invoice['received_atomic'] ) ? self::format_vey( $invoice['received_atomic'] ) : '?';
		$txid     = isset( $invoice['payments'][0]['txid'] ) ? sanitize_text_field( $invoice['payments'][0]['txid'] ) : '';

		if ( VEY_Pay_Client::is_paid_status( $status ) ) {
			if ( $order->is_paid() ) {
				return;
			}
			if ( ! empty( $invoice['paid_after_expiry'] ) || $order->has_status( array( 'cancelled', 'failed', 'refunded' ) ) ) {
				$order->update_status(
					'on-hold',
					sprintf(
						/* translators: %s: amount in VEY. */
						__( 'VEY Pay: %s VEY arrived and confirmed after the invoice had expired. Check stock and complete or refund the order by hand.', 'vey-pay' ),
						$received
					)
				);
				return;
			}
			if ( 'overpaid' === $status ) {
				$order->add_order_note(
					sprintf(
						/* translators: 1: received amount in VEY, 2: invoiced amount in VEY. */
						__( 'VEY Pay: the buyer paid %1$s VEY for an invoice of %2$s VEY. You may want to return the difference.', 'vey-pay' ),
						$received,
						sanitize_text_field( $invoice['amount_vey'] )
					)
				);
			}
			$order->add_order_note(
				sprintf(
					/* translators: %s: amount in VEY. */
					__( 'VEY Pay: payment of %s VEY confirmed.', 'vey-pay' ),
					$received
				)
			);
			$order->payment_complete( $txid );
			return;
		}

		switch ( $status ) {
			case 'seen':
				if ( $order->has_status( array( 'pending', 'failed' ) ) ) {
					$order->update_status( 'on-hold', __( 'VEY Pay: payment detected, waiting for confirmations.', 'vey-pay' ) );
				} elseif ( $order->is_paid() ) {
					$order->update_status( 'on-hold', __( 'VEY Pay: WARNING - a confirmed payment lost its confirmations (chain reorganisation). Wait for it to confirm again before shipping.', 'vey-pay' ) );
				}
				break;
			case 'underpaid':
				$note = sprintf(
					/* translators: 1: received amount in VEY, 2: outstanding amount in VEY. */
					__( 'VEY Pay: part payment received (%1$s VEY). Still due: %2$s VEY.', 'vey-pay' ),
					$received,
					isset( $invoice['due_vey'] ) ? sanitize_text_field( $invoice['due_vey'] ) : '?'
				);
				if ( $order->has_status( array( 'pending', 'failed' ) ) ) {
					$order->update_status( 'on-hold', $note );
				} else {
					$order->add_order_note( $note );
				}
				break;
			case 'expired':
				if ( $order->has_status( 'pending' ) ) {
					$order->update_status( 'cancelled', __( 'VEY Pay: the invoice expired without payment.', 'vey-pay' ) );
				}
				break;
			case 'pending':
				if ( $order->is_paid() || $order->has_status( 'on-hold' ) ) {
					$order->update_status( 'on-hold', __( 'VEY Pay: WARNING - a payment that had been detected is no longer on the chain. Do not ship until it is paid again.', 'vey-pay' ) );
				}
				break;
		}
	}

	/**
	 * Format atomic units (1 VEY = 10^12) as a decimal string.
	 *
	 * @param string $atomic Digits.
	 * @return string
	 */
	public static function format_vey( $atomic ) {
		$atomic = preg_replace( '/\D/', '', (string) $atomic );
		$atomic = str_pad( ltrim( $atomic, '0' ), 13, '0', STR_PAD_LEFT );
		$whole  = substr( $atomic, 0, -12 );
		$frac   = rtrim( substr( $atomic, -12 ), '0' );
		return '' === $frac ? $whole : $whole . '.' . $frac;
	}
}
