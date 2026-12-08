"""API v1 master router aggregating endpoint routers."""

from fastapi import APIRouter

from app.api.v1.endpoints import health, jobs

api_v1_router = APIRouter()
api_v1_router.include_router(health.router)
api_v1_router.include_router(jobs.router)
