from contextlib import asynccontextmanager
import logging
import time
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.staticfiles import StaticFiles

from app.api.v1 import addresses, auth, bale_webhook, cart, orders, products
from app.core.config import get_settings
from app.db.session import SessionLocal, init_db
from app.services.seed_service import seed_sample_products
from app.services.tenant_service import seed_default_tenant

# Default logging: write every API activity to back-end/log/backend.log
_LOG_DIR = Path(__file__).resolve().parents[1] / "log"
_LOG_DIR.mkdir(parents=True, exist_ok=True)
_LOG_FILE = _LOG_DIR / "backend.log"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    handlers=[
        logging.FileHandler(_LOG_FILE, encoding="utf-8"),
        logging.StreamHandler(),
    ],
)
logger = logging.getLogger("attarihub.api")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    db = SessionLocal()
    try:
        tenant = seed_default_tenant(db)  # یک رکورد tenant پیش‌فرض
        seed_sample_products(db, tenant)  # محصولات نمونه وصل به همان تنانت
    finally:
        db.close()
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title="AttariHub API", version="0.1.0", lifespan=lifespan)
    # Ensure production frontend origins are always allowed (in addition to env config).
    recommended_origins = ["https://attarihub.ir", "https://www.attarihub.ir"]
    configured_origins = settings.cors_origins
    if configured_origins == ["*"]:
        allow_origins = ["*"]
        allow_credentials = False
    else:
        allow_origins = list(dict.fromkeys(configured_origins + recommended_origins))
        allow_credentials = True
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allow_origins,
        allow_credentials=allow_credentials,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def log_api_requests(request: Request, call_next):
        start = time.perf_counter()
        client = request.client
        client_host = client.host if client else "-"
        try:
            response: Response = await call_next(request)
        except Exception as exc:  # noqa: BLE001
            duration = (time.perf_counter() - start) * 1000
            logger.error(
                "REQUEST %s %s %s %s -> 500 INTERNAL SERVER ERROR (%.2f ms) error=%s",
                client_host,
                request.method,
                request.url.path,
                str(request.query_params),
                duration,
                exc,
            )
            raise
        duration = (time.perf_counter() - start) * 1000
        logger.info(
            "REQUEST %s %s %s %s -> %d (%d ms)",
            client_host,
            request.method,
            request.url.path,
            str(request.query_params),
            response.status_code,
            round(duration),
        )
        return response

    api_prefix = "/api/v1"
    app.include_router(products.router, prefix=api_prefix)
    app.include_router(auth.router, prefix=api_prefix)
    app.include_router(cart.router, prefix=api_prefix)
    app.include_router(orders.router, prefix=api_prefix)
    app.include_router(addresses.router, prefix=api_prefix)
    app.include_router(bale_webhook.router, prefix=api_prefix)

    # سرو کردن تصاویر آپلودشده از پوشه CDN در مسیر /cdn
    cdn_dir = Path(get_settings().cdn_dir)
    try:
        cdn_dir.mkdir(parents=True, exist_ok=True)
        app.mount("/cdn", StaticFiles(directory=cdn_dir), name="cdn")
        logger.info("cdn mounted at /cdn -> %s", cdn_dir)
    except OSError as exc:
        logger.warning("cdn mount skipped dir=%s error=%s", cdn_dir, exc)

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(request: Request, exc: RequestValidationError):
        logger.error(
            "VALIDATION ERROR %s %s %s -> 422 errors=%s",
            request.client.host if request.client else "-",
            request.method,
            request.url.path,
            exc.errors(),
        )
        return JSONResponse(
            status_code=422,
            content={"detail": exc.errors()},
        )

    @app.get("/")
    def root() -> dict:
        return {"service": "AttariHub", "docs": "/docs", "health": "/api/v1/health"}

    @app.get("/health")
    def root_health() -> dict:
        return {"status": "ok", "service": "AttariHub"}

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=False)
