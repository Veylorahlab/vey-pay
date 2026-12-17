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
 * Tests for the database storage and the once-only delivery.
 *
 * @package    paygw_veypay
 * @category   test
 * @copyright  2026 The Veylorah Project
 * @license    http://www.gnu.org/copyleft/gpl.html GNU GPL v3 or later
 */

namespace paygw_veypay;

use paygw_veypay\local\db_store;

/**
 * Tests for the database storage and the once-only delivery.
 *
 * @package    paygw_veypay
 * @category   test
 * @copyright  2026 The Veylorah Project
 * @license    http://www.gnu.org/copyleft/gpl.html GNU GPL v3 or later
 * @covers     \paygw_veypay\local\db_store
 * @covers     \paygw_veypay\processor
 */
final class db_store_test extends \advanced_testcase {
    /**
     * Create a payment record.
     *
     * @return \stdClass
     */
    private function make_record(): \stdClass {
        global $DB;
        $record = (object) [
            'accountid' => 1, 'component' => 'enrol_fee', 'paymentarea' => 'fee', 'itemid' => 5, 'userid' => 2,
            'invoiceid' => 'inv_1', 'amountatomic' => '40000000000000', 'fiatamount' => '20.00', 'currency' => 'GBP',
            'status' => 'pending', 'paymentid' => null, 'timecreated' => time(), 'timemodified' => time(),
        ];
        $record->id = $DB->insert_record('paygw_veypay', $record);
        return $record;
    }

    /**
     * Work runs once; a second call does nothing.
     */
    public function test_deliver_once_runs_the_work_once(): void {
        $this->resetAfterTest();
        $store = new db_store();
        $record = $this->make_record();
        $runs = 0;
        $work = function () use (&$runs) {
            $runs++;
            return 42;
        };
        $this->assertTrue($store->deliver_once($record, $work));
        $again = $store->find_by_invoice('inv_1');
        $this->assertSame('42', (string) $again->paymentid);
        $this->assertFalse($store->deliver_once($again, $work));
        $this->assertSame(1, $runs);
    }

    /**
     * A failing delivery leaves the record undelivered so a retry can succeed.
     */
    public function test_failed_delivery_can_be_retried(): void {
        global $DB;
        $this->resetAfterTest();
        // The delivery rolls its transaction back, so the test must not run inside the reset transaction.
        $this->preventResetByRollback();
        $store = new db_store();
        $record = $this->make_record();
        try {
            $store->deliver_once($record, function () use ($DB) {
                $DB->set_field('paygw_veypay', 'status', 'partial', ['id' => 1]);
                throw new \moodle_exception('deliveryfailed', 'paygw_veypay');
            });
            $this->fail('Expected an exception');
        } catch (\moodle_exception $e) {
            $this->assertNull($store->find_by_invoice('inv_1')->paymentid);
        }
        $this->assertTrue($store->deliver_once($record, function () {
            return 7;
        }));
    }

    /**
     * Event ids are remembered once and can be forgotten.
     */
    public function test_events_are_remembered_once(): void {
        $this->resetAfterTest();
        $store = new db_store();
        $this->assertTrue($store->remember_event('evt_1'));
        $this->assertFalse($store->remember_event('evt_1'));
        $store->forget_event('evt_1');
        $this->assertTrue($store->remember_event('evt_1'));
    }
}
