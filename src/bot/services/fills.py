"""Read executed buy/sell deals from the currently connected terminal."""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime
from decimal import Decimal
from threading import Lock
from typing import TYPE_CHECKING, Any

from bot.schemas.analytics import FillData, FillsData, FillStrategyData
from bot.services.fill_attribution import fill_rules
from bot.services.mt5 import MT5IPCError, MT5Service, MT5ServiceError

if TYPE_CHECKING:
    from pathlib import Path

    from bot.core.settings import Settings


_history_lock = Lock()


class FillAccountMismatchError(MT5ServiceError):
    """The live terminal account failed the fill report's identity check."""


def _fetch_deals(
    scope: tuple[int, str], start: int, end: int
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    with MT5Service() as terminal:
        account = terminal.account()
        if (account.get("login"), account.get("server")) != scope:
            raise FillAccountMismatchError
        history = terminal.deals_between(start, end)
        current = terminal.account()
        if (current.get("login"), current.get("server")) != scope:
            raise FillAccountMismatchError
    return account, history


def read_fills(settings: Settings, days: int, path: Path) -> FillsData:
    """Report broker executions for the configured account, symbol and time window."""
    report = FillsData(symbol=settings.MT5_SYMBOL, days=days)
    if not settings.MT5_LOGIN or not settings.MT5_SERVER:
        report.source = "unconfigured"
        return report

    offset = settings.mt5_quote_utc_offset_seconds
    end = int(datetime.now(UTC).timestamp()) + offset
    start = end - days * 86400
    scope = (settings.MT5_LOGIN, settings.MT5_SERVER)
    # Concurrent refreshes otherwise share the terminal's initialize/shutdown state.
    with _history_lock:
        try:
            account, history = _fetch_deals(scope, start, end)
        except MT5IPCError:
            account, history = _fetch_deals(scope, start, end)
    report.currency = account.get("currency")
    phases = {0: "Entry", 1: "Exit", 2: "Reversal", 3: "Close by"}
    deals = [
        deal
        for deal in history
        if deal.get("type") in (0, 1) and deal.get("symbol") == report.symbol
    ]
    strategies = fill_rules(
        path, (settings.MT5_SERVER, settings.MT5_LOGIN, report.symbol), deals
    )
    groups: dict[str, list[FillData]] = defaultdict(list)
    for deal in deals:
        try:
            fill = FillData(
                ticket=str(int(deal["ticket"])),
                order=str(int(deal["order"])),
                time=datetime.fromtimestamp(int(deal["time"]) - offset, UTC),
                side="Buy" if deal["type"] == 0 else "Sell",
                phase=phases.get(deal["entry"], "Other"),
                strategy=strategies.get(deal["ticket"]),
                lots=deal["volume"],
                price=deal["price"],
                profit=deal["profit"],
                commission=deal["commission"],
                swap=deal["swap"],
                fee=deal["fee"],
            )
        except (KeyError, TypeError, ValueError, OSError, OverflowError) as exc:
            raise MT5ServiceError("Incomplete fill history") from exc
        report.fills.append(fill)
        if fill.strategy:
            groups[fill.strategy].append(fill)
    report.fills.sort(key=lambda fill: (fill.time, int(fill.ticket)), reverse=True)
    report.total_lots = sum((row.lots for row in report.fills), Decimal(0))
    report.net = sum(
        (row.profit + row.commission + row.swap + row.fee for row in report.fills),
        Decimal(0),
    )
    report.strategies = [
        FillStrategyData(
            rule=rule,
            orders=len({fill.order for fill in fills}),
            fills=len(fills),
            net=sum(
                (
                    fill.profit + fill.commission + fill.swap + fill.fee
                    for fill in fills
                ),
                Decimal(0),
            ),
        )
        for rule, fills in sorted(groups.items())
    ]
    report.orders = len({row.order for row in report.fills})
    return report
