<?php
/**
 * Minimal stand-ins for WordPress, WooCommerce and LearnPress so the plugin
 * logic can be tested without installing them. Run with: php plugins/tests/run.php
 *
 * @package VEY_Pay
 */

// phpcs:ignoreFile -- test scaffolding, not shipped with the plugins.

define( 'ABSPATH', __DIR__ . '/' );
define( 'MOODLE_INTERNAL', true );
const LP_ORDER_CPT        = 'lp_order';
const LP_ORDER_COMPLETED  = 'completed';
const LP_ORDER_PENDING    = 'pending';
const LP_ORDER_PROCESSING = 'processing';
const LP_ORDER_CANCELLED  = 'cancelled';

$GLOBALS['vey_test'] = array(
	'http'       => null,
	'requests'   => array(),
	'transients' => array(),
	'orders'     => array(),
	'lp_orders'  => array(),
	'post_meta'  => array(),
	'notices'    => array(),
	'options'    => array(),
);

class WP_Error {
	private $code;
	private $message;
	public function __construct( $code = '', $message = '' ) {
		$this->code    = $code;
		$this->message = $message;
	}
	public function get_error_message() {
		return $this->message;
	}
	public function get_error_code() {
		return $this->code;
	}
}

class WP_REST_Request {
	private $body;
	private $headers;
	public function __construct( $body, array $headers ) {
		$this->body    = $body;
		$this->headers = $headers;
	}
	public function get_body() {
		return $this->body;
	}
	public function get_header( $name ) {
		return isset( $this->headers[ $name ] ) ? $this->headers[ $name ] : null;
	}
}

class WP_REST_Response {
	public $data;
	public $status;
	public function __construct( $data = null, $status = 200 ) {
		$this->data   = $data;
		$this->status = $status;
	}
}

function is_wp_error( $thing ) {
	return $thing instanceof WP_Error;
}
function untrailingslashit( $value ) {
	return rtrim( $value, '/' );
}
function wp_http_validate_url( $url ) {
	return preg_match( '#^https?://[^/\s]+#', $url ) ? $url : false;
}
function __( $text ) {
	return $text;
}
function esc_html__( $text ) {
	return $text;
}
function esc_html( $text ) {
	return htmlspecialchars( $text, ENT_QUOTES );
}
function esc_url( $url ) {
	return $url;
}
function wp_kses_post( $text ) {
	return $text;
}
function wp_json_encode( $data ) {
	return json_encode( $data );
}
function sanitize_text_field( $value ) {
	return trim( strip_tags( (string) $value ) );
}
function absint( $value ) {
	return abs( (int) $value );
}
function rest_url( $path ) {
	return 'https://shop.example.test/wp-json/' . $path;
}
function get_bloginfo() {
	return 'Test Shop';
}
function wp_specialchars_decode( $text ) {
	return $text;
}
function wp_generate_password( $length ) {
	return substr( bin2hex( random_bytes( $length ) ), 0, $length );
}
function add_action() {}
function add_filter() {}
function get_transient( $key ) {
	return isset( $GLOBALS['vey_test']['transients'][ $key ] ) ? $GLOBALS['vey_test']['transients'][ $key ] : false;
}
function set_transient( $key, $value ) {
	$GLOBALS['vey_test']['transients'][ $key ] = $value;
}
function delete_transient( $key ) {
	unset( $GLOBALS['vey_test']['transients'][ $key ] );
}
function wp_remote_request( $url, $args ) {
	$GLOBALS['vey_test']['requests'][] = array( 'url' => $url, 'args' => $args );
	return call_user_func( $GLOBALS['vey_test']['http'], $url, $args );
}
function wp_remote_retrieve_response_code( $response ) {
	return $response['code'];
}
function wp_remote_retrieve_body( $response ) {
	return $response['body'];
}
function get_post_meta( $id, $key ) {
	return isset( $GLOBALS['vey_test']['post_meta'][ $id ][ $key ] ) ? $GLOBALS['vey_test']['post_meta'][ $id ][ $key ] : '';
}
function update_post_meta( $id, $key, $value ) {
	$GLOBALS['vey_test']['post_meta'][ $id ][ $key ] = $value;
}
function get_post_type( $id ) {
	return isset( $GLOBALS['vey_test']['lp_orders'][ $id ] ) ? LP_ORDER_CPT : 'post';
}

// --- WooCommerce -------------------------------------------------------------

