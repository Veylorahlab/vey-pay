<?php
/**
 * Unit tests for the VEY Pay WordPress plugins. No framework needed:
 *
 *     php plugins/tests/run.php
 *
 * @package VEY_Pay
 */

// phpcs:ignoreFile -- test code, not shipped with the plugins.

require __DIR__ . '/bootstrap.php';

$root = dirname( __DIR__ );
require $root . '/shared/class-vey-pay-client.php';
require $root . '/woocommerce/vey-pay-for-woocommerce/includes/class-vey-pay-wc-webhook.php';
require $root . '/woocommerce/vey-pay-for-woocommerce/includes/class-wc-gateway-vey-pay.php';
require $root . '/learnpress/vey-pay-for-learnpress/includes/class-vey-pay-lp-webhook.php';
require $root . '/learnpress/vey-pay-for-learnpress/includes/class-lp-gateway-vey-pay.php';

$tests  = array();
$failed = 0;

function check( $condition, $message = '' ) {
	if ( ! $condition ) {
		throw new RuntimeException( 'assertion failed' . ( $message ? ': ' . $message : '' ) );
	}
}
function same( $expected, $actual ) {
	check( $expected === $actual, 'expected ' . var_export( $expected, true ) . ', got ' . var_export( $actual, true ) );
}

const SECRET = 'whsec_test_secret';

function reset_state() {
	$GLOBALS['vey_test']['requests']   = array();
	$GLOBALS['vey_test']['transients'] = array();
	$GLOBALS['vey_test']['orders']     = array();
	$GLOBALS['vey_test']['lp_orders']  = array();
	$GLOBALS['vey_test']['post_meta']  = array();
	$GLOBALS['vey_test']['notices']    = array();
	$GLOBALS['vey_test']['options']    = array(
		'enable'         => 'yes',
		'title'          => 'Pay with VEY',
		'description'    => 'Pay with VEY',
		'gateway_url'    => 'https://pay.example.test/',
		'api_key'        => 'vp_test_key',
		'webhook_secret' => SECRET,
	);
	$GLOBALS['vey_test']['http']       = static function () {
		return new WP_Error( 'no_http', 'no HTTP expected' );
	};
}

/** Make the fake gateway API answer with this invoice. */
function gateway_returns( array $invoice, $code = 200 ) {
	$GLOBALS['vey_test']['http'] = static function () use ( $invoice, $code ) {
		return array( 'code' => $code, 'body' => json_encode( $invoice ) );
	};
}

function invoice( array $overrides = array() ) {
	return array_merge(
		array(
			'id'                => 'inv_1',
			'status'            => 'confirmed',
			'amount_atomic'     => '40000000000000',
			'amount_vey'        => '40',
			'received_atomic'   => '40000000000000',
			'due_vey'           => '0',
			'fiat_amount'       => '20.00',
			'fiat_currency'     => 'GBP',
			'external_id'       => '7',
			'paid_after_expiry' => false,
			'expires_at'        => time() + 3600,
			'payments'          => array( array( 'txid' => 'abc123' ) ),
		),
		$overrides
	);
}

function signed_request( array $event, $secret = SECRET, $timestamp = null ) {
	$body      = json_encode( $event );
	$timestamp = null === $timestamp ? time() : $timestamp;
	$header    = 't=' . $timestamp . ',v1=' . hash_hmac( 'sha256', $timestamp . '.' . $body, $secret );
	return new WP_REST_Request( $body, array( 'x_veypay_signature' => $header ) );
}

function event( array $invoice, $id = 'evt_1' ) {
	return array( 'id' => $id, 'type' => 'invoice.' . $invoice['status'], 'data' => $invoice );
}

function wc_order( $status = 'pending' ) {
	$order         = new Test_WC_Order( 7 );
	$order->status = $status;
	$order->meta   = array(
		'_vey_pay_invoice_id'    => 'inv_1',
		'_vey_pay_amount_atomic' => '40000000000000',
	);
	$GLOBALS['vey_test']['orders'][7] = $order;
	WC()->gateway                     = new WC_Gateway_VEY_Pay();
	return $order;
}

