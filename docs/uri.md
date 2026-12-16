# The `veylorah:` payment URI

```
veylorah:<address>?tx_amount=<decimal VEY>&recipient_name=<name>&tx_description=<text>
```

- `address` base58 address (here, a fresh subaddress per invoice).
- `tx_amount` amount in decimal VEY, up to 12 places, e.g. `1.5`. Not atomic units.
- `recipient_name`, `tx_description` optional, percent-encoded.

Example: `veylorah:8AbC...?tx_amount=1.5&tx_description=Order%20123`

The payment page shows this URI as a QR code and as a link. Wallets that do not
understand the scheme still work: the page also shows the address and exact
amount to copy. Parsing and building live in `gateway/veypay/uri.py`.
