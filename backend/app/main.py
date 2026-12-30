import logging
import time

from fastapi import FastAPI, Request
from fastapi.exceptions import HTTPException, RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.config import settings
from app.database import SessionLocal
from app.routers import analytics, auth, business, employees, upload
from app.utils.middleware import BodySizeLimit
from app.utils.ratelimit import api_limit

__version__ = "2.1.0"

logging.basicConfig(
    level=settings.LOG_LEVEL.upper(),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
log = logging.getLogger("dif")

app = FastAPI(
    title="Decision Intelligence Framework API",
    description="Employee Performance Evaluation System for SMEs",
    version=__version__,
    # interactive docs and the OpenAPI schema stay on in dev, off in production
    docs_url=None if settings.is_production else "/docs",
    openapi_url=None if settings.is_production else "/openapi.json",
    redoc_url=None,
)

# the last middleware added runs first: CORS → security → body size → routes
# (multipart framing needs a little room on top of the file itself)
app.add_middleware(BodySizeLimit, max_bytes=(settings.MAX_UPLOAD_MB + 1) * 1024 * 1024)


# ── rate limit, request log, security headers ────────────────────────────────
@app.middleware("http")
async def log_and_secure(request: Request, call_next):
    start = time.perf_counter()
    is_api = request.url.path.startswith("/api/")
    try:
        if b"%00" in request.scope.get("raw_path", b"") or b"%00" in request.scope["query_string"]:
            raise HTTPException(status_code=400, detail="Invalid characters in the address")
        if is_api:
            api_limit.by_ip(request)
        response = await call_next(request)
    except HTTPException as exc:
        response = JSONResponse({"detail": exc.detail}, exc.status_code, headers=exc.headers)
    except Exception:
        # handled here, not in an exception handler, so that errors also get
        # the security and CORS headers
        log.exception("Unhandled error on %s %s", request.method, request.url.path)
        response = JSONResponse({"detail": "Internal server error"}, 500)
    ms = (time.perf_counter() - start) * 1000
    if request.url.path != "/health":
        log.info("%s %s -> %s (%.0f ms)", request.method, request.url.path, response.status_code, ms)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    if is_api:
        response.headers.setdefault("Cache-Control", "no-store")   # employee data
    if request.url.path != "/docs":
        response.headers.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
    if settings.is_production:
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
    return response


app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=False,      # auth is a bearer token, never a cookie
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    # FastAPI's default repeats the submitted values, which can be a password
    errors = [{"loc": e["loc"], "msg": e["msg"], "type": e["type"]} for e in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": errors})


# ── routers ───────────────────────────────────────────────────────────────────
app.include_router(auth.router)
app.include_router(business.router)
app.include_router(employees.router)
app.include_router(upload.router)
app.include_router(analytics.router)


# ── health ────────────────────────────────────────────────────────────────────
@app.get("/", tags=["Health"])
def root():
    return {
        "message": f"Decision Intelligence Framework API v{__version__}",
        "health":  "/health",
    }


@app.get("/health", tags=["Health"])
def health():
    """Liveness + database check, used by Docker and the hosting platform."""
    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
        return {"status": "healthy", "database": "ok", "version": __version__}
    except Exception:
        log.exception("Health check: database unreachable")
        return JSONResponse(
            status_code=503,
            content={"status": "unhealthy", "database": "unreachable", "version": __version__},
        )
