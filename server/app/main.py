"""Application factory."""

import logging
from collections.abc import Sequence
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from .api import v1
from .config import PLACEHOLDER_TOKEN, Settings, get_settings
from .errors import ApiError
from .machine import describe
from .stt import STTProvider
from .refine import Refiner
from .refine.choices import Refiners, create_refiners
from .stt.choices import Providers, create_providers

log = logging.getLogger(__name__)


def check_token(settings: Settings) -> None:
    if not settings.token or settings.token == PLACEHOLDER_TOKEN:
        raise RuntimeError(
            "APP_TOKEN is not set. Create server/.env with: python -m app init"
        )


def create_app(
    settings: Settings | None = None,
    provider: STTProvider | None = None,
    others: Sequence[STTProvider] = (),
    refiner: Refiner | None = None,
    other_refiners: Sequence[Refiner] = (),
) -> FastAPI:
    """The providers and refiners given replace the configured ones (for tests)."""
    settings = settings or get_settings()
    check_token(settings)
    if provider:
        providers = Providers(provider, [provider, *others])
    else:
        providers = create_providers(settings)

    refiners = Refiners(refiner, other_refiners) if refiner else create_refiners(settings)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        await providers.load()
        await refiners.load()
        try:
            yield
        finally:
            await refiners.close()
            await providers.close()

    app = FastAPI(title=f"{settings.product_name} STT server", lifespan=lifespan)
    app.state.settings = settings
    app.state.providers = providers
    app.state.refiners = refiners
    app.state.machine = describe(settings.machine_name)

    @app.exception_handler(ApiError)
    async def api_error(_: Request, error: ApiError) -> JSONResponse:
        if error.status == 401:
            log.warning("Rejected request: %s", error.message)
        return JSONResponse(
            {"error": {"code": error.code, "message": error.message}},
            status_code=error.status,
        )

    app.include_router(v1.router)
    return app
