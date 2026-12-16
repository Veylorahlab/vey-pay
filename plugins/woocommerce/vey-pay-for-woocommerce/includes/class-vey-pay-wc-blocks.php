<?php
/**
 * Block checkout support.
 *
 * @package VEY_Pay
 */

use Automattic\WooCommerce\Blocks\Payments\Integrations\AbstractPaymentMethodType;

defined( 'ABSPATH' ) || exit;

/**
 * Registers "Pay with VEY" with the WooCommerce Cart and Checkout blocks.
 */
final class VEY_Pay_WC_Blocks extends AbstractPaymentMethodType {

	/**
	 * Payment method name; matches the gateway ID.
	 *
	 * @var string
	 */
	protected $name = 'vey_pay';

	/**
	 * Load the gateway settings.
	 */
	public function initialize() {
		$this->settings = get_option( 'woocommerce_vey_pay_settings', array() );
	}

	/**
	 * Whether the method should be offered.
	 *
	 * @return bool
	 */
	public function is_active() {
		$gateways = WC()->payment_gateways()->payment_gateways();
		return isset( $gateways['vey_pay'] ) && $gateways['vey_pay']->is_available();
	}

	/**
	 * Script that registers the method in the browser.
	 *
	 * @return string[]
	 */
	public function get_payment_method_script_handles() {
		wp_register_script(
			'vey-pay-blocks',
			plugins_url( 'assets/js/blocks.js', VEY_PAY_WC_FILE ),
			array( 'wc-blocks-registry', 'wc-settings', 'wp-element', 'wp-html-entities' ),
			VEY_PAY_WC_VERSION,
			true
		);
		return array( 'vey-pay-blocks' );
	}

	/**
	 * Data handed to the script. Nothing secret goes here.
	 *
	 * @return array
	 */
	public function get_payment_method_data() {
		return array(
			'title'       => $this->get_setting( 'title' ),
			'description' => $this->get_setting( 'description' ),
			'supports'    => array( 'products' ),
		);
	}
}
