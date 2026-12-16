"""Configuration, read from environment variables (see .env.example)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from urllib.parse import urlsplit


class ConfigError(RuntimeError):
    pass


def _env(env: dict, name: str, default: str = "") -> str:
    """Read VEYPAY_<name>; VEYPAY_<name>_FILE (a path) takes precedence."""
    path = env.get(f"VEYPAY_{name}_FILE", "")
    if path:
        with open(path, encoding="utf-8") as handle:
            return handle.read().strip()
    return env.get(f"VEYPAY_{name}", default).strip()


def _bool(value: str) -> bool:
    return value.lower() in {"1", "true", "yes", "on"}


def _int(env: dict, name: str, default: int, minimum: int, maximum: int) -> int:
    raw = _env(env, name, str(default))
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigError(f"VEYPAY_{name} must be a whole number") from exc
    if not minimum <= value <= maximum:
        raise ConfigError(f"VEYPAY_{name} must be between {minimum} and {maximum}")
    return value


@dataclass(frozen=True)
class Settings:
    db_path: str = "veypay.sqlite3"
    public_url: str = "http://127.0.0.1:8080"
    wallet_rpc_url: str = "http://127.0.0.1:58083/json_rpc"
    wallet_rpc_user: str = ""
    wallet_rpc_password: str = field(default="", repr=False)
    wallet_file: str = ""
    wallet_password: str = field(default="", repr=False)
    account_index: int = 0
    require_view_only: bool = True
    confirmations: int = 10
    finality_extra: int = 10
    invoice_expiry_minutes: int = 60
    late_payment_hours: int = 24
    poll_interval: int = 10
    underpay_tolerance_atomic: int = 0
    secret_key: str = field(default="", repr=False)
    admin_user: str = "admin"
    admin_password_hash: str = field(default="", repr=False)
    frame_ancestors: str = ""
    merchant_name: str = "VEY Pay"
    webhook_timeout: int = 10
    webhook_max_attempts: int = 15
    webhook_allow_http: bool = False
    rate_limit_api: int = 300
    rate_limit_public: int = 120
    run_worker: bool = True
    shopify_shop: str = ""
    shopify_client_id: str = ""
    shopify_client_secret: str = field(default="", repr=False)
    shopify_payment_method: str = "Pay with VEY"
    shopify_api_version: str = "2026-10"
    shopify_api_base: str = ""

    @property
    def secure_cookies(self) -> bool:
        return self.public_url.startswith("https://")

    @property
    def shopify_enabled(self) -> bool:
        return bool(self.shopify_shop and self.shopify_client_id and self.shopify_client_secret)


def load_settings(env: dict | None = None) -> Settings:
    env = dict(os.environ if env is None else env)
    public_url = _env(env, "PUBLIC_URL", Settings.public_url).rstrip("/")
    parts = urlsplit(public_url)
    if parts.scheme not in {"http", "https"} or not parts.netloc:
        raise ConfigError("VEYPAY_PUBLIC_URL must be an http(s) URL")
    secret_key = _env(env, "SECRET_KEY")
    if len(secret_key) < 32:
        raise ConfigError(
            "VEYPAY_SECRET_KEY must be set to at least 32 random characters "
            "(generate one with: veypay generate-secret)"
        )
    shop = _env(env, "SHOPIFY_SHOP").lower()
    if shop and not (shop.endswith(".myshopify.com") and shop.replace("-", "").replace(
            ".", "").isalnum()):
        raise ConfigError("VEYPAY_SHOPIFY_SHOP must look like your-shop.myshopify.com")
    return Settings(
        db_path=_env(env, "DB_PATH", Settings.db_path),
        public_url=public_url,
        wallet_rpc_url=_env(env, "WALLET_RPC_URL", Settings.wallet_rpc_url),
        wallet_rpc_user=_env(env, "WALLET_RPC_USER"),
        wallet_rpc_password=_env(env, "WALLET_RPC_PASSWORD"),
        wallet_file=_env(env, "WALLET_FILE"),
        wallet_password=_env(env, "WALLET_PASSWORD"),
        account_index=_int(env, "ACCOUNT_INDEX", 0, 0, 2**31 - 1),
        require_view_only=_bool(_env(env, "REQUIRE_VIEW_ONLY", "true")),
        confirmations=_int(env, "CONFIRMATIONS", 10, 1, 1000),
        finality_extra=_int(env, "FINALITY_EXTRA", 10, 0, 1000),
        invoice_expiry_minutes=_int(env, "INVOICE_EXPIRY_MINUTES", 60, 5, 60 * 24 * 30),
        late_payment_hours=_int(env, "LATE_PAYMENT_HOURS", 24, 0, 24 * 90),
        poll_interval=_int(env, "POLL_INTERVAL", 10, 1, 3600),
        underpay_tolerance_atomic=_int(env, "UNDERPAY_TOLERANCE_ATOMIC", 0, 0, 10**12),
        secret_key=secret_key,
        admin_user=_env(env, "ADMIN_USER", "admin"),
        admin_password_hash=_env(env, "ADMIN_PASSWORD_HASH"),
        frame_ancestors=_env(env, "FRAME_ANCESTORS"),
        merchant_name=_env(env, "MERCHANT_NAME", "VEY Pay")[:80],
        webhook_timeout=_int(env, "WEBHOOK_TIMEOUT", 10, 1, 60),
        webhook_max_attempts=_int(env, "WEBHOOK_MAX_ATTEMPTS", 15, 1, 50),
        webhook_allow_http=_bool(_env(env, "WEBHOOK_ALLOW_HTTP", "false")),
        rate_limit_api=_int(env, "RATE_LIMIT_API", 300, 1, 100000),
        rate_limit_public=_int(env, "RATE_LIMIT_PUBLIC", 120, 1, 100000),
        run_worker=_bool(_env(env, "RUN_WORKER", "true")),
        shopify_shop=shop,
        shopify_client_id=_env(env, "SHOPIFY_CLIENT_ID"),
        shopify_client_secret=_env(env, "SHOPIFY_CLIENT_SECRET"),
        shopify_payment_method=_env(env, "SHOPIFY_PAYMENT_METHOD", "Pay with VEY"),
        shopify_api_version=_env(env, "SHOPIFY_API_VERSION", "2026-10"),
        shopify_api_base=_env(env, "SHOPIFY_API_BASE").rstrip("/"),
    )
