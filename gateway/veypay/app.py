"""Application factory."""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import __version__, api, monitor, pages, shopify
from .config import Settings, load_settings
from .db import Database
from .security import RateLimiter
from .wallet import WalletError, WalletRPC

log = logging.getLogger("veypay")
MAX_BODY_BYTES = 256 * 1024


class StartupError(RuntimeError):
    pass


async def prepare_wallet(wallet: WalletRPC, settings: Settings) -> None:
    """Open the configured wallet file and insist on a view-only wallet."""
    if settings.wallet_file:
        version = await wallet.get_version()
        if not version.get("wallet_open", False):
            await wallet.open_wallet(settings.wallet_file, settings.wallet_password)
    if settings.require_view_only and not await wallet.is_view_only():
        raise StartupError(
            "the wallet can spend. VEY Pay only needs a view-only wallet; see "
            "docs/install-gateway.md. (VEYPAY_REQUIRE_VIEW_ONLY=false overrides this, "
            "which is not recommended.)"
        )


def create_app(settings: Settings | None = None, wallet: WalletRPC | None = None,
               shopify_transport=None) -> FastAPI:
    settings = settings or load_settings()
    db = Database(settings.db_path)
    db.init()
    wallet = wallet or WalletRPC(settings.wallet_rpc_url, settings.wallet_rpc_user,
                                 settings.wallet_rpc_password)
    shopify_client = shopify.AdminClient(settings, transport=shopify_transport)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        stop = asyncio.Event()
        worker = None
        if settings.run_worker:
            worker = asyncio.create_task(_worker(app, stop))
        yield
        stop.set()
        if worker:
            await worker
        await wallet.close()

    async def _worker(app: FastAPI, stop: asyncio.Event) -> None:
        # Do not watch for payments until the wallet has passed the view-only check.
        while not stop.is_set():
            try:
                await prepare_wallet(wallet, settings)
                break
            except StartupError as exc:
                log.critical("%s", exc)
                app.state.wallet_refused = True
                return
            except WalletError as exc:
                log.error("waiting for the wallet RPC: %s", exc)
                try:
                    await asyncio.wait_for(stop.wait(), timeout=settings.poll_interval)
                except TimeoutError:
                    pass
        await monitor.run(db, wallet, settings, stop,
                          extra_tasks=(shopify.make_task(shopify_client),))

    app = FastAPI(title="VEY Pay", version=__version__, lifespan=lifespan,
                  docs_url=None, redoc_url=None, openapi_url="/api/v1/openapi.json")
    app.state.settings = settings
    app.state.db = db
    app.state.wallet = wallet
    app.state.limiter = RateLimiter()
    app.state.shopify_client = shopify_client
    app.state.wallet_refused = False

    frame_ancestors = settings.frame_ancestors or "'none'"
    csp = ("default-src 'none'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
           f"connect-src 'self'; form-action 'self'; base-uri 'none'; "
           f"frame-ancestors {frame_ancestors}")

    @app.middleware("http")
    async def guards(request: Request, call_next):
        length = request.headers.get("content-length", "0")
        if not length.isdigit() or int(length) > MAX_BODY_BYTES:
            return JSONResponse({"error": {"code": "too_large",
                                           "message": "request body too large"}}, 413)
        if app.state.wallet_refused and request.url.path != "/api/v1/health":
            return JSONResponse({"error": {
                "code": "wallet_refused",
                "message": "the gateway is stopped because its wallet can spend"}}, 503)
        response = await call_next(request)
        response.headers.setdefault("Content-Security-Policy", csp)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        if settings.secure_cookies:
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
        return response

    @app.exception_handler(api.ApiError)
    async def api_error(_request: Request, exc: api.ApiError):
        return JSONResponse({"error": {"code": exc.code, "message": exc.message}}, exc.status)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_request: Request, exc: RequestValidationError):
        first = exc.errors()[0] if exc.errors() else {}
        where = ".".join(str(p) for p in first.get("loc", ()) if p != "body")
        message = f"{where}: {first.get('msg', 'invalid request')}".strip(": ")
        return JSONResponse({"error": {"code": "invalid_request", "message": message}}, 422)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(_request: Request, exc: StarletteHTTPException):
        return JSONResponse({"error": {"code": "http_error", "message": str(exc.detail)}},
                            exc.status_code)

    app.include_router(api.router)
    app.include_router(pages.router)
    app.include_router(shopify.router)
    app.mount("/static", StaticFiles(directory=str(Path(__file__).parent / "static")),
              name="static")
    return app
