from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .config import get_settings
from .db import ReadOnlyViolation, get_db
from .warmup import Warmer
from .routers import dashboard, impact, jobs, ops

settings = get_settings()
warmer = Warmer(get_db(), settings)


@asynccontextmanager
async def lifespan(_: FastAPI):
    warmer.start()
    yield
    warmer.stop()


app = FastAPI(title="IBM i Monitor & Impact Analysis", version="0.1.0", lifespan=lifespan)


@app.middleware("http")
async def _activity(request: Request, call_next):
    if request.url.path != "/api/health":
        warmer.touch()  # someone is using the app, so keep the screens warm
    return await call_next(request)


app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
    allow_methods=["GET"],  # the API is read-only by design
    allow_headers=["*"],
)


@app.exception_handler(ReadOnlyViolation)
async def _ro(_: Request, exc: ReadOnlyViolation):
    return JSONResponse(status_code=500, content={"detail": f"Blocked by read-only guard: {exc}"})


@app.get("/api/health")
def health():
    return {"ok": True, "mock_mode": settings.mock_mode}


app.include_router(dashboard.router)
app.include_router(impact.router)
app.include_router(jobs.router)
app.include_router(ops.router)
