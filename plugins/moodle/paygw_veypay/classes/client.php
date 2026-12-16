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
 * Client for a merchant's own VEY Pay gateway, plus webhook verification.
 *
 * Follows the same API and signature scheme as the WordPress plugins (see docs/api.md).
 *
 * @package    paygw_veypay
 * @copyright  2026 The Veylorah Project
 * @license    http://www.gnu.org/copyleft/gpl.html GNU GPL v3 or later
 */

namespace paygw_veypay;

defined('MOODLE_INTERNAL') || die();

/**
 * Talks to the VEY Pay REST API and verifies its webhooks.
 *
 * @package    paygw_veypay
 * @copyright  2026 The Veylorah Project
 * @license    http://www.gnu.org/copyleft/gpl.html GNU GPL v3 or later
 */
class client {
    /** @var string Plugin client version, sent as the user agent. */
    const VERSION = '0.1.0';

    /** @var string Name of the webhook signature header. */
    const SIGNATURE_HEADER = 'X-VeyPay-Signature';

    /** @var int Allowed clock difference of a webhook signature, in seconds. */
    const SIGNATURE_TOLERANCE = 300;

    /** @var string Gateway base URL without a trailing slash. */
    private $baseurl;

    /** @var string API key. */
    private $apikey;

    /** @var callable|null Transport used instead of curl, for tests. */
    private $transport;

    /**
     * Constructor.
     *
     * @param string $baseurl Gateway URL, for example https://pay.example.com.
     * @param string $apikey API key created on the gateway.
     * @param callable|null $transport function(string $method, string $url, array $headers, ?string $body): array [code, body].
     */
    public function __construct(string $baseurl, string $apikey, ?callable $transport = null) {
        $this->baseurl = rtrim(trim($baseurl), '/');
        $this->apikey = trim($apikey);
        $this->transport = $transport;
    }

    /**
     * Whether a usable gateway address and key have been entered.
     *
     * @return bool
     */
    public function is_configured(): bool {
        return $this->apikey !== '' && self::is_valid_gateway_url($this->baseurl);
    }

    /**
     * Whether a gateway address is acceptable: https, or http only for the local machine.
     *
     * @param string $url Address.
     * @return bool
     */
    public static function is_valid_gateway_url(string $url): bool {
        $parts = parse_url($url);
        if (!is_array($parts) || empty($parts['scheme']) || empty($parts['host'])) {
            return false;
        }
        if (isset($parts['user']) || isset($parts['pass'])) {
            return false;
        }
        if ($parts['scheme'] === 'https') {
            return true;
        }
        return $parts['scheme'] === 'http' && in_array($parts['host'], ['localhost', '127.0.0.1', '[::1]'], true);
    }

    /**
     * Create an invoice.
     *
     * @param array $args Invoice fields, see docs/api.md.
     * @param string $idempotencykey Repeating a request with the same key returns the same invoice.
     * @return array Invoice data.
     * @throws \moodle_exception
     */
    public function create_invoice(array $args, string $idempotencykey = ''): array {
        $headers = [];
        if ($idempotencykey !== '') {
            $headers[] = 'Idempotency-Key: ' . $idempotencykey;
        }
        return $this->request('POST', '/api/v1/invoices', $args, $headers);
    }

    /**
     * Fetch an invoice.
     *
     * @param string $invoiceid Invoice id.
     * @return array Invoice data.
     * @throws \moodle_exception
     */
    public function get_invoice(string $invoiceid): array {
        return $this->request('GET', '/api/v1/invoices/' . rawurlencode($invoiceid));
    }

    /**
     * Address of the hosted payment page for an invoice.
     *
     * Built from the configured gateway address and not taken from an API response, so a learner is
     * only ever sent to the merchant's own gateway.
     *
     * @param string $invoiceid Invoice id.
     * @return string
     */
    public function payment_url(string $invoiceid): string {
        return $this->baseurl . '/pay/' . rawurlencode($invoiceid);
    }

