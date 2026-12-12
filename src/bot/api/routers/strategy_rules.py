"""Local daily limits at the existing strategy settings endpoint."""

from ipaddress import ip_address
from os import environ
from threading import Lock
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field

from bot.core.settings import get_settings
from bot.core.strategy_preferences import (
    LimitKey,
    LimitValue,
    read_limits,
    write_limits,
)

router = APIRouter(prefix="/api/strategy-rules", tags=["daily limits"])
_save_lock = Lock()


class LimitsResponse(BaseModel):
    limits: dict[LimitKey, LimitValue]
    locked_limits: list[str]


class UpdateLimitsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    limits: dict[LimitKey, LimitValue] = Field(min_length=1)


def _check_local(request: Request, *, write: bool = False) -> None:
    host = request.url.hostname
    peer = request.client.host if request.client else ""
    try:
        local = ip_address(peer).is_loopback
    except ValueError:
        local = False
    origin = request.headers.get("origin")
    if (
        not local
        or host not in {"localhost", "127.0.0.1", "::1"}
        or (
            write
            and origin != f"{request.url.scheme}://{urlsplit(str(request.url)).netloc}"
        )
    ):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Use the local FoxBot dashboard."
        )


def _limits_response() -> LimitsResponse:
    try:
        settings = get_settings()
    except (ValueError, OSError) as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Could not read daily limits."
        ) from exc
    return LimitsResponse(
        limits={"MAX_LOSS": settings.MAX_LOSS, "MAX_PROFIT": settings.MAX_PROFIT},
        locked_limits=sorted({"MAX_LOSS", "MAX_PROFIT"} & {key.upper() for key in environ}),
    )


@router.get("", response_model=LimitsResponse)
def get_limits(request: Request) -> LimitsResponse:
    _check_local(request)
    return _limits_response()


@router.patch("", response_model=LimitsResponse)
def update_limits(request: Request, payload: UpdateLimitsRequest) -> LimitsResponse:
    _check_local(request, write=True)
    with _save_lock:
        current = _limits_response()
        if payload.limits.keys() & set(current.locked_limits):
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "A limit is controlled by the process environment.",
            )
        try:
            write_limits({**read_limits(), **payload.limits})
        except (ValueError, OSError) as exc:
            raise HTTPException(
                status.HTTP_503_SERVICE_UNAVAILABLE, "Could not save daily limits."
            ) from exc
        return _limits_response()
