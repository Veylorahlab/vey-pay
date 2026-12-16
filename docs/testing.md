# Testing

Run on your computer (Ubuntu/WSL), from the repo root, after `pip install -e 'gateway[dev]'`:

```
pytest gateway/tests
```
```
php plugins/tests/run.php
```
```
VEYLORAH_BIN=/path/to/release/bin scripts/e2e-testnet.sh
```

The last one starts a private offline test network with the release binaries
(fixed difficulty, built-in miner, FCMP++ active), a payer wallet, a view-only
merchant wallet and the gateway, then covers: exact, over, under and late
payment, expiry, signed webhooks with a forced first failure and retry,
Shopify marking an order paid, and a reorg that un-confirms a payment. It uses
only 127.0.0.1 and `.e2e/`, which you can delete afterwards.
`scripts/e2e-testnet.sh` needs ~3 GB of disk.
