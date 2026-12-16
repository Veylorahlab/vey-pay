/**
 * Registers "Pay with VEY" with the WooCommerce block checkout.
 * Plain script, no build step.
 */
( function () {
	'use strict';

	var registry = window.wc && window.wc.wcBlocksRegistry;
	var settingsApi = window.wc && window.wc.wcSettings;
	if ( ! registry || ! settingsApi || ! window.wp || ! window.wp.element ) {
		return;
	}

	var settings = settingsApi.getSetting( 'vey_pay_data', {} );
	var decode = window.wp.htmlEntities.decodeEntities;
	var createElement = window.wp.element.createElement;
	var title = decode( settings.title || 'Pay with VEY' );

	function Description() {
		return createElement( 'div', null, decode( settings.description || '' ) );
	}

	registry.registerPaymentMethod( {
		name: 'vey_pay',
		label: createElement( 'span', null, title ),
		content: createElement( Description ),
		edit: createElement( Description ),
		canMakePayment: function () {
			return true;
		},
		ariaLabel: title,
		supports: {
			features: settings.supports || [ 'products' ],
		},
	} );
} )();
