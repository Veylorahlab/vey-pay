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
 * Privacy API implementation for paygw_veypay.
 *
 * @package    paygw_veypay
 * @copyright  2026 The Veylorah Project
 * @license    http://www.gnu.org/copyleft/gpl.html GNU GPL v3 or later
 */

namespace paygw_veypay\privacy;

use core_payment\privacy\paygw_provider;
use core_privacy\local\metadata\collection;
use core_privacy\local\request\writer;

defined('MOODLE_INTERNAL') || die();

/**
 * Privacy API implementation for paygw_veypay.
 *
 * @package    paygw_veypay
 * @copyright  2026 The Veylorah Project
 * @license    http://www.gnu.org/copyleft/gpl.html GNU GPL v3 or later
 */
class provider implements \core_privacy\local\metadata\provider, paygw_provider {
    /**
     * Describe the data stored and sent by this plugin.
     *
     * @param collection $collection The collection to add to.
     * @return collection
     */
    public static function get_metadata(collection $collection): collection {
        $collection->add_database_table('paygw_veypay', [
            'userid' => 'privacy:metadata:paygw_veypay:userid',
            'component' => 'privacy:metadata:paygw_veypay:component',
            'paymentarea' => 'privacy:metadata:paygw_veypay:paymentarea',
            'itemid' => 'privacy:metadata:paygw_veypay:itemid',
            'invoiceid' => 'privacy:metadata:paygw_veypay:invoiceid',
            'amountatomic' => 'privacy:metadata:paygw_veypay:amountatomic',
            'fiatamount' => 'privacy:metadata:paygw_veypay:fiatamount',
            'currency' => 'privacy:metadata:paygw_veypay:currency',
            'status' => 'privacy:metadata:paygw_veypay:status',
            'paymentid' => 'privacy:metadata:paygw_veypay:paymentid',
            'timecreated' => 'privacy:metadata:paygw_veypay:timecreated',
        ], 'privacy:metadata:paygw_veypay');

        // Only the gateway address entered by the site administrator is contacted.
        $collection->add_external_location_link('veypay_gateway', [
            'reference' => 'privacy:metadata:gateway:reference',
            'amount' => 'privacy:metadata:gateway:amount',
            'description' => 'privacy:metadata:gateway:description',
        ], 'privacy:metadata:gateway');

        return $collection;
    }

    /**
     * Export all user data for the specified payment record, and the given context.
     *
     * @param \context $context Context
     * @param array $subcontext The location within the current context that the payment data belongs
     * @param \stdClass $payment The payment record
     */
    public static function export_payment_data(\context $context, array $subcontext, \stdClass $payment) {
        global $DB;

        $subcontext[] = get_string('gatewayname', 'paygw_veypay');
        $record = $DB->get_record('paygw_veypay', ['paymentid' => $payment->id]);
        if (!$record) {
            return;
        }
        writer::with_context($context)->export_data($subcontext, (object) [
            'invoiceid' => $record->invoiceid,
            'amountatomic' => $record->amountatomic,
            'fiatamount' => $record->fiatamount,
            'currency' => $record->currency,
            'status' => $record->status,
        ]);
    }

    /**
     * Delete all user data related to the given payments.
     *
     * @param string $paymentsql SQL query that selects payment.id field for the payments
     * @param array $paymentparams Array of parameters for $paymentsql
     */
    public static function delete_data_for_payment_sql(string $paymentsql, array $paymentparams) {
        global $DB;

        $DB->delete_records_select('paygw_veypay', "paymentid IN ({$paymentsql})", $paymentparams);
    }
}