function lp_order( $status = 'pending' ) {
	$order            = new Test_LP_Order( 9, '20.00', 'GBP' );
	$order->status    = $status;
	$GLOBALS['vey_test']['lp_orders'][9] = $order;
	$GLOBALS['vey_test']['post_meta'][9] = array(
		'_vey_pay_invoice_id'    => 'inv_1',
		'_vey_pay_amount_atomic' => '40000000000000',
	);
	LP_Gateways::$gateway = new LP_Gateway_VEY_Pay();
	return $order;
}

// --- Signature and helpers ---------------------------------------------------

$tests['signature: shared vector from the gateway verifies'] = function () {
	$vector = json_decode( file_get_contents( __DIR__ . '/fixtures/signature-vector.json' ), true );
	check( VEY_Pay_Client::verify_signature( $vector['body'], $vector['header'], $vector['secret'], $vector['timestamp'] + 5 ) );
	check( ! VEY_Pay_Client::verify_signature( $vector['body'] . ' ', $vector['header'], $vector['secret'], $vector['timestamp'] + 5 ), 'tampered body' );
	check( ! VEY_Pay_Client::verify_signature( $vector['body'], $vector['header'], 'whsec_other', $vector['timestamp'] + 5 ), 'wrong secret' );
};

$tests['signature: old timestamps and malformed headers are refused'] = function () {
	$vector = json_decode( file_get_contents( __DIR__ . '/fixtures/signature-vector.json' ), true );
	check( ! VEY_Pay_Client::verify_signature( $vector['body'], $vector['header'], $vector['secret'], $vector['timestamp'] + 301 ) );
	check( ! VEY_Pay_Client::verify_signature( $vector['body'], $vector['header'], $vector['secret'], $vector['timestamp'] - 301 ) );
	foreach ( array( '', 'garbage', 't=abc,v1=00', 'v1=00', 't=1797430000' ) as $header ) {
		check( ! VEY_Pay_Client::verify_signature( $vector['body'], $header, $vector['secret'], $vector['timestamp'] ), $header );
	}
	check( ! VEY_Pay_Client::verify_signature( $vector['body'], $vector['header'], '', $vector['timestamp'] ), 'empty secret' );
};

$tests['decimals compare without floats'] = function () {
	same( 0, VEY_Pay_Client::compare_decimals( '20.00', '20' ) );
	same( 0, VEY_Pay_Client::compare_decimals( '020.50', '20.5' ) );
	same( -1, VEY_Pay_Client::compare_decimals( '9.99', '10' ) );
	same( 1, VEY_Pay_Client::compare_decimals( '0.1000000000001', '0.1' ) );
	same( 1, VEY_Pay_Client::compare_decimals( '123456789012345678901234567890.1', '123456789012345678901234567890.09' ) );
};

$tests['an invoice is only reused while payable and for the same amount'] = function () {
	check( VEY_Pay_Client::is_reusable( invoice( array( 'status' => 'pending' ) ), '20.00', 'GBP' ) );
	check( VEY_Pay_Client::is_reusable( invoice( array( 'status' => 'underpaid' ) ), '20', 'GBP' ) );
	check( ! VEY_Pay_Client::is_reusable( invoice( array( 'status' => 'pending' ) ), '25.00', 'GBP' ), 'total changed' );
	check( ! VEY_Pay_Client::is_reusable( invoice( array( 'status' => 'pending' ) ), '20.00', 'USD' ), 'currency changed' );
	check( ! VEY_Pay_Client::is_reusable( invoice( array( 'status' => 'expired' ) ), '20.00', 'GBP' ) );
	check( ! VEY_Pay_Client::is_reusable( invoice( array( 'status' => 'confirmed' ) ), '20.00', 'GBP' ) );
	check( ! VEY_Pay_Client::is_reusable( invoice( array( 'status' => 'pending', 'expires_at' => time() + 10 ) ), '20.00', 'GBP' ), 'about to expire' );
	check( VEY_Pay_Client::is_reusable( invoice( array( 'status' => 'pending' ) ), '40', 'VEY' ) );
};

