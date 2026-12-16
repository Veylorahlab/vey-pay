"""API keys, password hashing, webhook signatures, sessions, CSRF, rate limits."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import threading
import time
from urllib.parse import urlsplit

API_KEY_PREFIX = "vp_"
WEBHOOK_SECRET_PREFIX = "whsec_"  # noqa: S105
SIGNATURE_TOLERANCE = 300
SESSION_LIFETIME = 8 * 3600


# --- API keys ---------------------------------------------------------------

def new_api_key() -> tuple[str, str, str]:
    """Return (plaintext key, display prefix, hash to store)."""
    key = API_KEY_PREFIX + secrets.token_urlsafe(32)
    return key, key[:10], hash_api_key(key)


def hash_api_key(key: str) -> str:
    # Keys carry 256 bits of entropy, so a plain SHA-256 is enough at rest.
    return hashlib.sha256(key.encode()).hexdigest()


def new_webhook_secret() -> str:
    return WEBHOOK_SECRET_PREFIX + secrets.token_urlsafe(32)


def new_id(nbytes: int = 16) -> str:
    """Unguessable identifier for invoices, links and events."""
    return secrets.token_urlsafe(nbytes)


# --- Passwords --------------------------------------------------------------

_SCRYPT = {"n": 2**15, "r": 8, "p": 1}


def hash_password(password: str) -> str:
    if len(password) < 12:
        raise ValueError("password must be at least 12 characters")
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, dklen=32, maxmem=2**27, **_SCRYPT)
    return "scrypt${n}${r}${p}${salt}${digest}".format(
        salt=base64.b64encode(salt).decode(), digest=base64.b64encode(digest).decode(), **_SCRYPT
    )


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt, digest = stored.split("$")
        if scheme != "scrypt":
            return False
        expected = base64.b64decode(digest)
        actual = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt), n=int(n),
                                r=int(r), p=int(p), dklen=len(expected), maxmem=2**27)
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, expected)


# --- Webhook signatures -----------------------------------------------------

def sign_webhook(secret: str, body: bytes, timestamp: int) -> str:
    """Header value ``t=<unix>,v1=<hex>`` over ``"<t>." + body``."""
    mac = hmac.new(secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256)
    return f"t={timestamp},v1={mac.hexdigest()}"


def verify_webhook(secret: str, body: bytes, header: str, now: int | None = None,
                   tolerance: int = SIGNATURE_TOLERANCE) -> bool:
    try:
        fields = dict(part.strip().split("=", 1) for part in header.split(","))
        timestamp = int(fields["t"])
        given = fields["v1"]
    except (ValueError, KeyError):
        return False
    now = int(time.time()) if now is None else now
    if abs(now - timestamp) > tolerance:
        return False
    expected = sign_webhook(secret, body, timestamp).split("v1=", 1)[1]
    return hmac.compare_digest(expected, given)


# --- Admin sessions and CSRF ------------------------------------------------

def _mac(secret_key: str, purpose: str, message: str) -> str:
    return hmac.new(secret_key.encode(), f"{purpose}:{message}".encode(),
                    hashlib.sha256).hexdigest()


def make_session(secret_key: str, user: str, now: int | None = None) -> str:
    now = int(time.time()) if now is None else now
    body = f"{user}|{now + SESSION_LIFETIME}|{secrets.token_urlsafe(12)}"
    encoded = base64.urlsafe_b64encode(body.encode()).decode()
    return f"{encoded}.{_mac(secret_key, 'session', encoded)}"


def read_session(secret_key: str, cookie: str, now: int | None = None) -> str | None:
    """Return the user name for a valid, unexpired session cookie."""
    now = int(time.time()) if now is None else now
    encoded, _, mac = cookie.partition(".")
    if not mac or not hmac.compare_digest(mac, _mac(secret_key, "session", encoded)):
        return None
    try:
        user, expires, _nonce = base64.urlsafe_b64decode(encoded.encode()).decode().split("|")
        if int(expires) < now:
            return None
    except (ValueError, UnicodeDecodeError):
        return None
    return user


def csrf_token(secret_key: str, session_cookie: str) -> str:
    """CSRF token bound to one session cookie."""
    return _mac(secret_key, "csrf", session_cookie)


def check_csrf(secret_key: str, session_cookie: str, token: str) -> bool:
    return bool(token) and hmac.compare_digest(csrf_token(secret_key, session_cookie), token)


# --- URL validation ---------------------------------------------------------

def check_url(url: str, what: str, allow_http: bool = True) -> str:
    """Validate a merchant-supplied http(s) URL (webhook, return or cancel URL)."""
    url = str(url).strip()
    if not url:
        return ""
    if len(url) > 2000 or any(ord(ch) < 0x21 or ord(ch) == 0x7F for ch in url):
        raise ValueError(f"{what} is not a valid URL")
    parts = urlsplit(url)
    schemes = {"https", "http"} if allow_http else {"https"}
    if parts.scheme not in schemes or not parts.hostname:
        raise ValueError(f"{what} must be an {'http(s)' if allow_http else 'https'} URL")
    if parts.username or parts.password:
        raise ValueError(f"{what} must not contain credentials")
    return url


# --- Rate limiting ----------------------------------------------------------

class RateLimiter:
    """Fixed-window in-memory limiter. One gateway process is assumed."""

    def __init__(self, window: int = 60):
        self.window = window
        self._hits: dict[tuple[str, str], tuple[int, int]] = {}
        self._lock = threading.Lock()

    def allow(self, bucket: str, key: str, limit: int, now: float | None = None) -> bool:
        now = time.time() if now is None else now
        slot = int(now // self.window)
        with self._lock:
            if len(self._hits) > 50000:
                self._hits = {k: v for k, v in self._hits.items() if v[0] == slot}
            seen_slot, count = self._hits.get((bucket, key), (slot, 0))
            if seen_slot != slot:
                count = 0
            if count >= limit:
                return False
            self._hits[(bucket, key)] = (slot, count + 1)
            return True
