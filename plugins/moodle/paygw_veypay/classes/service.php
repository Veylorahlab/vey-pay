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
 * Wires the payment processor to Moodle.
 *
 * @package    paygw_veypay
 * @copyright  2026 The Veylorah Project
 * @license    http://www.gnu.org/copyleft/gpl.html GNU GPL v3 or later
 */

namespace paygw_veypay;

use core_payment\helper;
use paygw_veypay\local\db_store;

defined('MOODLE_INTERNAL') || die();

/**
 * Builds the processor and clients that use Moodle's database, payment API and curl wrapper.
 *
 * @package    paygw_veypay
 * @copyright  2026 The Veylorah Project
 * @license    http://www.gnu.org/copyleft/gpl.html GNU GPL v3 or later
 */
class service {
    /** @var string Gateway name as used by the Moodle payment API. */
    const GATEWAY = 'veypay';

    /**
     * Client for a payment account's gateway settings.
     *
     * @param array $config Gateway settings.
     * @return client
     */
    public static function client_for(array $config): client {
        return new client((string) ($config['gatewayurl'] ?? ''), (string) ($config['apikey'] ?? ''));
    }

    /**
     * The processor that works on the real database and payment API.
     *
     * @return processor
     */
    public static function processor(): processor {
        return new processor(new db_store(), [self::class, 'client_for'], [self::class, 'deliver']);
    }

    /**
     * Save the Moodle payment and deliver the order. Called at most once per record.
     *
     * @param \stdClass $record Payment record.
     * @return int Payment id.
     * @throws \moodle_exception When the order could not be delivered.
     */
    public static function deliver(\stdClass $record): int {
        $paymentid = helper::save_payment(
            (int) $record->accountid,
            $record->component,
            $record->paymentarea,
            (int) $record->itemid,
            (int) $record->userid,
            (float) $record->fiatamount,
            $record->currency,
            self::GATEWAY
        );
        $delivered = helper::deliver_order(
            $record->component,
            $record->paymentarea,
            (int) $record->itemid,
            $paymentid,
            (int) $record->userid
        );
        if (!$delivered) {
            throw new \moodle_exception('deliveryfailed', 'paygw_veypay');
        }
        return $paymentid;
    }
}
