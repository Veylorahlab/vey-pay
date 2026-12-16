<?php
/**
 * Plugin Name:       VEY Pay for WooCommerce
 * Description:       Accept Veylorah (VEY) at checkout through your own self-hosted VEY Pay gateway.
 * Version:           1.0.0
 * Requires at least: 6.4
 * Requires PHP:      7.4
 * Requires Plugins:  woocommerce
 * Author:            The Veylorah Project
 * License:           BSD-3-Clause
 * Text Domain:       vey-pay
 * WC requires at least: 8.3
 *
 * @package VEY_Pay
 */

defined( 'ABSPATH' ) || exit;

define( 'VEY_PAY_WC_VERSION', '1.0.0' );
define( 'VEY_PAY_WC_FILE', __FILE__ );
define( 'VEY_PAY_WC_DIR', plugin_dir_path( __FILE__ ) );

// Works with High-Performance Order Storage and with the block checkout.
add_action(
	'before_woocommerce_init',
	static function () {
		if ( class_exists( '\Automattic\WooCommerce\Utilities\FeaturesUtil' ) ) {
			\Automattic\WooCommerce\Utilities\FeaturesUtil::declare_compatibility( 'custom_order_tables', __FILE__, true );
			\Automattic\WooCommerce\Utilities\FeaturesUtil::declare_compatibility( 'cart_checkout_blocks', __FILE__, true );
		}
	}
);

add_action(
	'plugins_loaded',
	static function () {
		if ( ! class_exists( 'WC_Payment_Gateway' ) ) {
			return;
		}
		require_once VEY_PAY_WC_DIR . 'includes/class-vey-pay-client.php';
		require_once VEY_PAY_WC_DIR . 'includes/class-wc-gateway-vey-pay.php';
		require_once VEY_PAY_WC_DIR . 'includes/class-vey-pay-wc-webhook.php';

		add_filter(
			'woocommerce_payment_gateways',
			static function ( $gateways ) {
				$gateways[] = 'WC_Gateway_VEY_Pay';
				return $gateways;
			}
		);
		add_action( 'rest_api_init', array( 'VEY_Pay_WC_Webhook', 'register_route' ) );
	}
);

add_action(
	'woocommerce_blocks_loaded',
	static function () {
		if ( ! class_exists( '\Automattic\WooCommerce\Blocks\Payments\Integrations\AbstractPaymentMethodType' ) ) {
			return;
		}
		require_once VEY_PAY_WC_DIR . 'includes/class-vey-pay-wc-blocks.php';
		add_action(
			'woocommerce_blocks_payment_method_type_registration',
			static function ( $registry ) {
				$registry->register( new VEY_Pay_WC_Blocks() );
			}
		);
	}
);

/**
 * Let a shop price its products directly in VEY.
 *
 * @param array $currencies Currency names by code.
 * @return array
 */
function vey_pay_wc_add_currency( $currencies ) {
	$currencies['VEY'] = __( 'Veylorah', 'vey-pay' );
	return $currencies;
}
add_filter( 'woocommerce_currencies', 'vey_pay_wc_add_currency' );

/**
 * Symbol for the VEY currency.
 *
 * @param string $symbol   Currency symbol.
 * @param string $currency Currency code.
 * @return string
 */
function vey_pay_wc_currency_symbol( $symbol, $currency ) {
	return 'VEY' === $currency ? 'VEY' : $symbol;
}
add_filter( 'woocommerce_currency_symbol', 'vey_pay_wc_currency_symbol', 10, 2 );

add_filter(
	'plugin_action_links_' . plugin_basename( __FILE__ ),
	static function ( $links ) {
		$url = admin_url( 'admin.php?page=wc-settings&tab=checkout&section=vey_pay' );
		array_unshift( $links, '<a href="' . esc_url( $url ) . '">' . esc_html__( 'Settings', 'vey-pay' ) . '</a>' );
		return $links;
	}
);
