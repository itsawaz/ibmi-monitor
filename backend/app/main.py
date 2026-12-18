from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .config import get_settings
from .db import ReadOnlyViolation, set_db_provider
from .registry import DbRegistry
from .routers import ai, analysis, dashboard, impact, jobs, ops, session
from .warmup import Warmer

settings = get_settings()
registry = DbRegistry(settings)
warmer = Warmer(registry, settings)
set_db_provider(registry.provider)


@asynccontextmanager
async def lifespan(_: FastAPI):
    warmer.start()
    yield
    warmer.stop()


app = FastAPI(title="IBM i Monitor & Impact Analysis", version="0.2.0", lifespan=lifespan)
app.state.settings, app.state.registry, app.state.warmer = settings, registry, warmer

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
    allow_credentials=True,
    allow_methods=["GET", "POST"],  # reads, plus sign-in and AI questions. Nothing can change IBM i data.
    allow_headers=["*"],
)


@app.exception_handler(ReadOnlyViolation)
async def _ro(_: Request, exc: ReadOnlyViolation):
    return JSONResponse(status_code=500, content={"detail": f"Blocked by read-only guard: {exc}"})


@app.middleware("http")
async def _no_store(request: Request, call_next):
    response = await call_next(request)
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"  # responses are per user
    return response


@app.get("/api/health")
def health():
    return {"ok": True}


app.include_router(session.router)
app.include_router(dashboard.router)
app.include_router(impact.router)
app.include_router(jobs.router)
app.include_router(ops.router)
app.include_router(analysis.router)
app.include_router(ai.router)
