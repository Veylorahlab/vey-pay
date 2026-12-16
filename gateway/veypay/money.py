"""Amount handling.

All amounts are kept as integers of atomic units (1 VEY = 10^12 atomic units).
Floats are never used for money.
"""

from __future__ import annotations

from decimal import ROUND_CEILING, Decimal, InvalidOperation

DECIMALS = 12
ATOMIC_PER_VEY = 10**DECIMALS
# Amounts are stored in signed 64-bit columns.
MAX_ATOMIC = 2**63 - 1
# Converted fiat prices are rounded up to this many atomic units (10^-8 VEY).
CONVERSION_STEP = 10**4


class AmountError(ValueError):
    """Raised for an amount that cannot be accepted."""


def _decimal(value: str | int | Decimal, what: str) -> Decimal:
    if isinstance(value, bool) or isinstance(value, float):
        raise AmountError(f"{what} must be a decimal string, not a float or boolean")
    try:
        number = Decimal(str(value).strip())
    except (InvalidOperation, ValueError) as exc:
        raise AmountError(f"{what} is not a valid number") from exc
    if not number.is_finite():
        raise AmountError(f"{what} is not a valid number")
    return number


def parse_vey(value: str | int | Decimal) -> int:
    """Turn a decimal VEY amount such as ``"1.5"`` into atomic units."""
    number = _decimal(value, "amount")
    atomic = number * ATOMIC_PER_VEY
    if atomic != atomic.to_integral_value():
        raise AmountError(f"amount has more than {DECIMALS} decimal places")
    return check_atomic(int(atomic))


def check_atomic(value: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise AmountError("atomic amount must be an integer")
    if value <= 0:
        raise AmountError("amount must be greater than zero")
    if value > MAX_ATOMIC:
        raise AmountError("amount is too large")
    return value


def format_vey(atomic: int) -> str:
    """Format atomic units as a decimal VEY string without trailing zeros."""
    sign = "-" if atomic < 0 else ""
    whole, frac = divmod(abs(int(atomic)), ATOMIC_PER_VEY)
    if frac == 0:
        return f"{sign}{whole}"
    return f"{sign}{whole}.{frac:0{DECIMALS}d}".rstrip("0")


def parse_rate(value: str | int | Decimal) -> Decimal:
    """Parse a merchant exchange rate: units of fiat currency per 1 VEY."""
    rate = _decimal(value, "rate")
    if rate <= 0:
        raise AmountError("rate must be greater than zero")
    return rate


def fiat_to_atomic(fiat_amount: str | int | Decimal, rate: Decimal) -> int:
    """Convert a fiat price into atomic units at the merchant's own rate.

    The result is rounded up to 10^-8 VEY so the merchant is never short.
    """
    fiat = _decimal(fiat_amount, "fiat_amount")
    if fiat <= 0:
        raise AmountError("fiat_amount must be greater than zero")
    atomic = fiat / rate * ATOMIC_PER_VEY
    steps = (atomic / CONVERSION_STEP).to_integral_value(rounding=ROUND_CEILING)
    return check_atomic(int(steps) * CONVERSION_STEP)


def normalise_currency(code: str) -> str:
    code = str(code).strip().upper()
    if not (3 <= len(code) <= 5 and code.isalpha() and code.isascii()):
        raise AmountError("currency must be a 3 to 5 letter code")
    return code
