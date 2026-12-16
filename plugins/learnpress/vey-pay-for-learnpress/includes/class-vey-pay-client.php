<?php
/**
 * Client for a merchant's own VEY Pay gateway, plus webhook verification.
 *
 * This file is shared by the VEY Pay plugins. The copy in plugins/shared is the
 * source; each plugin ships an identical copy so it works on its own.
 *
 * @package VEY_Pay
 */

defined( 'ABSPATH' ) || exit;

if ( ! class_exists( 'VEY_Pay_Client' ) ) {

	/**
	 * Talks to the VEY Pay REST API and verifies its webhooks.
	 */
	class VEY_Pay_Client {

		const VERSION             = '1.0.0';
		const SIGNATURE_HEADER    = 'X-VeyPay-Signature';
		const SIGNATURE_TOLERANCE = 300;
		const REPLAY_WINDOW       = 900;

		/**
		 * Gateway base URL without a trailing slash.
		 *
		 * @var string
		 */
		private $base_url;

		/**
		 * API key.
		 *
		 * @var string
		 */
		private $api_key;

		/**
		 * Constructor.
		 *
		 * @param string $base_url Gateway URL, for example https://pay.example.com.
		 * @param string $api_key  API key created on the gateway.
		 */
		public function __construct( $base_url, $api_key ) {
			$this->base_url = untrailingslashit( trim( (string) $base_url ) );
			$this->api_key  = trim( (string) $api_key );
		}

		/**
		 * Whether a URL and key have been entered.
		 *
		 * @return bool
		 */
		public function is_configured() {
			return '' !== $this->base_url && '' !== $this->api_key && false !== wp_http_validate_url( $this->base_url );
		}

		/**
		 * Create an invoice.
		 *
		 * @param array  $args            Invoice fields, see docs/api.md.
		 * @param string $idempotency_key Repeating a request with the same key returns the same invoice.
		 * @return array|WP_Error Invoice data.
		 */
		public function create_invoice( array $args, $idempotency_key = '' ) {
			$headers = array();
			if ( '' !== $idempotency_key ) {
				$headers['Idempotency-Key'] = $idempotency_key;
			}
			return $this->request( 'POST', '/api/v1/invoices', $args, $headers );
		}

		/**
		 * Fetch an invoice.
		 *
		 * @param string $invoice_id Invoice ID.
		 * @return array|WP_Error Invoice data.
		 */
		public function get_invoice( $invoice_id ) {
			return $this->request( 'GET', '/api/v1/invoices/' . rawurlencode( $invoice_id ) );
		}

		/**
		 * Address of the hosted payment page for an invoice.
		 *
		 * Built from the configured gateway URL rather than taken from an API
		 * response, so a buyer is only ever sent to the merchant's own gateway.
		 *
		 * @param string $invoice_id Invoice ID.
		 * @return string
		 */
		public function payment_url( $invoice_id ) {
			return $this->base_url . '/pay/' . rawurlencode( $invoice_id );
		}

		/**
		 * Send a request to the gateway.
		 *
		 * @param string     $method  HTTP method.
		 * @param string     $path    Path starting with a slash.
		 * @param array|null $body    JSON body.
		 * @param array      $headers Extra headers.
		 * @return array|WP_Error Decoded JSON.
		 */
		private function request( $method, $path, $body = null, array $headers = array() ) {
			if ( ! $this->is_configured() ) {
				return new WP_Error( 'vey_pay_not_configured', __( 'VEY Pay is not configured.', 'vey-pay' ) );
			}
			$args = array(
				'method'      => $method,
				'timeout'     => 20,
				'redirection' => 0,
				'headers'     => array_merge(
					array(
						'Authorization' => 'Bearer ' . $this->api_key,
						'Accept'        => 'application/json',
						'User-Agent'    => 'VEY-Pay-WordPress/' . self::VERSION,
					),
					$headers
				),
			);
			if ( null !== $body ) {
				$args['headers']['Content-Type'] = 'application/json';
				$args['body']                    = wp_json_encode( $body );
			}
			$response = wp_remote_request( $this->base_url . $path, $args );
			if ( is_wp_error( $response ) ) {
				return $response;
			}
			$code = (int) wp_remote_retrieve_response_code( $response );
			$data = json_decode( wp_remote_retrieve_body( $response ), true );
			if ( $code < 200 || $code >= 300 || ! is_array( $data ) ) {
				$message = is_array( $data ) && isset( $data['error']['message'] ) ? (string) $data['error']['message'] : '';
				return new WP_Error(
					'vey_pay_http_' . $code,
					/* translators: 1: HTTP status code, 2: error message from the gateway. */
					sprintf( __( 'The VEY Pay gateway answered with an error (%1$d). %2$s', 'vey-pay' ), $code, $message )
				);
			}
			return $data;
		}

		/**
		 * Verify the signature header of a webhook.
		 *
		 * The header looks like "t=1700000000,v1=<hex>" where the hex value is
		 * HMAC-SHA256( secret, "<t>." . raw body ).
		 *
		 * @param string   $payload   Raw request body.
		 * @param string   $header    Value of the X-VeyPay-Signature header.
		 * @param string   $secret    Webhook secret.
		 * @param int|null $now       Current time, for tests.
		 * @param int      $tolerance Allowed clock difference in seconds.
		 * @return bool
		 */
		public static function verify_signature( $payload, $header, $secret, $now = null, $tolerance = self::SIGNATURE_TOLERANCE ) {
			if ( ! is_string( $payload ) || ! is_string( $header ) || ! is_string( $secret ) || '' === $secret ) {
				return false;
			}
			$timestamp = null;
			$signature = null;
			foreach ( explode( ',', $header ) as $part ) {
				$pair = explode( '=', trim( $part ), 2 );
				if ( 2 !== count( $pair ) ) {
					continue;
				}
				if ( 't' === $pair[0] && ctype_digit( $pair[1] ) ) {
					$timestamp = (int) $pair[1];
				} elseif ( 'v1' === $pair[0] ) {
					$signature = $pair[1];
				}
			}
			if ( null === $timestamp || null === $signature ) {
				return false;
			}
			$now = null === $now ? time() : (int) $now;
			if ( abs( $now - $timestamp ) > $tolerance ) {
				return false;
			}
			$expected = hash_hmac( 'sha256', $timestamp . '.' . $payload, $secret );
			return hash_equals( $expected, $signature );
		}

		/**
		 * Remember a webhook event ID; false when it was already handled.
		 *
		 * @param string $event_id Event ID from the webhook body.
		 * @return bool True the first time an ID is seen.
		 */
		public static function remember_event( $event_id ) {
			$key = 'vey_pay_evt_' . md5( (string) $event_id );
			if ( false !== get_transient( $key ) ) {
				return false;
			}
			set_transient( $key, 1, self::REPLAY_WINDOW );
			return true;
		}

		/**
		 * Forget a webhook event ID so that a retry of a failed event is accepted.
		 *
		 * @param string $event_id Event ID from the webhook body.
		 */
		public static function forget_event( $event_id ) {
			delete_transient( 'vey_pay_evt_' . md5( (string) $event_id ) );
		}

		/**
		 * Whether an invoice status means the money has arrived and is confirmed.
		 *
		 * @param string $status Invoice status.
		 * @return bool
		 */
		public static function is_paid_status( $status ) {
			return in_array( $status, array( 'confirmed', 'overpaid' ), true );
		}

		/**
		 * Whether an existing invoice can still be paid for the given amount.
		 *
		 * @param array  $invoice       Invoice data.
		 * @param string $fiat_amount   Order total as a string.
		 * @param string $fiat_currency Order currency.
		 * @return bool
		 */
		public static function is_reusable( array $invoice, $fiat_amount, $fiat_currency ) {
			if ( ! isset( $invoice['status'] ) || ! in_array( $invoice['status'], array( 'pending', 'seen', 'underpaid' ), true ) ) {
				return false;
			}
			if ( 'pending' === $invoice['status'] && isset( $invoice['expires_at'] ) && (int) $invoice['expires_at'] <= time() + 60 ) {
				return false;
			}
			if ( 'VEY' === $fiat_currency ) {
				return isset( $invoice['amount_vey'] ) && 0 === self::compare_decimals( $invoice['amount_vey'], $fiat_amount );
			}
			return isset( $invoice['fiat_amount'], $invoice['fiat_currency'] )
				&& $invoice['fiat_currency'] === $fiat_currency
				&& 0 === self::compare_decimals( $invoice['fiat_amount'], $fiat_amount );
		}

		/**
		 * Compare two non-negative decimal strings without floats or bcmath.
		 *
		 * @param string $left  Decimal string.
		 * @param string $right Decimal string.
		 * @return int -1, 0 or 1.
		 */
		public static function compare_decimals( $left, $right ) {
			$split                            = static function ( $value ) {
				$parts = explode( '.', trim( (string) $value ), 2 );
				$whole = ltrim( $parts[0], '0' );
				$frac  = isset( $parts[1] ) ? rtrim( $parts[1], '0' ) : '';
				return array( $whole, $frac );
			};
			list( $left_whole, $left_frac )   = $split( $left );
			list( $right_whole, $right_frac ) = $split( $right );
			if ( strlen( $left_whole ) !== strlen( $right_whole ) ) {
				return strlen( $left_whole ) < strlen( $right_whole ) ? -1 : 1;
			}
			$whole = strcmp( $left_whole, $right_whole );
			if ( 0 !== $whole ) {
				return $whole < 0 ? -1 : 1;
			}
			$length = max( strlen( $left_frac ), strlen( $right_frac ) );
			$frac   = strcmp( str_pad( $left_frac, $length, '0' ), str_pad( $right_frac, $length, '0' ) );
			if ( 0 === $frac ) {
				return 0;
			}
			return $frac < 0 ? -1 : 1;
		}
	}
}
