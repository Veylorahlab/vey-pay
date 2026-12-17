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
 * External function that starts a VEY Pay payment.
 *
 * @package    paygw_veypay
 * @copyright  2026 The Veylorah Project
 * @license    http://www.gnu.org/copyleft/gpl.html GNU GPL v3 or later
 */

namespace paygw_veypay\external;

defined('MOODLE_INTERNAL') || die();

global $CFG;
require_once($CFG->libdir . '/externallib.php');

// Moodle 4.1 has the external API in the global namespace, 4.2 and later in core_external.
if (!class_exists(\core_external\external_api::class)) {
    class_alias(\external_api::class, \core_external\external_api::class);
    class_alias(\external_function_parameters::class, \core_external\external_function_parameters::class);
    class_alias(\external_single_structure::class, \core_external\external_single_structure::class);
    class_alias(\external_value::class, \core_external\external_value::class);
}

use core_external\external_api;
use core_external\external_function_parameters;
use core_external\external_single_structure;
use core_external\external_value;
use core_payment\helper;
use paygw_veypay\client;
use paygw_veypay\service;

/**
 * Creates an invoice on the merchant's VEY Pay gateway and returns the payment page address.
 *
 * @package    paygw_veypay
 * @copyright  2026 The Veylorah Project
 * @license    http://www.gnu.org/copyleft/gpl.html GNU GPL v3 or later
 */
class start_payment extends external_api {
    /**
     * Describes the parameters.
     *
     * @return external_function_parameters
     */
    public static function execute_parameters(): external_function_parameters {
        return new external_function_parameters([
            'component' => new external_value(PARAM_COMPONENT, 'Component'),
            'paymentarea' => new external_value(PARAM_AREA, 'Payment area in the component'),
            'itemid' => new external_value(PARAM_INT, 'An identifier for payment area in the component'),
            'description' => new external_value(PARAM_TEXT, 'Description of the payment', VALUE_DEFAULT, ''),
        ]);
    }

    /**
     * Create (or reuse) an invoice and return where to send the learner.
     *
     * @param string $component
     * @param string $paymentarea
     * @param int $itemid
     * @param string $description
     * @return array
     */
    public static function execute(string $component, string $paymentarea, int $itemid, string $description = ''): array {
        global $CFG, $DB, $USER;

        $params = self::validate_parameters(self::execute_parameters(), [
            'component' => $component,
            'paymentarea' => $paymentarea,
            'itemid' => $itemid,
            'description' => $description,
        ]);
        // Only a signed in, non guest user can pay. The service provider of the component decides what
        // may be bought and for how much.
        require_login(null, false, null, false, true);
        if (isguestuser()) {
            throw new \require_login_exception('Guests cannot pay');
        }

        $config = helper::get_gateway_configuration(
            $params['component'],
            $params['paymentarea'],
            $params['itemid'],
            service::GATEWAY
        );
        $payable = helper::get_payable($params['component'], $params['paymentarea'], $params['itemid']);
        $currency = $payable->get_currency();
        $surcharge = helper::get_gateway_surcharge('veypay');
        $cost = helper::get_rounded_cost($payable->get_amount(), $currency, $surcharge);
        if ($cost <= 0) {
            throw new \moodle_exception('invalidamount', 'paygw_veypay');
        }
        $fiat = number_format($cost, 2, '.', '');
        $client = service::client_for($config);
        if (!$client->is_configured()) {
            throw new \moodle_exception('gatewaynotconfigured', 'paygw_veypay');
        }

        $amount = [];
        if (($config['pricemode'] ?? 'gateway') === 'fixed') {
            $vey = client::vey_from_fixed_rate($fiat, (string) ($config['fixedrate'] ?? ''));
            if ($vey === null) {
                throw new \moodle_exception('invalidamount', 'paygw_veypay');
            }
            $amount = ['amount_vey' => $vey];
        } else {
            $amount = ['fiat_amount' => $fiat, 'currency' => $currency];
        }

        // Reuse a payable invoice when the learner clicks again.
        $accountid = (int) $payable->get_account_id();
        $existing = $DB->get_records_select(
            'paygw_veypay',
            'userid = :userid AND component = :component AND paymentarea = :area AND itemid = :itemid
                AND accountid = :accountid AND paymentid IS NULL AND invoiceid <> :empty',
            [
                'userid' => $USER->id, 'component' => $params['component'], 'area' => $params['paymentarea'],
                'itemid' => $params['itemid'], 'accountid' => $accountid, 'empty' => '',
            ],
            'id DESC',
            '*',
            0,
            1
        );
        foreach ($existing as $record) {
            try {
                $invoice = $client->get_invoice($record->invoiceid);
            } catch (\moodle_exception $e) {
                continue;
            }
            if (
                isset($amount['fiat_amount']) && client::is_reusable($invoice, $fiat, $currency)
                && hash_equals((string) $record->amountatomic, (string) ($invoice['amount_atomic'] ?? ''))
            ) {
                return ['url' => $client->payment_url($record->invoiceid), 'recordid' => (int) $record->id];
            }
        }

        $now = time();
        $record = (object) [
            'accountid' => $accountid,
            'component' => $params['component'],
            'paymentarea' => $params['paymentarea'],
            'itemid' => $params['itemid'],
            'userid' => $USER->id,
            'invoiceid' => '',
            'amountatomic' => '',
            'fiatamount' => $fiat,
            'currency' => $currency,
            'status' => 'new',
            'paymentid' => null,
            'timecreated' => $now,
            'timemodified' => $now,
        ];
        $record->id = $DB->insert_record('paygw_veypay', $record);

        $returnurl = new \moodle_url('/payment/gateway/veypay/return.php', ['id' => $record->id]);
        $body = $amount + [
            'description' => \core_text::substr(clean_param($params['description'], PARAM_NOTAGS), 0, 200),
            'external_id' => (string) $record->id,
            'webhook_url' => $CFG->wwwroot . '/payment/gateway/veypay/webhook.php',
            'success_url' => $returnurl->out(false),
            'cancel_url' => $returnurl->out(false, ['cancel' => 1]),
        ];
        if (!empty($config['confirmations'])) {
            $body['confirmations'] = (int) $config['confirmations'];
        }
        try {
            $invoice = $client->create_invoice($body, 'moodle-' . substr(sha1($CFG->wwwroot), 0, 12) . '-' . $record->id);
        } catch (\moodle_exception $e) {
            $DB->delete_records('paygw_veypay', ['id' => $record->id]);
            throw $e;
        }
        if (empty($invoice['id']) || !is_string($invoice['id']) || empty($invoice['amount_atomic'])) {
            $DB->delete_records('paygw_veypay', ['id' => $record->id]);
            throw new \moodle_exception('gatewayerror', 'paygw_veypay', '', 'unexpected answer');
        }
        $DB->update_record('paygw_veypay', (object) [
            'id' => $record->id,
            'invoiceid' => $invoice['id'],
            'amountatomic' => (string) $invoice['amount_atomic'],
            'status' => is_string($invoice['status'] ?? null) ? $invoice['status'] : 'pending',
            'timemodified' => time(),
        ]);

        return ['url' => $client->payment_url($invoice['id']), 'recordid' => (int) $record->id];
    }

    /**
     * Describes the return value.
     *
     * @return external_single_structure
     */
    public static function execute_returns(): external_single_structure {
        return new external_single_structure([
            'url' => new external_value(PARAM_URL, 'Address of the VEY Pay payment page'),
            'recordid' => new external_value(PARAM_INT, 'Internal payment reference'),
        ]);
    }
}
