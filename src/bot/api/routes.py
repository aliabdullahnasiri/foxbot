from fastapi import APIRouter

from bot.api.routers.analytics import router as analytics_router
from bot.api.routers.health import router as health_router
from bot.api.routers.strategy_rules import router as strategy_rules_router


def create_app_router() -> APIRouter:
    router = APIRouter()
    router.include_router(health_router)
    router.include_router(analytics_router)
    router.include_router(strategy_rules_router)
    return router
