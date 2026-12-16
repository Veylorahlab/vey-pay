<?php
/**
 * Plugin Name:       VEY Pay for LearnPress
 * Description:       Sell LearnPress courses for Veylorah (VEY) through your own self-hosted VEY Pay gateway. WooCommerce is not needed.
 * Version:           1.0.0
 * Requires at least: 6.4
 * Requires PHP:      7.4
 * Requires Plugins:  learnpress
 * Author:            The Veylorah Project
 * License:           BSD-3-Clause
 * Text Domain:       vey-pay
 *
 * @package VEY_Pay
 */

defined( 'ABSPATH' ) || exit;

define( 'VEY_PAY_LP_VERSION', '1.0.0' );
define( 'VEY_PAY_LP_DIR', plugin_dir_path( __FILE__ ) );

/**
 * Load the gateway once LearnPress is there.
 *
 * @return bool Whether the gateway classes are available.
 */
function vey_pay_lp_load() {
	if ( class_exists( 'LP_Gateway_VEY_Pay' ) ) {
		return true;
	}
	if ( ! class_exists( 'LP_Gateway_Abstract' ) ) {
		return false;
	}
	require_once VEY_PAY_LP_DIR . 'includes/class-vey-pay-client.php';
	require_once VEY_PAY_LP_DIR . 'includes/class-lp-gateway-vey-pay.php';
	require_once VEY_PAY_LP_DIR . 'includes/class-vey-pay-lp-webhook.php';
	return true;
}

/**
 * Register the gateway with LearnPress.
 *
 * LearnPress builds its gateway list from this filter (LP_Gateways::init)
 * and creates an instance of each class name it is given.
 *
 * @param array $methods Gateway classes by ID.
 * @return array
 */
function vey_pay_lp_register( $methods ) {
	if ( vey_pay_lp_load() ) {
		$methods['vey-pay'] = 'LP_Gateway_VEY_Pay';
	}
	return $methods;
}
add_filter( 'learn-press/payment-methods', 'vey_pay_lp_register' );

add_action(
	'rest_api_init',
	static function () {
		if ( vey_pay_lp_load() ) {
			VEY_Pay_LP_Webhook::register_route();
		}
	}
);
