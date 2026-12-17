<?php
// This file is part of Moodle - http://moodle.org/
//
// Moodle is free software: you can redistribute it and/or modify
// it under the terms of the GNU General Public License as published by
// the Free Software Foundation, either version 3 of the License, or
// (at your option) any later version.
//
// Moodle is distributed in the hope that it will be useful,
// but WITHOUT ANY WARRANTY; without even the implied warranty of
// MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
// GNU General Public License for more details.
//
// You should have received a copy of the GNU General Public License
// along with Moodle.  If not, see <http://www.gnu.org/licenses/>.

/**
 * Strings for component 'paygw_veypay', language 'en'.
 *
 * @package    paygw_veypay
 * @copyright  2026 The Veylorah Project
 * @license    http://www.gnu.org/copyleft/gpl.html GNU GPL v3 or later
 */

defined('MOODLE_INTERNAL') || die();

$string['apikey'] = 'API key';
$string['apikey_help'] = 'The API key created on your VEY Pay gateway. It is only used by your Moodle server and is never sent to learners.';
$string['cleanuptask'] = 'Clean up old VEY Pay records';
$string['confirmations'] = 'Confirmations';
$string['confirmations_help'] = 'Optional. How many confirmations the gateway should wait for before an invoice counts as paid. Leave empty to use the gateway default.';
$string['deliveryfailed'] = 'The payment was received but the purchase could not be delivered. It will be retried.';
$string['fixedrate'] = 'Fixed rate (price of 1 VEY)';
$string['fixedrate_help'] = 'The price of one VEY in the course currency, for example 0.25 for 0.25 GBP per VEY. Up to 6 decimal places.';
$string['gatewaycannotbeenabled'] = 'The gateway cannot be enabled until the gateway URL, API key and webhook secret are set.';
$string['gatewaydescription'] = 'VEY Pay lets learners pay in VEY through your own VEY Pay gateway. Payments go straight to your wallet.';
$string['gatewayerror'] = 'The VEY Pay gateway reported a problem: {$a}';
$string['gatewayname'] = 'VEY Pay';
$string['gatewaynotconfigured'] = 'VEY Pay is not configured for this payment account.';
$string['gatewayurl'] = 'Gateway URL';
$string['gatewayurl_help'] = 'The address of your own VEY Pay gateway, for example https://pay.example.com. Must use https.';
$string['invalidamount'] = 'The amount to pay is not valid.';
$string['invalidconfirmations'] = 'Enter a whole number from 1 to 100, or leave empty.';
$string['invalidgatewayurl'] = 'Enter a valid https address.';
$string['invalidrate'] = 'Enter a positive number with up to 6 decimal places.';
$string['nopaymentrecord'] = 'This VEY Pay payment could not be found.';
$string['pluginname'] = 'VEY Pay';
$string['pluginname_desc'] = 'The VEY Pay plugin lets you receive payments in VEY through your own VEY Pay gateway.';
$string['pricemode'] = 'Price conversion';
$string['pricemode_fixed'] = 'Fixed rate set here';
$string['pricemode_gateway'] = 'Rates set on the gateway';
$string['pricemode_help'] = 'Rates set on the gateway uses the exchange rate you entered on your VEY Pay gateway for the course currency. Fixed rate uses the rate below instead.';
$string['privacy:metadata:gateway'] = 'Details of each payment are sent to the VEY Pay gateway address that the site administrator configured.';
$string['privacy:metadata:gateway:amount'] = 'The amount and currency to pay.';
$string['privacy:metadata:gateway:description'] = 'A short description of what is being bought.';
$string['privacy:metadata:gateway:reference'] = 'An internal payment reference number. No name or email address is sent.';
$string['privacy:metadata:paygw_veypay'] = 'Stores the VEY Pay invoices created for payments.';
$string['privacy:metadata:paygw_veypay:amountatomic'] = 'The amount of the invoice in the smallest VEY unit.';
$string['privacy:metadata:paygw_veypay:component'] = 'The component that was paid for.';
$string['privacy:metadata:paygw_veypay:currency'] = 'The currency of the payment.';
$string['privacy:metadata:paygw_veypay:fiatamount'] = 'The amount charged in the site currency.';
$string['privacy:metadata:paygw_veypay:invoiceid'] = 'The invoice identifier on the VEY Pay gateway.';
$string['privacy:metadata:paygw_veypay:itemid'] = 'The item that was paid for.';
$string['privacy:metadata:paygw_veypay:paymentarea'] = 'The payment area of the component.';
$string['privacy:metadata:paygw_veypay:paymentid'] = 'The Moodle payment the invoice belongs to.';
$string['privacy:metadata:paygw_veypay:status'] = 'The status of the invoice.';
$string['privacy:metadata:paygw_veypay:timecreated'] = 'The time the invoice was created.';
$string['privacy:metadata:paygw_veypay:userid'] = 'The user who started the payment.';
$string['returnconfirmed'] = 'Your payment was received. Thank you.';
$string['returnexpired'] = 'The invoice expired before a payment was received. Please start the payment again.';
$string['returnpayagain'] = 'Open the payment page';
$string['returnpending'] = 'Waiting for your payment to be confirmed. This page refreshes by itself.';
$string['returntitle'] = 'VEY Pay payment';
$string['webhooksecret'] = 'Webhook secret';
$string['webhooksecret_help'] = 'The webhook secret of your VEY Pay gateway, used to check that payment notices are genuine.';
