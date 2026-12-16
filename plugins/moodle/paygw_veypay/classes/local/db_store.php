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
 * Database storage for the payment processor.
 *
 * @package    paygw_veypay
 * @copyright  2026 The Veylorah Project
 * @license    http://www.gnu.org/copyleft/gpl.html GNU GPL v3 or later
 */

namespace paygw_veypay\local;

defined('MOODLE_INTERNAL') || die();

/**
 * Stores payment records and webhook event ids in the database.
 *
 * @package    paygw_veypay
 * @copyright  2026 The Veylorah Project
 * @license    http://www.gnu.org/copyleft/gpl.html GNU GPL v3 or later
 */
class db_store implements store {
    /** @var string Table of payment records. */
    const TABLE = 'paygw_veypay';

    /** @var string Table of seen webhook event ids. */
    const EVENTS = 'paygw_veypay_event';

    /**
     * {@inheritdoc}
     */
    public function find_by_invoice(string $invoiceid): ?\stdClass {
        global $DB;
        $record = $DB->get_record(self::TABLE, ['invoiceid' => $invoiceid]);
        return $record ?: null;
    }

    /**
     * {@inheritdoc}
     */
    public function get_config(\stdClass $record): ?array {
        $account = new \core_payment\account((int) $record->accountid);
        // A payment that is already on its way is honoured even if the account was disabled since.
        $gateway = $account->get_gateways()['veypay'] ?? null;
        return $gateway ? $gateway->get_configuration() : null;
    }

    /**
     * {@inheritdoc}
     */
    public function remember_event(string $eventid): bool {
        global $DB;
        $hash = sha1($eventid);
        if ($DB->record_exists(self::EVENTS, ['eventhash' => $hash])) {
            return false;
        }
        try {
            $DB->insert_record(self::EVENTS, (object) ['eventhash' => $hash, 'timecreated' => time()]);
        } catch (\dml_exception $e) {
            // A parallel request stored it first (unique index).
            return false;
        }
        return true;
    }

    /**
     * {@inheritdoc}
     */
    public function forget_event(string $eventid): void {
        global $DB;
        $DB->delete_records(self::EVENTS, ['eventhash' => sha1($eventid)]);
    }

    /**
     * {@inheritdoc}
     */
    public function update_status(\stdClass $record, string $status): void {
        global $DB;
        if ($record->status === $status) {
            return;
        }
        $record->status = $status;
        $record->timemodified = time();
        $DB->update_record(self::TABLE, (object) [
            'id' => $record->id,
            'status' => $status,
            'timemodified' => $record->timemodified,
        ]);
    }

    /**
     * {@inheritdoc}
     */
    public function deliver_once(\stdClass $record, callable $work): bool {
        global $DB;
        $factory = \core\lock\lock_config::get_lock_factory('paygw_veypay');
        $lock = $factory->get_lock('record' . $record->id, 30);
        if (!$lock) {
            throw new \moodle_exception('deliveryfailed', 'paygw_veypay');
        }
        try {
            $fresh = $DB->get_record(self::TABLE, ['id' => $record->id], '*', MUST_EXIST);
            if (!empty($fresh->paymentid)) {
                $record->paymentid = $fresh->paymentid;
                return false;
            }
            $transaction = $DB->start_delegated_transaction();
            try {
                $paymentid = (int) $work();
                $DB->update_record(self::TABLE, (object) [
                    'id' => $record->id,
                    'paymentid' => $paymentid,
                    'timemodified' => time(),
                ]);
                $transaction->allow_commit();
            } catch (\Throwable $e) {
                $transaction->rollback($e);
            }
            $record->paymentid = $paymentid;
            return true;
        } finally {
            $lock->release();
        }
    }
}
