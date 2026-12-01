"""Checked demo execution and durable per-account candle reservations."""

from __future__ import annotations

import sqlite3
from contextlib import closing, contextmanager
from decimal import Decimal
from time import time
from typing import TYPE_CHECKING, Any

from bot.services.mt5 import MT5ServiceError, MT5UncertainOrderError
from bot.services.strategy import MINUTE

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from bot.core.settings import Settings
    from bot.services.mt5 import MT5Service
    from bot.services.strategy import Breakout, Decision


@contextmanager
def open_journal(path: Path) -> Iterator[sqlite3.Connection]:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(path)) as db, db:
            yield db
    except (OSError, sqlite3.Error) as exc:
        raise MT5ServiceError(f"Strategy journal unavailable: {exc}") from exc


def amount(value: object, name: str, *, zero: bool = False) -> Decimal:
    if not isinstance(value, (int, float, Decimal)) or isinstance(value, bool):
        raise MT5ServiceError(f"Missing broker {name}")
    number = Decimal(str(value))
    if not number.is_finite() or number < 0 or (not zero and not number):
        raise MT5ServiceError(f"Invalid broker {name}")
    return number


def demo_account(service: MT5Service, settings: Settings) -> dict[str, Any]:
    if not settings.ENABLE_TRADING:
        raise MT5ServiceError("Strategy submission requires ENABLE_TRADING=true")
    account = service.account()
    if (
        not settings.MT5_LOGIN
        or not settings.MT5_SERVER
        or account.get("login") != settings.MT5_LOGIN
        or account.get("server") != settings.MT5_SERVER
        or account.get("trade_mode") != service.mt5.ACCOUNT_TRADE_MODE_DEMO
    ):
        raise MT5ServiceError("Select the configured demo account in MT5")
    terminal = service.terminal_info()
    if not (
        account.get("trade_allowed") is True
        and account.get("trade_expert") is True
        and terminal.get("connected") is True
        and terminal.get("trade_allowed") is True
        and terminal.get("tradeapi_disabled") is False
    ):
        raise MT5ServiceError("Automated trading permissions are unavailable")
    return account


