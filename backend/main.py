from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from slowapi.middleware import SlowAPIMiddleware

from backend.config import get_settings
from backend.routers import (admin, appointments, auth_router, doctor, doctor_space, lab, notifications, patient, public,
                             request_threads)
from backend.routers import admin_extra
from backend.security.rate_limit import limiter
from backend.utils.exceptions import register_exception_handlers

settings = get_settings()

app = FastAPI(title="VIROCARE API", version="0.6.0",
              description="Academic prototype. Synthetic data only. Not a certified medical device.")
app.state.limiter = limiter
register_exception_handlers(app)

app.add_middleware(SlowAPIMiddleware)
app.add_middleware(
    CORSMiddleware, allow_origins=settings.cors_origin_list, allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "DELETE"], allow_headers=["Authorization", "Content-Type"])

_DOC_PATHS = ("/docs", "/redoc", "/openapi.json")


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cache-Control"] = "no-store"
    if not request.url.path.startswith(_DOC_PATHS):  # Swagger UI needs external assets
        response.headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'"
    if settings.is_production:
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


for r in (public, auth_router, patient, doctor, doctor_space, lab, request_threads, appointments, notifications, admin, admin_extra):
    app.include_router(r.router)


@app.get("/api/health", tags=["meta"])
def health():
    return {"status": "ok"}
