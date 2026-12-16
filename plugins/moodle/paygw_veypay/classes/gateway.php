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
 * Gateway class of the VEY Pay payment gateway.
 *
 * @package    paygw_veypay
 * @copyright  2026 The Veylorah Project
 * @license    http://www.gnu.org/copyleft/gpl.html GNU GPL v3 or later
 */

namespace paygw_veypay;

defined('MOODLE_INTERNAL') || die();

/**
 * The gateway class for the VEY Pay payment gateway.
 *
 * @package    paygw_veypay
 * @copyright  2026 The Veylorah Project
 * @license    http://www.gnu.org/copyleft/gpl.html GNU GPL v3 or later
 */
class gateway extends \core_payment\gateway {
    /**
     * Currencies that can be offered. The gateway still needs a rate for the currency, set on the
     * gateway itself or as a fixed rate in the account settings.
     *
     * @return string[]
     */
    public static function get_supported_currencies(): array {
        return [
            'AUD', 'CAD', 'CHF', 'CZK', 'DKK', 'EUR', 'GBP', 'HKD', 'HUF', 'JPY', 'NOK', 'NZD', 'PLN', 'SEK', 'SGD', 'USD',
        ];
    }

    /**
     * Configuration form for the gateway instance.
     *
     * @param \core_payment\form\account_gateway $form
     */
    public static function add_configuration_to_gateway_form(\core_payment\form\account_gateway $form): void {
        $mform = $form->get_mform();

        $mform->addElement('text', 'gatewayurl', get_string('gatewayurl', 'paygw_veypay'));
        $mform->setType('gatewayurl', PARAM_URL);
        $mform->addHelpButton('gatewayurl', 'gatewayurl', 'paygw_veypay');

        $mform->addElement('passwordunmask', 'apikey', get_string('apikey', 'paygw_veypay'));
        $mform->setType('apikey', PARAM_RAW_TRIMMED);
        $mform->addHelpButton('apikey', 'apikey', 'paygw_veypay');

        $mform->addElement('passwordunmask', 'webhooksecret', get_string('webhooksecret', 'paygw_veypay'));
        $mform->setType('webhooksecret', PARAM_RAW_TRIMMED);
        $mform->addHelpButton('webhooksecret', 'webhooksecret', 'paygw_veypay');

        $mform->addElement('select', 'pricemode', get_string('pricemode', 'paygw_veypay'), [
            'gateway' => get_string('pricemode_gateway', 'paygw_veypay'),
            'fixed' => get_string('pricemode_fixed', 'paygw_veypay'),
        ]);
        $mform->addHelpButton('pricemode', 'pricemode', 'paygw_veypay');

        $mform->addElement('text', 'fixedrate', get_string('fixedrate', 'paygw_veypay'));
        $mform->setType('fixedrate', PARAM_RAW_TRIMMED);
        $mform->addHelpButton('fixedrate', 'fixedrate', 'paygw_veypay');
        $mform->hideIf('fixedrate', 'pricemode', 'neq', 'fixed');

        $mform->addElement('text', 'confirmations', get_string('confirmations', 'paygw_veypay'));
        $mform->setType('confirmations', PARAM_RAW_TRIMMED);
        $mform->addHelpButton('confirmations', 'confirmations', 'paygw_veypay');
    }

    /**
     * Validates the gateway configuration form.
     *
     * @param \core_payment\form\account_gateway $form
     * @param \stdClass $data
     * @param array $files
     * @param array $errors Form errors (passed by reference).
     */
    public static function validate_gateway_form(\core_payment\form\account_gateway $form,
            \stdClass $data, array $files, array &$errors): void {
        if ($data->enabled && (empty($data->gatewayurl) || empty($data->apikey) || empty($data->webhooksecret))) {
            $errors['enabled'] = get_string('gatewaycannotbeenabled', 'paygw_veypay');
        }
        if (!empty($data->gatewayurl) && !client::is_valid_gateway_url($data->gatewayurl)) {
            $errors['gatewayurl'] = get_string('invalidgatewayurl', 'paygw_veypay');
        }
        if (($data->pricemode ?? 'gateway') === 'fixed') {
            $rate = (string) ($data->fixedrate ?? '');
            if (client::vey_from_fixed_rate('1.00', $rate) === null) {
                $errors['fixedrate'] = get_string('invalidrate', 'paygw_veypay');
            }
        }
        $confirmations = (string) ($data->confirmations ?? '');
        if ($confirmations !== '' && !(ctype_digit($confirmations) && $confirmations >= 1 && $confirmations <= 100)) {
            $errors['confirmations'] = get_string('invalidconfirmations', 'paygw_veypay');
        }
    }
}
