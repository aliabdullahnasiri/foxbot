"""Read-only analytics endpoints. Synchronous handlers run in FastAPI's thread pool."""

from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status

from bot.core.settings import Settings, get_settings
from bot.schemas.analytics import JournalResponse, ResearchResponse
from bot.services.analytics import AnalyticsService, JournalUnavailableError

router = APIRouter(prefix="/api/analytics", tags=["analytics"])


def journal_path() -> Path:
    return Path.home() / ".foxbot" / "strategy.sqlite3"


@router.get("/research", response_model=ResearchResponse)
def research() -> ResearchResponse:
    """Get historical target-before-stop rates for the published M1 study."""
    return ResearchResponse(data=AnalyticsService.research())


@router.get("/journal", response_model=JournalResponse)
def journal(
    path: Annotated[Path, Depends(journal_path)],
    settings: Annotated[Settings, Depends(get_settings)],
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0, le=2147483647)] = 0,
) -> JournalResponse:
    """Get account-scoped attempt totals and a page of the execution journal."""
    try:
        data = AnalyticsService.journal(path, settings, limit, offset)
    except JournalUnavailableError as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Strategy journal unavailable"
        ) from exc
    return JournalResponse(data=data)
