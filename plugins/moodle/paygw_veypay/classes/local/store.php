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
 * Storage used by the payment processor.
 *
 * @package    paygw_veypay
 * @copyright  2026 The Veylorah Project
 * @license    http://www.gnu.org/copyleft/gpl.html GNU GPL v3 or later
 */

namespace paygw_veypay\local;

defined('MOODLE_INTERNAL') || die();

/**
 * What the processor needs from storage. Implemented on the database by {@see db_store}.
 *
 * @package    paygw_veypay
 * @copyright  2026 The Veylorah Project
 * @license    http://www.gnu.org/copyleft/gpl.html GNU GPL v3 or later
 */
interface store {
    /**
     * Find the payment record for a gateway invoice.
     *
     * @param string $invoiceid Invoice id on the gateway.
     * @return \stdClass|null
     */
    public function find_by_invoice(string $invoiceid): ?\stdClass;

    /**
     * Gateway settings of the payment account a record belongs to.
     *
     * @param \stdClass $record Payment record.
     * @return array|null Keys gatewayurl, apikey, webhooksecret, ... or null when not available.
     */
    public function get_config(\stdClass $record): ?array;

    /**
     * Remember a webhook event id.
     *
     * @param string $eventid Event id.
     * @return bool True the first time an id is seen, false for a replay.
     */
    public function remember_event(string $eventid): bool;

    /**
     * Forget an event id so that a retry is accepted.
     *
     * @param string $eventid Event id.
     */
    public function forget_event(string $eventid): void;

    /**
     * Store the invoice status.
     *
     * @param \stdClass $record Payment record, updated in place.
     * @param string $status Invoice status.
     */
    public function update_status(\stdClass $record, string $status): void;

    /**
     * Run the delivery at most once for a record.
     *
     * Under a lock the record is read again. When it already has a payment id nothing is run. Otherwise
     * $work is run; the id it returns is stored on the record. If $work throws, nothing is stored and
     * the exception is passed on, so a later retry can deliver.
     *
     * @param \stdClass $record Payment record, updated in place.
     * @param callable $work Returns the Moodle payment id.
     * @return bool True when $work ran and succeeded, false when it was already delivered.
     */
    public function deliver_once(\stdClass $record, callable $work): bool;
}
