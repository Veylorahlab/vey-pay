"""Payment URIs using the ``veylorah:`` scheme (see docs/uri.md)."""

from __future__ import annotations

from urllib.parse import parse_qsl, quote

from .money import format_vey, parse_vey

SCHEME = "veylorah"


def build_uri(address: str, amount_atomic: int | None = None, description: str = "",
              recipient_name: str = "") -> str:
    """Build a payment URI. ``tx_amount`` is in decimal VEY, not atomic units."""
    if not address.isalnum():
        raise ValueError("address must be base58 text")
    parts = []
    if amount_atomic:
        parts.append(f"tx_amount={format_vey(amount_atomic)}")
    if recipient_name:
        parts.append(f"recipient_name={quote(recipient_name, safe='')}")
    if description:
        parts.append(f"tx_description={quote(description, safe='')}")
    return f"{SCHEME}:{address}" + ("?" + "&".join(parts) if parts else "")


def parse_uri(uri: str) -> dict:
    """Parse a payment URI into address, amount_atomic, description, recipient_name."""
    scheme, sep, rest = uri.partition(":")
    if not sep or scheme.lower() != SCHEME:
        raise ValueError("not a veylorah: URI")
    address, _, query = rest.partition("?")
    if not address or not address.isalnum():
        raise ValueError("URI has no valid address")
    fields = dict(parse_qsl(query, keep_blank_values=True))
    amount = fields.get("tx_amount")
    return {
        "address": address,
        "amount_atomic": parse_vey(amount) if amount else None,
        "description": fields.get("tx_description", ""),
        "recipient_name": fields.get("recipient_name", ""),
    }