$tests['client sends the key and never follows redirects'] = function () {
	reset_state();
	gateway_returns( invoice() );
	$client = new VEY_Pay_Client( 'https://pay.example.test/', 'vp_test_key' );
	$client->create_invoice( array( 'amount_vey' => '1' ), 'idem-1' );
	$sent = $GLOBALS['vey_test']['requests'][0];
	same( 'https://pay.example.test/api/v1/invoices', $sent['url'] );
	same( 'Bearer vp_test_key', $sent['args']['headers']['Authorization'] );
	same( 'idem-1', $sent['args']['headers']['Idempotency-Key'] );
	same( 0, $sent['args']['redirection'] );
	same( 'https://pay.example.test/pay/a%2Fb', $client->payment_url( 'a/b' ) );
};

$tests['client turns gateway errors into WP_Error'] = function () {
	reset_state();
	gateway_returns( array( 'error' => array( 'code' => 'invalid_request', 'message' => 'no exchange rate is set for GBP' ) ), 422 );
	$client = new VEY_Pay_Client( 'https://pay.example.test', 'vp_test_key' );
	$result = $client->create_invoice( array() );
	check( is_wp_error( $result ) );
	check( false !== strpos( $result->get_error_message(), 'no exchange rate' ) );
	$unset = new VEY_Pay_Client( '', '' );
	check( is_wp_error( $unset->get_invoice( 'x' ) ) );
	check( ! ( new VEY_Pay_Client( 'javascript:alert(1)', 'k' ) )->is_configured() );
};

// --- WooCommerce -------------------------------------------------------------

$tests['woo: process_payment creates an invoice and redirects to the gateway'] = function () {
	reset_state();
	$order = new Test_WC_Order( 7, '20', 'GBP' );
	$GLOBALS['vey_test']['orders'][7] = $order;
	gateway_returns( invoice( array( 'status' => 'pending', 'id' => 'inv_new' ) ), 201 );
	$gateway = new WC_Gateway_VEY_Pay();
	$result  = $gateway->process_payment( 7 );
	same( 'success', $result['result'] );
	same( 'https://pay.example.test/pay/inv_new', $result['redirect'] );
	same( 'inv_new', $order->meta['_vey_pay_invoice_id'] );
	same( '40000000000000', $order->meta['_vey_pay_amount_atomic'] );
	same( 'pending', $order->status );
	$body = json_decode( $GLOBALS['vey_test']['requests'][0]['args']['body'], true );
	same( '20.00', $body['fiat_amount'] );
	same( 'GBP', $body['currency'] );
	same( '7', $body['external_id'] );
	same( 'https://shop.example.test/wp-json/vey-pay/v1/webhook', $body['webhook_url'] );
	check( ! isset( $body['amount_vey'] ) );
};

$tests['woo: shops priced in VEY send amount_vey'] = function () {
	reset_state();
	$GLOBALS['vey_test']['orders'][7] = new Test_WC_Order( 7, '2.5', 'VEY' );
	gateway_returns( invoice( array( 'status' => 'pending' ) ), 201 );
	( new WC_Gateway_VEY_Pay() )->process_payment( 7 );
	$body = json_decode( $GLOBALS['vey_test']['requests'][0]['args']['body'], true );
	same( '2.50', $body['amount_vey'] );
	check( ! isset( $body['fiat_amount'] ) && ! isset( $body['currency'] ) );
};

$tests['woo: a payable invoice is reused when the buyer retries'] = function () {
	reset_state();
	$order       = new Test_WC_Order( 7, '20', 'GBP' );
	$order->meta = array( '_vey_pay_invoice_id' => 'inv_1' );
	$GLOBALS['vey_test']['orders'][7] = $order;
	gateway_returns( invoice( array( 'status' => 'pending' ) ) );
	$result = ( new WC_Gateway_VEY_Pay() )->process_payment( 7 );
	same( 'https://pay.example.test/pay/inv_1', $result['redirect'] );
	same( 1, count( $GLOBALS['vey_test']['requests'] ) );
	same( 'GET', $GLOBALS['vey_test']['requests'][0]['args']['method'] );
};