    /**
     * Send a request to the gateway.
     *
     * @param string $method HTTP method.
     * @param string $path Path starting with a slash.
     * @param array|null $body JSON body.
     * @param array $extraheaders Extra header lines.
     * @return array Decoded JSON.
     * @throws \moodle_exception
     */
    private function request(string $method, string $path, ?array $body = null, array $extraheaders = []): array {
        if (!$this->is_configured()) {
            throw new \moodle_exception('gatewaynotconfigured', 'paygw_veypay');
        }
        $headers = array_merge([
            'Authorization: Bearer ' . $this->apikey,
            'Accept: application/json',
            'User-Agent: VEY-Pay-Moodle/' . self::VERSION,
        ], $extraheaders);
        $json = null;
        if ($body !== null) {
            $headers[] = 'Content-Type: application/json';
            $json = json_encode($body);
        }
        $transport = $this->transport ?? [self::class, 'curl_transport'];
        [$code, $raw] = $transport($method, $this->baseurl . $path, $headers, $json);
        $data = json_decode((string) $raw, true);
        if ($code < 200 || $code >= 300 || !is_array($data)) {
            $message = '';
            if (is_array($data) && isset($data['error']['message']) && is_string($data['error']['message'])) {
                $message = $data['error']['message'];
            }
            throw new \moodle_exception('gatewayerror', 'paygw_veypay', '', trim('(' . $code . ') ' . $message));
        }
        return $data;
    }

    /**
     * Default transport, using Moodle's curl wrapper (which applies the site's blocked host rules).
     *
     * @param string $method HTTP method.
     * @param string $url Full URL.
     * @param array $headers Header lines.
     * @param string|null $body Request body.
     * @return array [status code, response body]
     */
    public static function curl_transport(string $method, string $url, array $headers, ?string $body): array {
        global $CFG;
        require_once($CFG->libdir . '/filelib.php');
        $curl = new \curl();
        $curl->setHeader($headers);
        $options = [
            'CURLOPT_TIMEOUT' => 20,
            'CURLOPT_CONNECTTIMEOUT' => 10,
            'CURLOPT_FOLLOWLOCATION' => 0,
            'CURLOPT_MAXREDIRS' => 0,
        ];
        $response = $method === 'POST' ? $curl->post($url, (string) $body, $options) : $curl->get($url, null, $options);
        $info = $curl->get_info();
        return [(int) ($info['http_code'] ?? 0), is_string($response) ? $response : ''];
    }

    /**
     * Verify the signature header of a webhook.
     *
     * The header looks like "t=1700000000,v1=<hex>" where the hex value is
     * HMAC-SHA256(secret, "<t>." . raw body).
     *
     * @param string $payload Raw request body.
     * @param string $header Value of the X-VeyPay-Signature header.
     * @param string $secret Webhook secret.
     * @param int|null $now Current time, for tests.
     * @param int $tolerance Allowed clock difference in seconds.
     * @return bool
     */
    public static function verify_signature(string $payload, string $header, string $secret, ?int $now = null,
            int $tolerance = self::SIGNATURE_TOLERANCE): bool {
        if ($secret === '') {
            return false;
        }
        $timestamp = null;
        $signature = null;
        foreach (explode(',', $header) as $part) {
            $pair = explode('=', trim($part), 2);
            if (count($pair) !== 2) {
                continue;
            }
            if ($pair[0] === 't' && ctype_digit($pair[1])) {
                $timestamp = (int) $pair[1];
            } else if ($pair[0] === 'v1') {
                $signature = $pair[1];
            }
        }
        if ($timestamp === null || $signature === null) {
            return false;
        }
        $now = $now ?? time();
        if (abs($now - $timestamp) > $tolerance) {
            return false;
        }
        $expected = hash_hmac('sha256', $timestamp . '.' . $payload, $secret);
        return hash_equals($expected, $signature);
    }

