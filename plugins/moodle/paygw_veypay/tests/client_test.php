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
 * Tests for the VEY Pay client.
 *
 * @package    paygw_veypay
 * @category   test
 * @copyright  2026 The Veylorah Project
 * @license    http://www.gnu.org/copyleft/gpl.html GNU GPL v3 or later
 */

namespace paygw_veypay;

/**
 * Tests for the VEY Pay client.
 *
 * @package    paygw_veypay
 * @category   test
 * @copyright  2026 The Veylorah Project
 * @license    http://www.gnu.org/copyleft/gpl.html GNU GPL v3 or later
 * @covers     \paygw_veypay\client
 */
final class client_test extends \basic_testcase {
    /**
     * Load the signature test vector shared with the gateway.
     *
     * @return array
     */
    private function vector(): array {
        return json_decode(file_get_contents(__DIR__ . '/fixtures/signature-vector.json'), true);
    }

    /**
     * The shared vector verifies, tampering does not.
     */
    public function test_signature_vector(): void {
        $v = $this->vector();
        $this->assertTrue(client::verify_signature($v['body'], $v['header'], $v['secret'], $v['timestamp'] + 5));
        $this->assertFalse(client::verify_signature($v['body'] . ' ', $v['header'], $v['secret'], $v['timestamp'] + 5));
        $this->assertFalse(client::verify_signature($v['body'], $v['header'], 'whsec_other', $v['timestamp'] + 5));
        $this->assertFalse(client::verify_signature($v['body'], $v['header'], '', $v['timestamp'] + 5));
    }

    /**
     * Old and future timestamps and malformed headers are refused.
     */
    public function test_signature_timestamp_and_format(): void {
        $v = $this->vector();
        $this->assertFalse(client::verify_signature($v['body'], $v['header'], $v['secret'], $v['timestamp'] + 301));
        $this->assertFalse(client::verify_signature($v['body'], $v['header'], $v['secret'], $v['timestamp'] - 301));
        foreach (['', 'garbage', 't=abc,v1=00', 'v1=00', 't=1797430000'] as $header) {
            $this->assertFalse(client::verify_signature($v['body'], $header, $v['secret'], $v['timestamp']));
        }
    }

    /**
     * Fixed rate conversion.
     */
    public function test_fixed_rate(): void {
        $this->assertSame('50.000000', client::vey_from_fixed_rate('12.50', '0.25'));
        $this->assertSame('3.333334', client::vey_from_fixed_rate('1.00', '0.3'));
        $this->assertNull(client::vey_from_fixed_rate('1.00', '0'));
        $this->assertNull(client::vey_from_fixed_rate('1.001', '1'));
    }

    /**
     * The payment page address comes from the configured gateway, and errors carry the gateway message.
     */
    public function test_requests(): void {
        $client = new client('https://pay.example.test/', 'vp_test_key', function ($method, $url, $headers, $body) {
            $this->assertContains('Authorization: Bearer vp_test_key', $headers);
            return [422, json_encode(['error' => ['message' => 'no exchange rate is set for GBP']])];
        });
        $this->assertSame('https://pay.example.test/pay/inv_1', $client->payment_url('inv_1'));
        $this->expectException(\moodle_exception::class);
        $client->create_invoice(['fiat_amount' => '1.00', 'currency' => 'GBP']);
    }
}
