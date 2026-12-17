# Changes

## 0.1.0 (2026-12-16)

- First release: VEY Pay payment gateway for the Moodle payment subsystem.
- Per payment account settings: gateway URL, API key, webhook secret, price conversion (gateway rates or a fixed rate), optional confirmations.
- Works with Enrolment on payment and any other payable area.
- Signed webhook endpoint with timestamp check and replay protection; the invoice is re-read from the gateway before anything is delivered.
- Each paid order is delivered exactly once.
- Privacy API provider, scheduled clean-up of old records.