$tests['woo: gateway failure leaves the order unpaid and shows a notice'] = function () {
	reset_state();
	$order = new Test_WC_Order( 7 );
	$GLOBALS['vey_test']['orders'][7] = $order;
	gateway_returns( array( 'error' => array( 'message' => 'wallet down' ) ), 503 );
	$result = ( new WC_Gateway_VEY_Pay() )->process_payment( 7 );
	same( 'failure', $result['result'] );
	same( 'pending', $order->status );
	same( 1, count( $GLOBALS['vey_test']['notices'] ) );
	check( ! isset( $order->meta['_vey_pay_invoice_id'] ) );
};

$tests['woo: method is hidden until fully configured'] = function () {
	reset_state();
	check( ( new WC_Gateway_VEY_Pay() )->is_available() );
	$GLOBALS['vey_test']['options']['webhook_secret'] = '';
	check( ! ( new WC_Gateway_VEY_Pay() )->is_available() );
};

$tests['woo webhook: confirmed invoice completes the order'] = function () {
	reset_state();
	$order = wc_order();
	gateway_returns( invoice() );
	$response = VEY_Pay_WC_Webhook::handle( signed_request( event( invoice() ) ) );
	same( 200, $response->status );
	same( 'processing', $order->status );
	same( 'abc123', $order->paid_with );
};

$tests['woo webhook: bad signature changes nothing'] = function () {
	reset_state();
	$order = wc_order();
	gateway_returns( invoice() );
	same( 401, VEY_Pay_WC_Webhook::handle( signed_request( event( invoice() ), 'whsec_wrong' ) )->status );
	same( 401, VEY_Pay_WC_Webhook::handle( signed_request( event( invoice() ), SECRET, time() - 3600 ) )->status );
	same( 401, VEY_Pay_WC_Webhook::handle( new WP_REST_Request( json_encode( event( invoice() ) ), array() ) )->status );
	same( 'pending', $order->status );
	same( 0, count( $GLOBALS['vey_test']['requests'] ) );
};

$tests['woo webhook: the event body is not trusted for the outcome'] = function () {
	reset_state();
	$order = wc_order();
	// A correctly signed event says confirmed, but the gateway says the invoice is only seen.
	gateway_returns( invoice( array( 'status' => 'seen' ) ) );
	VEY_Pay_WC_Webhook::handle( signed_request( event( invoice() ) ) );
	same( 'on-hold', $order->status );
	check( null === $order->paid_with );
};

$tests['woo webhook: a replayed event is ignored'] = function () {
	reset_state();
	$order   = wc_order();
	$request = signed_request( event( invoice() ) );
	gateway_returns( invoice() );
	VEY_Pay_WC_Webhook::handle( $request );
	$order->status = 'pending';
	$response      = VEY_Pay_WC_Webhook::handle( $request );
	same( array( 'duplicate' => true ), $response->data );
	same( 'pending', $order->status );
};

$tests['woo webhook: gateway unreachable asks for a retry and allows it'] = function () {
	reset_state();
	$order   = wc_order();
	$request = signed_request( event( invoice() ) );
	same( 503, VEY_Pay_WC_Webhook::handle( $request )->status );
	same( 'pending', $order->status );
	gateway_returns( invoice() );
	same( 200, VEY_Pay_WC_Webhook::handle( $request )->status );
	same( 'processing', $order->status );
};

$tests['woo webhook: events for another invoice or order are ignored'] = function () {
	reset_state();
	$order = wc_order();
	gateway_returns( invoice( array( 'id' => 'inv_other' ) ) );
	$response = VEY_Pay_WC_Webhook::handle( signed_request( event( invoice( array( 'id' => 'inv_other' ) ) ) ) );
	same( array( 'ignored' => 'no matching order' ), $response->data );
	$response = VEY_Pay_WC_Webhook::handle( signed_request( event( invoice( array( 'external_id' => '999' ) ), 'evt_2' ) ) );
	same( array( 'ignored' => 'no matching order' ), $response->data );
	same( 'pending', $order->status );
};