class StrategyExecution:
    def __init__(
        self,
        service: MT5Service,
        settings: Settings,
        journal: Path,
        *,
        volume: Decimal | None = None,
    ) -> None:
        self.service = service
        self.settings = settings
        self.volume = volume
        service.validate_settings(settings)
        demo_account(service, settings)
        if (
            settings.MT5_SLIPPAGE_ALLOWANCE is None
            or settings.MT5_ROUND_TRIP_COST_PER_LOT is None
        ):
            raise MT5ServiceError(
                "Set MT5_SLIPPAGE_ALLOWANCE and MT5_ROUND_TRIP_COST_PER_LOT"
            )
        self.slip = settings.MT5_SLIPPAGE_ALLOWANCE
        self.fee = settings.MT5_ROUND_TRIP_COST_PER_LOT
        self.symbol = settings.MT5_SYMBOL
        self.scope = (settings.MT5_SERVER, settings.MT5_LOGIN, self.symbol)
        self.journal = journal
        with open_journal(journal) as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS attempts (server TEXT, login INTEGER, "
                "symbol TEXT, "
                "bar INTEGER, strategy TEXT, magic INTEGER, status TEXT, deal INTEGER, "
                "PRIMARY KEY(server,login,symbol,bar))",
            )

    def reconcile(self) -> None:
        with open_journal(self.journal) as db:
            pending = db.execute(
                "SELECT bar,magic FROM attempts WHERE server=? AND login=? "
                "AND symbol=? "
                "AND status='pending'",
                self.scope,
            ).fetchone()
            if not pending:
                return
            bar, magic = pending
            deals = self.service.deals_between(bar - 86400, int(time()) + 86400)
            for deal in deals:
                if (
                    deal.get("symbol") == self.symbol
                    and deal.get("magic") == magic
                    and deal.get("comment") == f"fb-m1-{bar}"
                    and deal.get("ticket")
                ):
                    demo_account(self.service, self.settings)
                    db.execute(
                        "UPDATE attempts SET status='filled',deal=? WHERE server=? "
                        "AND login=? "
                        "AND symbol=? AND bar=? AND status='pending'",
                        (deal["ticket"], *self.scope, bar),
                    )
                    return
            raise MT5ServiceError(
                f"Awaiting broker reconciliation for fb-m1-{bar}; inspect MT5 history"
            )

    def reserve(self, bar: int, strategy: str) -> None:
        with open_journal(self.journal) as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute(
                "SELECT 1 FROM attempts WHERE server=? AND login=? AND symbol=? "
                "AND (bar=? OR status='pending')",
                (*self.scope, bar),
            ).fetchone():
                raise MT5ServiceError(
                    "Candle already attempted or unresolved order pending"
                )
            db.execute(
                "INSERT INTO attempts VALUES (?,?,?,?,?,?,'pending',NULL)",
                (*self.scope, bar, strategy, self.settings.MT5_MAGIC),
            )

    def finish(self, bar: int, status: str, deal: int | None = None) -> None:
        with open_journal(self.journal) as db:
            db.execute(
                "UPDATE attempts SET status=?,deal=? WHERE server=? AND login=? "
                "AND symbol=? AND bar=?",
                (status, deal, *self.scope, bar),
            )

    def market(self, bar: int, signal: Breakout) -> tuple[Decimal, Decimal, Decimal]:
        settings = self.settings
        age = time() + settings.mt5_quote_utc_offset_seconds - (bar + MINUTE)
        if not 0 <= age < min(MINUTE, settings.MAX_SIGNAL_AGE_SECONDS):
            raise MT5ServiceError("Strategy candle expired")
        tick = self.service.fresh_quote(settings)
        bid, ask = Decimal(str(tick["bid"])), Decimal(str(tick["ask"]))
        price = ask if signal.side == "buy" else bid
        if (
            ask - bid > settings.MAX_SPREAD
            or abs(price - signal.entry) > settings.MAX_ENTRY_DEVIATION
        ):
            raise MT5ServiceError("Spread or entry deviation exceeds limit")
        return bid, ask, price

    def flat(self) -> None:
        if self.service.positions(self.symbol) or self.service.pending_orders(
            self.symbol
        ):
            raise MT5ServiceError("Position or pending order already exists on symbol")

    def order_volume(
        self,
        info: dict[str, Any],
        side: int,
        budget: Decimal,
        prices: tuple[Decimal, Decimal],
    ) -> Decimal:
        minimum = amount(info.get("volume_min"), "minimum lot")
        maximum = amount(info.get("volume_max"), "maximum lot")
        step = amount(info.get("volume_step"), "lot step")
        if self.volume is not None:
            if not self.volume.is_finite() or not minimum <= self.volume <= maximum:
                raise MT5ServiceError(
                    f"Volume must be between {minimum} and {maximum} lots"
                )
            if self.volume % step:
                raise MT5ServiceError(f"Volume must be a multiple of {step} lots")
            return self.volume

        per_lot = (
            self.service.calc_profit(side, self.symbol, minimum, *prices) / minimum
            + self.fee
        )
        volume = (min(maximum, budget / per_lot) // step) * step
        if volume < minimum:
            raise MT5ServiceError("Minimum lot exceeds risk budget")
        return volume

    def request(
        self, bar: int, signal: Breakout, account: dict[str, Any]
    ) -> tuple[dict[str, Any], Decimal, Decimal, tuple[Decimal, Decimal]]:
        service, settings = self.service, self.settings
        info = service.symbol_info(self.symbol)
        side = (
            service.mt5.ORDER_TYPE_BUY
            if signal.side == "buy"
            else service.mt5.ORDER_TYPE_SELL
        )
        if info.get("trade_mode") not in (
            service.mt5.SYMBOL_TRADE_MODE_FULL,
            (
                service.mt5.SYMBOL_TRADE_MODE_LONGONLY
                if signal.side == "buy"
                else service.mt5.SYMBOL_TRADE_MODE_SHORTONLY
            ),
        ):
            raise MT5ServiceError("Symbol trading permissions exclude this direction")
        bid, ask, price = self.market(bar, signal)
        point = amount(info.get("point"), "point")
        tick_size = amount(info.get("trade_tick_size"), "tick size")
        distance = point * max(
            amount(info.get(key), key, zero=True)
            for key in ("trade_stops_level", "trade_freeze_level")
        )
        exit_quote = bid if signal.side == "buy" else ask
        stop_gap, target_gap = exit_quote - signal.stop, signal.target - exit_quote
        if signal.side == "sell":
            stop_gap, target_gap = -stop_gap, -target_gap
        if (
            min(stop_gap, target_gap) <= 0
            or min(stop_gap, target_gap) < distance
            or min(signal.stop, signal.target) <= 0
            or signal.stop % tick_size
            or signal.target % tick_size
            or not min(signal.stop, signal.target)
            < price
            < max(signal.stop, signal.target)
        ):
            raise MT5ServiceError("Invalid stop or target at current price")
        adverse = self.slip if signal.side == "buy" else -self.slip
        worst_entry, worst_stop = price + adverse, signal.stop - adverse
        if min(worst_entry, worst_stop) <= 0:
            raise MT5ServiceError("Invalid slippage-adjusted price")
        budget = amount(account.get("equity"), "equity") * settings.RISK_PERCENT / 100
        volume = self.order_volume(info, side, budget, (worst_entry, worst_stop))
        loss = (
            service.calc_profit(side, self.symbol, volume, worst_entry, worst_stop)
            + volume * self.fee
        )
        margin = service.calc_margin(side, self.symbol, volume, worst_entry)
        if loss > budget or margin > amount(
            account.get("margin_free"), "free margin", zero=True
        ):
            raise MT5ServiceError("Risk or margin limit exceeded")
        return (
            {
                "action": service.mt5.TRADE_ACTION_DEAL,
                "symbol": self.symbol,
                "type": side,
                "volume": float(volume),
                "price": float(price),
                "sl": float(signal.stop),
                "tp": float(signal.target),
                "magic": settings.MT5_MAGIC,
                "comment": f"fb-m1-{bar}",
                "type_time": service.mt5.ORDER_TIME_GTC,
                "type_filling": service.get_filling_mode(self.symbol),
                "deviation": min(service.deviation, int(self.slip // point)),
            },
            loss,
            margin,
            (bid, ask),
        )

    def execute(self, bar: int, decisions: list[Decision]) -> str:
        signals = [d for d in decisions if d.signal is not None]
        if not signals:
            return "No signal"
        if len({d.signal.side for d in signals if d.signal}) > 1:
            return "Skipped · conflicting BUY and SELL signals"
        try:
            account = demo_account(self.service, self.settings)
            self.reconcile()
            self.flat()
            reasons = []
            for decision in signals:
                if decision.signal is None:
                    continue
                try:
                    prepared = self.request(bar, decision.signal, account)
                except MT5ServiceError as exc:
                    reasons.append(str(exc))
                    continue
                return self.submit(bar, decision.name, decision.signal, prepared)
            return "Skipped · " + ", ".join(dict.fromkeys(reasons))
        except MT5ServiceError as exc:
            return f"Skipped · {exc}"

    def submit(
        self,
        bar: int,
        name: str,
        signal: Breakout,
        prepared: tuple[dict[str, Any], Decimal, Decimal, tuple[Decimal, Decimal]],
    ) -> str:
        request, loss, margin, quote = prepared
        reserved = False

        def guard() -> None:
            nonlocal reserved
            self.reserve(bar, name)
            reserved = True
            self.flat()
            bid, ask, _ = self.market(bar, signal)
            if (bid, ask) != quote:
                raise MT5ServiceError("Quote changed during broker check")
            current = demo_account(self.service, self.settings)
            budget = (
                amount(current.get("equity"), "equity")
                * self.settings.RISK_PERCENT
                / 100
            )
            if loss > budget or margin > amount(
                current.get("margin_free"), "free margin", zero=True
            ):
                raise MT5ServiceError("Account risk or margin changed")

        login = self.settings.MT5_LOGIN
        if login is None:
            raise MT5ServiceError("Missing configured demo login")
        try:
            result = self.service.checked_request(
                request,
                submit=True,
                before_send=guard,
                demo_identity=(login, self.settings.MT5_SERVER),
            )
        except MT5UncertainOrderError as exc:
            return f"Pending reconciliation · {exc}"
        except MT5ServiceError as exc:
            if reserved:
                self.finish(bar, "rejected")
            return f"Skipped · {exc}"
        self.finish(bar, result["status"], result["deal"])
        return (
            f"{name} · {result['status']} {request['volume']} lots "
            f"· deal {result['deal']}"
        )
