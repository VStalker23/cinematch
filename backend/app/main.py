from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import get_settings
from app.routers import admin, auth, catalog, me
from app.security import UNSAFE_METHODS


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title="CineMatch API", version="1.0.0")

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError):
        # Drop echoed input: it may be unserializable (NaN) or sensitive (passwords).
        errors = [{"loc": e["loc"], "msg": e["msg"], "type": e["type"]} for e in exc.errors()]
        return JSONResponse({"detail": errors}, status_code=422)

    allowed = {o.lower() for o in settings.cors_origin_list}

    @app.middleware("http")
    async def origin_check(request: Request, call_next):
        """Reject cross-site unsafe requests whose Origin is not a configured frontend origin."""
        if request.method in UNSAFE_METHODS:
            origin = request.headers.get("origin")
            if origin is not None and origin.rstrip("/").lower() not in allowed:
                return JSONResponse({"detail": "Origin not allowed"}, status_code=403)
        return await call_next(request)

    # Added after the origin check so CORS headers wrap every response.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "X-CSRF-Token", "Range"],
        expose_headers=["Content-Range", "Accept-Ranges", "Content-Length"],
    )

    for router in (auth.router, catalog.router, me.router, admin.router):
        app.include_router(router, prefix="/api")

    @app.get("/api/health", tags=["meta"])
    def health():
        from sqlalchemy import text

        from app.db import get_engine

        with get_engine().connect() as conn:
            conn.execute(text("select 1"))
        return {"status": "ok"}

    return app


app = create_app()
