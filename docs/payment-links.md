# Payment links

A payment link is a reusable page (`/l/<id>`) that creates a fresh invoice for
each visitor: a fixed VEY amount, or a GBP amount converted at your rate.
Create them in the admin (Links) or `POST /api/v1/payment-links` with `title`,
`amount_vey` or `fiat_amount` + `currency`, and optional `success_url`.

Use them on social media, invoices or email where you have no shop. They sit
beside card payments: Stripe cannot take VEY, so a link is the simplest way to
offer both ("pay by card here, or in VEY here").
