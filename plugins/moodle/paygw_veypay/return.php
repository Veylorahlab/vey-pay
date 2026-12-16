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
 * Where the learner lands after the VEY Pay payment page.
 *
 * The page never trusts the browser: it asks the gateway for the invoice and delivers the purchase
 * through the same once-only path as the webhook.
 *
 * @package    paygw_veypay
 * @copyright  2026 The Veylorah Project
 * @license    http://www.gnu.org/copyleft/gpl.html GNU GPL v3 or later
 */

require_once(__DIR__ . '/../../../config.php');

$id = required_param('id', PARAM_INT);
$cancel = optional_param('cancel', 0, PARAM_BOOL);

require_login(null, false);
if (isguestuser()) {
    throw new \require_login_exception('Guests cannot pay');
}

$record = $DB->get_record('paygw_veypay', ['id' => $id]);
if (!$record || (int) $record->userid !== (int) $USER->id) {
    throw new \moodle_exception('nopaymentrecord', 'paygw_veypay');
}

$PAGE->set_context(context_system::instance());
$PAGE->set_url(new moodle_url('/payment/gateway/veypay/return.php', ['id' => $id]));
$PAGE->set_pagelayout('standard');
$PAGE->set_title(get_string('returntitle', 'paygw_veypay'));
$PAGE->set_heading(get_string('returntitle', 'paygw_veypay'));

$successurl = \core_payment\helper::get_success_url($record->component, $record->paymentarea, (int) $record->itemid);

if (!empty($record->paymentid)) {
    redirect($successurl, get_string('returnconfirmed', 'paygw_veypay'), null, \core\output\notification::NOTIFY_SUCCESS);
}

$status = (string) $record->status;
try {
    $status = \paygw_veypay\service::processor()->sync($record);
} catch (\moodle_exception $e) {
    debugging($e->getMessage(), DEBUG_DEVELOPER);
}

if ($status === 'delivered') {
    redirect($successurl, get_string('returnconfirmed', 'paygw_veypay'), null, \core\output\notification::NOTIFY_SUCCESS);
}

$config = (new \paygw_veypay\local\db_store())->get_config($record);
$payurl = null;
if ($config && $record->invoiceid !== '') {
    $payurl = \paygw_veypay\service::client_for($config)->payment_url($record->invoiceid);
}

if (in_array($status, ['pending', 'seen', 'underpaid'], true) && !$cancel) {
    header('Refresh: 10');
}

echo $OUTPUT->header();
if ($status === 'expired') {
    echo $OUTPUT->notification(get_string('returnexpired', 'paygw_veypay'), \core\output\notification::NOTIFY_WARNING);
} else {
    echo $OUTPUT->notification(get_string('returnpending', 'paygw_veypay'), \core\output\notification::NOTIFY_INFO);
    if ($payurl) {
        echo html_writer::div(
            html_writer::link($payurl, get_string('returnpayagain', 'paygw_veypay'), ['class' => 'btn btn-primary'])
        );
    }
}
echo $OUTPUT->footer();
