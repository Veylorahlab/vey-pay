from veypay import security


def test_api_key_is_only_stored_hashed():
    key, prefix, stored = security.new_api_key()
    assert key.startswith("vp_") and key.startswith(prefix)
    assert stored == security.hash_api_key(key)
    assert key not in stored


def test_password_hash_and_verify():
    stored = security.hash_password("a long enough password")
    assert security.verify_password("a long enough password", stored)
    assert not security.verify_password("wrong", stored)
    assert not security.verify_password("x", "not-a-hash")


def test_webhook_signature_verifies_and_rejects_tampering():
    body = b'{"id":"evt_1"}'
    header = security.sign_webhook("whsec_x", body, 1_700_000_000)
    assert security.verify_webhook("whsec_x", body, header, now=1_700_000_010)
    assert not security.verify_webhook("whsec_y", body, header, now=1_700_000_010)
    assert not security.verify_webhook("whsec_x", body + b" ", header, now=1_700_000_010)


def test_webhook_signature_expires():
    header = security.sign_webhook("s", b"{}", 1_700_000_000)
    assert not security.verify_webhook("s", b"{}", header, now=1_700_000_000 + 301)
    assert not security.verify_webhook("s", b"{}", "garbage", now=1_700_000_000)


def test_session_and_csrf():
    cookie = security.make_session("k" * 40, "admin", now=1000)
    assert security.read_session("k" * 40, cookie, now=1001) == "admin"
    assert security.read_session("other" * 10, cookie, now=1001) is None
    assert security.read_session("k" * 40, cookie, now=1000 + security.SESSION_LIFETIME + 1) is None
    assert security.read_session("k" * 40, cookie[:-2] + "00", now=1001) is None
    token = security.csrf_token("k" * 40, cookie)
    assert security.check_csrf("k" * 40, cookie, token)
    assert not security.check_csrf("k" * 40, cookie + "x", token)
    assert not security.check_csrf("k" * 40, cookie, "")


def test_url_checks():
    assert security.check_url("https://shop.test/hook", "url") == "https://shop.test/hook"
    for bad in ("javascript:alert(1)", "ftp://x", "https://user:pw@x.test/", "https://",
                "https://x.test/a b"):
        try:
            security.check_url(bad, "url")
        except ValueError:
            continue
        raise AssertionError(bad)
    try:
        security.check_url("http://shop.test/", "url", allow_http=False)
    except ValueError:
        pass
    else:
        raise AssertionError("http accepted")


def test_rate_limiter_window():
    limiter = security.RateLimiter(window=60)
    assert all(limiter.allow("b", "ip", 3, now=10) for _ in range(3))
    assert not limiter.allow("b", "ip", 3, now=11)
    assert limiter.allow("b", "other", 3, now=11)
    assert limiter.allow("b", "ip", 3, now=70)


def test_shared_signature_vector():
    """The same vector is checked by the PHP plugins' tests (plugins/tests)."""
    import json
    from pathlib import Path

    path = Path(__file__).parents[2] / "plugins" / "tests" / "fixtures" / "signature-vector.json"
    vector = json.loads(path.read_text())
    body = vector["body"].encode()
    assert security.sign_webhook(vector["secret"], body, vector["timestamp"]) == vector["header"]
    assert security.verify_webhook(vector["secret"], body, vector["header"],
                                   now=vector["timestamp"] + 5)