    /**
     * Whether an invoice status means the money has arrived and is confirmed.
     *
     * @param string $status Invoice status.
     * @return bool
     */
    public static function is_paid_status(string $status): bool {
        return in_array($status, ['confirmed', 'overpaid'], true);
    }

    /**
     * Whether an existing invoice can still be paid for the given amount.
     *
     * @param array $invoice Invoice data.
     * @param string $fiatamount Amount as a decimal string.
     * @param string $currency Currency.
     * @param int|null $now Current time, for tests.
     * @return bool
     */
    public static function is_reusable(array $invoice, string $fiatamount, string $currency, ?int $now = null): bool {
        $now = $now ?? time();
        if (!isset($invoice['status']) || !in_array($invoice['status'], ['pending', 'seen', 'underpaid'], true)) {
            return false;
        }
        if ($invoice['status'] === 'pending' && isset($invoice['expires_at']) && (int) $invoice['expires_at'] <= $now + 60) {
            return false;
        }
        return isset($invoice['fiat_amount'], $invoice['fiat_currency'])
            && $invoice['fiat_currency'] === $currency
            && self::compare_decimals((string) $invoice['fiat_amount'], $fiatamount) === 0;
    }

    /**
     * Compare two non-negative decimal strings without floats or bcmath.
     *
     * @param string $left Decimal string.
     * @param string $right Decimal string.
     * @return int -1, 0 or 1.
     */
    public static function compare_decimals(string $left, string $right): int {
        $split = static function (string $value): array {
            $parts = explode('.', trim($value), 2);
            $whole = ltrim($parts[0], '0');
            $frac = isset($parts[1]) ? rtrim($parts[1], '0') : '';
            return [$whole, $frac];
        };
        [$leftwhole, $leftfrac] = $split($left);
        [$rightwhole, $rightfrac] = $split($right);
        if (strlen($leftwhole) !== strlen($rightwhole)) {
            return strlen($leftwhole) < strlen($rightwhole) ? -1 : 1;
        }
        $whole = strcmp($leftwhole, $rightwhole);
        if ($whole !== 0) {
            return $whole < 0 ? -1 : 1;
        }
        $length = max(strlen($leftfrac), strlen($rightfrac));
        $frac = strcmp(str_pad($leftfrac, $length, '0'), str_pad($rightfrac, $length, '0'));
        if ($frac === 0) {
            return 0;
        }
        return $frac < 0 ? -1 : 1;
    }

    /**
     * Convert an amount in a currency to VEY at a fixed rate, rounding up to 6 decimal places.
     *
     * Uses integer arithmetic only. Amounts above 1,000,000 units of currency are refused.
     *
     * @param string $amount Amount with up to 2 decimals, for example "12.50".
     * @param string $rate Price of 1 VEY in that currency with up to 6 decimals, for example "0.25".
     * @return string|null Decimal string like "50.000000", or null when an input is not valid.
     */
    public static function vey_from_fixed_rate(string $amount, string $rate): ?string {
        if (!preg_match('/^(\d{1,7})(?:\.(\d{1,2}))?$/', $amount, $a) || !preg_match('/^(\d{1,6})(?:\.(\d{1,6}))?$/', $rate, $r)) {
            return null;
        }
        $minor = (int) $a[1] * 100 + (int) str_pad($a[2] ?? '', 2, '0');
        $micro = (int) $r[1] * 1000000 + (int) str_pad($r[2] ?? '', 6, '0');
        if ($minor <= 0 || $micro <= 0 || $minor > 100000000) {
            return null;
        }
        // VEY in millionths = minor * 10^10 / micro, rounded up. Largest numerator is 10^18.
        $numerator = $minor * 10000000000;
        $vey = intdiv($numerator + $micro - 1, $micro);
        return intdiv($vey, 1000000) . '.' . str_pad((string) ($vey % 1000000), 6, '0', STR_PAD_LEFT);
    }
}
