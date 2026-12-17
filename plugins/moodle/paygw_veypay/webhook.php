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
 * Receives signed webhooks from the merchant's VEY Pay gateway.
 *
 * Requests are authenticated by their HMAC signature, not by a Moodle login, so there is no session.
 *
 * @package    paygw_veypay
 * @copyright  2026 The Veylorah Project
 * @license    http://www.gnu.org/copyleft/gpl.html GNU GPL v3 or later
 */

define('NO_MOODLE_COOKIES', true);
define('NO_DEBUG_DISPLAY', true);

require_once(__DIR__ . '/../../../config.php');

header('Content-Type: application/json; charset=utf-8');
header('Cache-Control: no-store');

if (($_SERVER['REQUEST_METHOD'] ?? '') !== 'POST') {
    http_response_code(405);
    echo json_encode(['error' => 'method not allowed']);
    exit;
}

$payload = (string) file_get_contents('php://input');
if (strlen($payload) > 262144) {
    http_response_code(413);
    echo json_encode(['error' => 'payload too large']);
    exit;
}
$header = (string) ($_SERVER['HTTP_X_VEYPAY_SIGNATURE'] ?? '');

[$status, $body] = \paygw_veypay\service::processor()->handle_webhook($payload, $header);
http_response_code($status);
echo json_encode($body);
