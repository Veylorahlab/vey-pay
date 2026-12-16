from decimal import Decimal

import pytest

from veypay import money
from veypay.uri import build_uri, parse_uri


def test_parse_and_format_round_trip():
    assert money.parse_vey("1.5") == 1_500_000_000_000
    assert money.parse_vey("0.000000000001") == 1
    assert money.format_vey(1_500_000_000_000) == "1.5"
    assert money.format_vey(1) == "0.000000000001"
    assert money.format_vey(3_000_000_000_000) == "3"


@pytest.mark.parametrize("bad", ["", "abc", "-1", "0", "1e3000", "NaN", "0.0000000000001",
                                 "99999999999999999999"])
def test_parse_rejects(bad):
    with pytest.raises(money.AmountError):
        money.parse_vey(bad)


def test_floats_are_refused():
    with pytest.raises(money.AmountError):
        money.parse_vey(1.5)  # type: ignore[arg-type]


def test_fiat_conversion_rounds_up_in_merchants_favour():
    # 10 GBP at 3 GBP per VEY = 3.333... VEY, rounded up to 8 places.
    atomic = money.fiat_to_atomic("10", Decimal("3"))
    assert atomic == 3_333_333_340_000
    assert money.fiat_to_atomic("10", Decimal("2.5")) == 4_000_000_000_000


def test_rate_must_be_positive():
    with pytest.raises(money.AmountError):
        money.parse_rate("0")


def test_uri_round_trip():
    uri = build_uri("Vabc123", 1_500_000_000_000, "Order #12 & more")
    assert uri == "veylorah:Vabc123?tx_amount=1.5&tx_description=Order%20%2312%20%26%20more"
    parsed = parse_uri(uri)
    assert parsed["address"] == "Vabc123"
    assert parsed["amount_atomic"] == 1_500_000_000_000
    assert parsed["description"] == "Order #12 & more"


def test_uri_rejects_other_schemes_and_bad_addresses():
    with pytest.raises(ValueError):
        parse_uri("bitcoin:abc")
    with pytest.raises(ValueError):
        build_uri("bad address?x=1", 1)
