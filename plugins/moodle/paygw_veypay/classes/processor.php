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
 * Handles webhooks and invoice updates, and delivers paid orders exactly once.
 *
 * @package    paygw_veypay
 * @copyright  2026 The Veylorah Project
 * @license    http://www.gnu.org/copyleft/gpl.html GNU GPL v3 or later
 */

namespace paygw_veypay;

use paygw_veypay\local\store;

defined('MOODLE_INTERNAL') || die();

/**
 * The payment logic, free of Moodle database and payment calls so it can be unit tested.
 *
 * @package    paygw_veypay
 * @copyright  2026 The Veylorah Project
 * @license    http://www.gnu.org/copyleft/gpl.html GNU GPL v3 or later
 */
class processor {
    /** @var store Storage. */
    private $store;

    /** @var callable function(array $config): client */
    private $clientfactory;

    /** @var callable function(\stdClass $record): int Saves the Moodle payment, delivers the order and returns the payment id. */
    private $deliver;

    /**
     * Constructor.
     *
     * @param store $store Storage.
     * @param callable $clientfactory Builds a client from the gateway settings.
     * @param callable $deliver Saves the payment and delivers the order, returns the payment id, throws on failure.
     */
    public function __construct(store $store, callable $clientfactory, callable $deliver) {
        $this->store = $store;
        $this->clientfactory = $clientfactory;
        $this->deliver = $deliver;
    }

    /**
     * Handle one webhook request.
     *
     * Checks the signature and its timestamp, refuses replays, then asks the gateway for the invoice as it
     * stands now instead of trusting the event body.
     *
     * @param string $payload Raw request body.
     * @param string $header Value of the X-VeyPay-Signature header.
     * @return array [HTTP status code, array to return as JSON]
     */
    public function handle_webhook(string $payload, string $header): array {
        $event = json_decode($payload, true);
        if (!is_array($event) || empty($event['id']) || !is_string($event['id'])
                || empty($event['data']['id']) || !is_string($event['data']['id'])) {
            return [400, ['error' => 'bad payload']];
        }
        $record = $this->store->find_by_invoice($event['data']['id']);
        if (!$record) {
            return [200, ['ignored' => 'no matching order']];
        }
        $config = $this->store->get_config($record);
        if (!$config || !client::verify_signature($payload, $header, (string) ($config['webhooksecret'] ?? ''))) {
            return [401, ['error' => 'bad signature']];
        }
        if (!isset($event['data']['external_id']) || (string) $event['data']['external_id'] !== (string) $record->id) {
            return [200, ['ignored' => 'no matching order']];
        }
        // Replay protection: each signed event is acted on once.
        if (!$this->store->remember_event($event['id'])) {
            return [200, ['duplicate' => true]];
        }
        try {
            $this->sync($record, $config);
        } catch (\Throwable $e) {
            // Let the gateway retry this event later.
            $this->store->forget_event($event['id']);
            return [503, ['error' => 'could not process the event']];
        }
        return [200, ['ok' => true]];
    }

    /**
     * Bring a payment record in line with the invoice on the gateway, delivering the order once if it is paid.
     *
     * @param \stdClass $record Payment record.
     * @param array|null $config Gateway settings, loaded when not given.
     * @return string 'delivered', 'mismatch' or the invoice status.
     * @throws \moodle_exception When the invoice cannot be fetched or delivery fails.
     */
    public function sync(\stdClass $record, ?array $config = null): string {
        $config = $config ?? $this->store->get_config($record);
        if (!$config) {
            throw new \moodle_exception('gatewaynotconfigured', 'paygw_veypay');
        }
        $client = ($this->clientfactory)($config);
        $invoice = $client->get_invoice((string) $record->invoiceid);
        if (!isset($invoice['status'], $invoice['amount_atomic']) || !is_string($invoice['status'])) {
            throw new \moodle_exception('gatewayerror', 'paygw_veypay', '', 'unexpected answer');
        }
        $status = $invoice['status'];
        if (!hash_equals((string) $record->amountatomic, (string) $invoice['amount_atomic'])) {
            $this->store->update_status($record, 'mismatch');
            return 'mismatch';
        }
        if (!client::is_paid_status($status)) {
            $this->store->update_status($record, $status);
            return $status;
        }
        $deliver = $this->deliver;
        $this->store->deliver_once($record, static function () use ($deliver, $record) {
            return $deliver($record);
        });
        $this->store->update_status($record, $status);
        return 'delivered';
    }
}
