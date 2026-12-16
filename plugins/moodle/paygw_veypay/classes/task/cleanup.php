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
 * Scheduled task that removes old VEY Pay records.
 *
 * @package    paygw_veypay
 * @copyright  2026 The Veylorah Project
 * @license    http://www.gnu.org/copyleft/gpl.html GNU GPL v3 or later
 */

namespace paygw_veypay\task;

defined('MOODLE_INTERNAL') || die();

/**
 * Removes webhook event ids that can no longer be replayed and payment attempts that were never paid.
 *
 * @package    paygw_veypay
 * @copyright  2026 The Veylorah Project
 * @license    http://www.gnu.org/copyleft/gpl.html GNU GPL v3 or later
 */
class cleanup extends \core\task\scheduled_task {
    /**
     * Name of the task.
     *
     * @return string
     */
    public function get_name(): string {
        return get_string('cleanuptask', 'paygw_veypay');
    }

    /**
     * Run the task.
     */
    public function execute() {
        global $DB;
        // A signature older than five minutes is refused, so a day is far more than enough.
        $DB->delete_records_select('paygw_veypay_event', 'timecreated < ?', [time() - DAYSECS]);
        // Attempts that never received a payment. Paid ones are kept with their Moodle payment.
        $DB->delete_records_select('paygw_veypay', 'paymentid IS NULL AND timecreated < ?', [time() - 30 * DAYSECS]);
    }
}
