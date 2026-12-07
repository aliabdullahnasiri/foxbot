"""Local configuration endpoints for strategy rule switches."""

from ipaddress import ip_address
from os import environ
from threading import Lock
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field, StrictBool

from bot.core.settings import get_settings, strategy_env_key
from bot.core.strategy_preferences import (
    LimitKey,
    LimitValue,
    read_limits,
    read_strategy_preferences,
    write_limits,
    write_strategy_preferences,
)
from bot.services.strategy import RULES

router = APIRouter(prefix="/api/strategy-rules", tags=["strategy rules"])
_rule_names = {name for name, _, _ in RULES}
_save_lock = Lock()


class RuleData(BaseModel):
    name: str
    enabled: bool
    locked: bool


class RulesResponse(BaseModel):
    data: list[RuleData]
    limits: dict[LimitKey, LimitValue]
    locked_limits: list[str]


class UpdateRulesRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    changes: dict[str, StrictBool] = Field(default_factory=dict, max_length=len(RULES))

    limits: dict[LimitKey, LimitValue] = Field(default_factory=dict)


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


def _locked_names() -> set[str]:
    env_names = {name.upper() for name in environ}
    return {name for name in _rule_names if strategy_env_key(name) in env_names}


def _rules_response() -> RulesResponse:
    settings = get_settings()
    locked = _locked_names()
    return RulesResponse(
        limits={"MAX_LOSS": settings.MAX_LOSS, "MAX_PROFIT": settings.MAX_PROFIT},
        locked_limits=sorted({"MAX_LOSS", "MAX_PROFIT"} & {k.upper() for k in environ}),
        data=[
            RuleData(
                name=name,
                enabled=settings.rule_enabled(name),
                locked=name in locked,
            )
            for name, _, _ in RULES
        ],
    )


@router.get("", response_model=RulesResponse)
def list_rules(request: Request) -> RulesResponse:
    """List the effective rule switches and environment locks."""
    _check_local(request)
    try:
        return _rules_response()
    except (ValueError, OSError) as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Could not read rule preferences."
        ) from exc


@router.patch("", response_model=RulesResponse)
def update_rules(request: Request, payload: UpdateRulesRequest) -> RulesResponse:
    """Save changes for the next strategy monitor start."""
    _check_local(request, write=True)
    if bool(payload.changes) == bool(payload.limits):
        raise HTTPException(422, "Supply rule changes or daily limits.")
    if payload.changes.keys() - _rule_names:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Unknown strategy rule."
        )
    with _save_lock:
        if payload.changes.keys() & _locked_names():
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "A rule is controlled by the process environment.",
            )
        try:
            current = _rules_response()
            if payload.limits:
                if payload.limits.keys() & set(current.locked_limits):
                    raise HTTPException(
                        409, "A limit is controlled by the process environment."
                    )
                write_limits({**read_limits(), **payload.limits})
                return _rules_response()
            previous = read_strategy_preferences()
            write_strategy_preferences({**previous, **payload.changes})
        except (ValueError, OSError) as exc:
            raise HTTPException(
                status.HTTP_503_SERVICE_UNAVAILABLE, "Could not save rule preferences."
            ) from exc
        for rule in current.data:
            rule.enabled = payload.changes.get(rule.name, rule.enabled)
        return current