$tests['woo webhook: amount mismatch never completes the order'] = function () {
	reset_state();
	$order = wc_order();
	gateway_returns( invoice( array( 'amount_atomic' => '1' ) ) );
	VEY_Pay_WC_Webhook::handle( signed_request( event( invoice() ) ) );
	same( 'pending', $order->status );
	same( 1, count( $order->notes ) );
};

$tests['woo: status mapping'] = function () {
	reset_state();
	$order = wc_order();
	VEY_Pay_WC_Webhook::apply( $order, invoice( array( 'status' => 'underpaid', 'received_atomic' => '10000000000000', 'due_vey' => '30' ) ) );
	same( 'on-hold', $order->status );
	check( false !== strpos( end( $order->notes ), '30 VEY' ) );

	$order = wc_order();
	VEY_Pay_WC_Webhook::apply( $order, invoice( array( 'status' => 'expired' ) ) );
	same( 'cancelled', $order->status );

	// Paid after the order was cancelled: held for a human, never auto-completed.
	VEY_Pay_WC_Webhook::apply( $order, invoice( array( 'status' => 'confirmed', 'paid_after_expiry' => true ) ) );
	same( 'on-hold', $order->status );
	check( null === $order->paid_with );

	$order = wc_order();
	VEY_Pay_WC_Webhook::apply( $order, invoice( array( 'status' => 'overpaid', 'received_atomic' => '45000000000000' ) ) );
	same( 'processing', $order->status );
	check( false !== strpos( $order->notes[0], '45 VEY' ) );

	// A reorg takes the payment away again after the order was marked paid.
	VEY_Pay_WC_Webhook::apply( $order, invoice( array( 'status' => 'pending' ) ) );
	same( 'on-hold', $order->status );

	// An already paid order is left alone by a repeated confirmation.
	$order = wc_order( 'completed' );
	VEY_Pay_WC_Webhook::apply( $order, invoice() );
	same( 'completed', $order->status );
	same( 0, count( $order->notes ) );
};

$tests['atomic units format as VEY'] = function () {
	same( '40', VEY_Pay_WC_Webhook::format_vey( '40000000000000' ) );
	same( '1.5', VEY_Pay_WC_Webhook::format_vey( '1500000000000' ) );
	same( '0.000000000001', VEY_Pay_WC_Webhook::format_vey( '1' ) );
	same( '0', VEY_Pay_WC_Webhook::format_vey( '0' ) );
};

// --- LearnPress ----------------------------------------------------------------

$tests['learnpress: gateway is offered only when configured'] = function () {
	reset_state();
	$gateway = new LP_Gateway_VEY_Pay();
	same( 'vey-pay', $gateway->id );
	check( $gateway->is_enabled() );
	$GLOBALS['vey_test']['options']['api_key'] = '';
	check( ! ( new LP_Gateway_VEY_Pay() )->is_enabled() );
	$GLOBALS['vey_test']['options']['api_key'] = 'vp_test_key';
	$GLOBALS['vey_test']['options']['enable']  = 'no';
	check( ! ( new LP_Gateway_VEY_Pay() )->is_enabled() );
	check( count( $gateway->get_settings() ) >= 7 );
};

$tests['learnpress: process_payment creates an invoice and redirects'] = function () {
	reset_state();
	$order = new Test_LP_Order( 9, '15', 'USD' );
	$GLOBALS['vey_test']['lp_orders'][9] = $order;
	gateway_returns( invoice( array( 'status' => 'pending', 'id' => 'inv_lp' ) ), 201 );
	$result = ( new LP_Gateway_VEY_Pay() )->process_payment( 9 );
	same( 'success', $result['result'] );
	same( 'https://pay.example.test/pay/inv_lp', $result['redirect'] );
	same( 'inv_lp', get_post_meta( 9, '_vey_pay_invoice_id' ) );
	$body = json_decode( $GLOBALS['vey_test']['requests'][0]['args']['body'], true );
	same( '15.00', $body['fiat_amount'] );
	same( 'USD', $body['currency'] );
	same( 'https://shop.example.test/wp-json/vey-pay-lp/v1/webhook', $body['webhook_url'] );
	same( 'learnpress', $body['metadata']['platform'] );
};