class WC_Payment_Gateway {
	public $id;
	public $enabled = 'yes';
	public $settings = array();
	public $form_fields = array();
	public function init_settings() {
		$this->settings = $GLOBALS['vey_test']['options'];
	}
	public function get_option( $key, $default = '' ) {
		return isset( $this->settings[ $key ] ) ? $this->settings[ $key ] : $default;
	}
	public function is_available() {
		return 'yes' === $this->enabled;
	}
	public function get_return_url( $order ) {
		return 'https://shop.example.test/checkout/order-received/' . $order->get_id() . '/';
	}
}

class Test_WC_Order {
	public $id;
	public $status = 'pending';
	public $total;
	public $currency;
	public $meta   = array();
	public $notes  = array();
	public $paid_with;
	public function __construct( $id, $total = '20.00', $currency = 'GBP' ) {
		$this->id       = $id;
		$this->total    = $total;
		$this->currency = $currency;
	}
	public function get_id() {
		return $this->id;
	}
	public function get_order_number() {
		return (string) $this->id;
	}
	public function get_total() {
		return $this->total;
	}
	public function get_currency() {
		return $this->currency;
	}
	public function get_meta( $key ) {
		return isset( $this->meta[ $key ] ) ? $this->meta[ $key ] : '';
	}
	public function update_meta_data( $key, $value ) {
		$this->meta[ $key ] = $value;
	}
	public function save() {}
	public function add_order_note( $note ) {
		$this->notes[] = $note;
	}
	public function has_status( $status ) {
		return in_array( $this->status, (array) $status, true );
	}
	public function is_paid() {
		return in_array( $this->status, array( 'processing', 'completed' ), true );
	}
	public function update_status( $status, $note = '' ) {
		$this->status  = $status;
		$this->notes[] = $note;
	}
	public function payment_complete( $txid = '' ) {
		$this->status    = 'processing';
		$this->paid_with = $txid;
	}
}

class Test_WC {
	public $gateway;
	public function payment_gateways() {
		$gateway = $this->gateway;
		return new class( $gateway ) {
			private $gateway;
			public function __construct( $gateway ) {
				$this->gateway = $gateway;
			}
			public function payment_gateways() {
				return $this->gateway ? array( 'vey_pay' => $this->gateway ) : array();
			}
		};
	}
}
function WC() {
	static $wc;
	if ( ! $wc ) {
		$wc = new Test_WC();
	}
	return $wc;
}
function wc_get_order( $id ) {
	return isset( $GLOBALS['vey_test']['orders'][ $id ] ) ? $GLOBALS['vey_test']['orders'][ $id ] : false;
}
function wc_format_decimal( $value, $decimals ) {
	return number_format( (float) $value, $decimals, '.', '' );
}
function wc_get_price_decimals() {
	return 2;
}
function wc_get_checkout_url() {
	return 'https://shop.example.test/checkout/';
}
function wc_add_notice( $message, $type ) {
	$GLOBALS['vey_test']['notices'][] = $message;
}
function wc_get_logger() {
	return new class() {
		public function error() {}
	};
}

// --- LearnPress ----------------------------------------------------------------

class Test_LP_Settings {
	public function get( $key, $default = null ) {
		$options = $GLOBALS['vey_test']['options'];
		return isset( $options[ $key ] ) && '' !== $options[ $key ] ? $options[ $key ] : $default;
	}
}

class LP_Gateway_Abstract {
	public $id;
	public $enabled = 'no';
	public $title;
	public $description;
	protected $settings;
	protected $method_title;
	protected $method_description;
	public function __construct() {
		$this->settings = new Test_LP_Settings();
	}
	public function get_return_url( $order ) {
		return 'https://shop.example.test/lp-checkout/lp-order-received/' . $order->get_id() . '/';
	}
}

class Test_LP_Order extends Test_WC_Order {
	public function add_note( $note ) {
		$this->notes[] = $note;
	}
	public function payment_complete( $txid = '' ) {
		$this->status    = LP_ORDER_COMPLETED;
		$this->paid_with = $txid;
	}
}

class LP_Gateways {
	public static $gateway;
	public static function instance() {
		return new self();
	}
	public function get_gateway() {
		return self::$gateway;
	}
}
function learn_press_get_order( $id ) {
	return isset( $GLOBALS['vey_test']['lp_orders'][ $id ] ) ? $GLOBALS['vey_test']['lp_orders'][ $id ] : false;
}
function learn_press_get_currency() {
	return 'GBP';
}
function learn_press_get_page_link() {
	return 'https://shop.example.test/lp-checkout/';
}

// --- Moodle ------------------------------------------------------------------

class moodle_exception extends Exception {
	public $errorcode;
	public $a;
	public function __construct( $errorcode, $module = '', $link = '', $a = null ) {
		parent::__construct( $errorcode . ( null !== $a ? ': ' . $a : '' ) );
		$this->errorcode = $errorcode;
		$this->a         = $a;
	}
}
