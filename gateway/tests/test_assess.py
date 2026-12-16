from veypay.invoices import Payment, assess

BASE = dict(amount_atomic=1000, required=3, expires_at=10_000, finality_extra=2,
            late_seconds=3600)


def run(payments, now=5_000, **extra):
    return assess(payments=payments, now=now, **{**BASE, **extra})


def test_nothing_received():
    assert run([]).status == "pending"
    assert run([], now=10_000).status == "expired"


def test_seen_then_confirmed():
    assert run([Payment("a", 1000, 0, 0)]).status == "seen"
    assert run([Payment("a", 1000, 99, 2)]).status == "seen"
    result = run([Payment("a", 1000, 99, 3)])
    assert (result.status, result.confirmed_atomic, result.final) == ("confirmed", 1000, False)
    assert run([Payment("a", 1000, 99, 5)]).final


def test_partial_and_top_up():
    assert run([Payment("a", 400, 99, 9)]).status == "underpaid"
    two = [Payment("a", 400, 99, 9), Payment("b", 600, 0, 0)]
    assert run(two).status == "seen"
    assert run([Payment("a", 400, 99, 9), Payment("b", 600, 105, 3)]).status == "confirmed"


def test_overpaid():
    assert run([Payment("a", 1500, 99, 3)]).status == "overpaid"
    # Paid in full and deep enough; an extra shallow payment does not undo that.
    result = run([Payment("a", 1000, 99, 9), Payment("b", 5, 0, 0)])
    assert result.status == "confirmed" and not result.final


def test_uncountable_payments_do_not_pay_the_invoice():
    locked = Payment("a", 1000, 99, 9, countable=False)
    assert run([locked]).status == "pending"
    assert run([locked], now=10_000).status == "expired"
    assert not run([locked], now=99_999).final


def test_reorg_moves_status_back():
    assert run([Payment("a", 1000, 99, 3)]).status == "confirmed"
    assert run([Payment("a", 1000, 0, 0)]).status == "seen"
    assert run([]).status == "pending"


def test_tolerance():
    assert run([Payment("a", 990, 99, 3)], tolerance=10).status == "confirmed"
    assert run([Payment("a", 989, 99, 3)], tolerance=10).status == "underpaid"


def test_expired_invoices_are_watched_for_late_payments():
    assert not run([], now=10_000 + 3599).final
    assert run([], now=10_000 + 3600).final
    late = run([Payment("a", 1000, 99, 3)], now=11_000)
    assert late.status == "confirmed"