$tests['learnpress: gateway failure raises an error for the checkout'] = function () {
	reset_state();
	$GLOBALS['vey_test']['lp_orders'][9] = new Test_LP_Order( 9, '15', 'USD' );
	gateway_returns( array( 'error' => array( 'message' => 'down' ) ), 503 );
	$thrown = false;
	try {
		( new LP_Gateway_VEY_Pay() )->process_payment( 9 );
	} catch ( Exception $e ) {
		$thrown = true;
	}
	check( $thrown );
	same( '', get_post_meta( 9, '_vey_pay_invoice_id' ) );
};

$tests['learnpress webhook: confirmed invoice completes the order'] = function () {
	reset_state();
	$order = lp_order();
	gateway_returns( invoice( array( 'external_id' => '9' ) ) );
	$response = VEY_Pay_LP_Webhook::handle( signed_request( event( invoice( array( 'external_id' => '9' ) ) ) ) );
	same( 200, $response->status );
	same( 'completed', $order->status );
	same( 'abc123', $order->paid_with );
};

$tests['learnpress webhook: bad signature, replay and wrong order'] = function () {
	reset_state();
	$order = lp_order();
	gateway_returns( invoice( array( 'external_id' => '9' ) ) );
	$event = event( invoice( array( 'external_id' => '9' ) ) );
	same( 401, VEY_Pay_LP_Webhook::handle( signed_request( $event, 'whsec_wrong' ) )->status );
	same( 'pending', $order->status );
	// external_id pointing at a post that is not a LearnPress order.
	$other = VEY_Pay_LP_Webhook::handle( signed_request( event( invoice( array( 'external_id' => '1234' ) ) ) ) );
	same( array( 'ignored' => 'no matching order' ), $other->data );
	$request = signed_request( $event );
	VEY_Pay_LP_Webhook::handle( $request );
	same( 'completed', $order->status );
	same( array( 'duplicate' => true ), VEY_Pay_LP_Webhook::handle( $request )->data );
};

$tests['learnpress: status mapping'] = function () {
	reset_state();
	$order = lp_order();
	VEY_Pay_LP_Webhook::apply( $order, invoice( array( 'status' => 'seen' ) ) );
	same( 'processing', $order->status );
	VEY_Pay_LP_Webhook::apply( $order, invoice() );
	same( 'completed', $order->status );

	$order = lp_order();
	VEY_Pay_LP_Webhook::apply( $order, invoice( array( 'status' => 'expired' ) ) );
	same( 'cancelled', $order->status );
	// Paid after cancellation: noted, not enrolled automatically.
	VEY_Pay_LP_Webhook::apply( $order, invoice() );
	same( 'cancelled', $order->status );
	check( null === $order->paid_with );
};

// --- The plugins carry identical copies of the shared client ----------------------

$tests['plugin copies of the shared client are identical'] = function () use ( $root ) {
	$source = file_get_contents( $root . '/shared/class-vey-pay-client.php' );
	same( $source, file_get_contents( $root . '/woocommerce/vey-pay-for-woocommerce/includes/class-vey-pay-client.php' ) );
	same( $source, file_get_contents( $root . '/learnpress/vey-pay-for-learnpress/includes/class-vey-pay-client.php' ) );
};

foreach ( $tests as $name => $test ) {
	try {
		$test();
		echo "ok    {$name}\n";
	} catch ( Throwable $e ) {
		++$failed;
		echo "FAIL  {$name}\n      " . $e->getMessage() . ' (' . basename( $e->getFile() ) . ':' . $e->getLine() . ")\n";
	}
}
echo "\n" . ( count( $tests ) - $failed ) . ' passed, ' . $failed . " failed\n";
exit( $failed ? 1 : 0 );
