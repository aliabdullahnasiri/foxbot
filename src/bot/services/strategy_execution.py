"""Checked demo execution and durable per-account candle reservations."""

from __future__ import annotations

import sqlite3
from contextlib import closing, contextmanager
from decimal import Decimal, InvalidOperation
from time import time
from typing import TYPE_CHECKING, Any, NamedTuple

from bot.services.mt5 import MT5ServiceError, MT5UncertainOrderError
from bot.services.strategy import STRATEGY_NAME
from bot.services.timeframe import Timeframe

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from bot.core.settings import Settings
    from bot.services.mt5 import MT5Service
    from bot.services.strategy import CandleSignal


MAX_DEMO_RISK_PERCENT = Decimal(100)
MAX_ENTRY_CHECKS = 3


class EntryQuoteChangedError(MT5ServiceError):
    """The validated entry quote moved before order_send."""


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


def check_order_limits(
    account: dict[str, Any], risk_percent: Decimal, loss: Decimal, margin: Decimal
) -> None:
    equity = amount(account.get("equity"), "equity")
    budget = equity * risk_percent / 100
    free = amount(account.get("margin_free"), "free margin", zero=True)
    reasons = []
    if loss > budget:
        reasons.append(
            f"Risk limit exceeded: stop loss including slippage and fees {loss:f} "
            f"> {budget:f} ({risk_percent:f}% of equity {equity:f})"
        )
    if margin > free:
        reasons.append(f"Insufficient margin: required {margin:f} > free {free:f}")
    if reasons:
        raise MT5ServiceError("; ".join(reasons))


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


class StrategyQuote(NamedTuple):
    bid: Decimal
    ask: Decimal
    price: Decimal
    stop: Decimal
    target: Decimal

    def validate_levels(self, info: dict[str, Any]) -> None:
        point = amount(info.get("point"), "point")
        tick_size = amount(info.get("trade_tick_size"), "tick size")
        distance = point * max(
            amount(info.get(key), key, zero=True)
            for key in ("trade_stops_level", "trade_freeze_level")
        )
        lower, upper = sorted((self.stop, self.target))
        exit_quote = self.bid if self.stop < self.target else self.ask
        if (
            not 0 < lower < self.bid <= self.ask < upper
            or min(exit_quote - lower, upper - exit_quote) < distance
            or self.stop % tick_size
            or self.target % tick_size
        ):
            raise MT5ServiceError("Invalid stop or target at current price")


def strategy_quote(
    service: MT5Service, settings: Settings, timeframe: Timeframe, signal: CandleSignal
) -> StrategyQuote:
    opened = signal.bar + timeframe.seconds
    age = time() + settings.mt5_quote_utc_offset_seconds - opened
    window = min(timeframe.seconds, settings.MAX_SIGNAL_AGE_SECONDS)
    if not 0 <= age < window:
        raise MT5ServiceError("Strategy candle expired")
    tick = service.fresh_quote(settings)
    if not opened * 1000 <= tick["time_msc"] < (opened + window) * 1000:
        raise MT5ServiceError("Quote outside the new candle window")
    bid, ask = Decimal(str(tick["bid"])), Decimal(str(tick["ask"]))
    price = ask if signal.side == "buy" else bid
    if (
        ask - bid > settings.MAX_SPREAD
        or abs(price - signal.reference) > settings.MAX_ENTRY_DEVIATION
    ):
        raise MT5ServiceError("Spread or entry deviation exceeds limit")
    stop, target = signal.levels(price)
    return StrategyQuote(bid, ask, price, stop, target)


class StrategyExecution:
    def __init__(
        self,
        service: MT5Service,
        settings: Settings,
        journal: Path,
        *,
        volume: Decimal,
        timeframe: Timeframe = Timeframe.M1,
        risk_percent: Decimal | None = None,
    ) -> None:
        self.service = service
        self.settings = settings
        self.timeframe = timeframe
        self.volume = volume
        self.risk_percent = settings.RISK_PERCENT if risk_percent is None else risk_percent
        if not self.risk_percent.is_finite() or not 0 < self.risk_percent <= MAX_DEMO_RISK_PERCENT:
            raise MT5ServiceError("Demo risk must be above 0 and at most 100% of equity")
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
        self.validate_volume(service.symbol_info(self.symbol))
        self.scope = (settings.MT5_SERVER, settings.MT5_LOGIN, self.symbol)
        self.journal = journal
        with open_journal(journal) as db:
            db.execute("BEGIN IMMEDIATE")
            columns = db.execute("PRAGMA table_info(attempts)").fetchall()
            legacy = bool(columns) and "timeframe" not in {row[1] for row in columns}
            if legacy:
                db.execute("ALTER TABLE attempts RENAME TO attempts_m1")
            db.execute(
                "CREATE TABLE IF NOT EXISTS attempts (server TEXT, login INTEGER, "
                "symbol TEXT, "
                "bar INTEGER, strategy TEXT, magic INTEGER, status TEXT, deal INTEGER, "
                "timeframe TEXT NOT NULL, "
                "PRIMARY KEY(server,login,symbol,timeframe,bar))",
            )

            if legacy:
                db.execute("INSERT INTO attempts SELECT *, 'M1' FROM attempts_m1")
                db.execute("DROP TABLE attempts_m1")

    def reconcile(self) -> None:
        with open_journal(self.journal) as db:
            pending = db.execute(
                "SELECT bar,magic,timeframe,status FROM attempts "
                "WHERE server=? AND login=? AND symbol=? "
                "AND (status='pending' OR status LIKE 'fc-%')",
                self.scope,
            ).fetchone()
            if not pending:
                return
            bar, magic, timeframe, phase = pending
            comment = f"fb-{timeframe.lower()}-{bar}" if phase == "pending" else phase
            deals = self.service.deals_between(bar - 86400, int(time()) + 86400)
            for deal in deals:
                if (
                    deal.get("symbol") == self.symbol
                    and deal.get("magic") == magic
                    and deal.get("comment") == comment
                    and deal.get("ticket")
                ):
                    if phase != "pending":
                        identifier = int(phase.rsplit("-", 1)[1], 16)
                        if (
                            deal.get("position_id") != identifier
                            or deal.get("entry") != self.service.mt5.DEAL_ENTRY_OUT
                        ):
                            continue
                        if any(
                            p.get("identifier") == identifier
                            for p in self.service.positions(self.symbol)
                        ):
                            break
                    demo_account(self.service, self.settings)
                    db.execute(
                        "UPDATE attempts SET status=?,deal=? WHERE server=? "
                        "AND login=? "
                        "AND symbol=? AND timeframe=? AND bar=? AND status=?",
                        (
                            "filled" if phase == "pending" else "closed",
                            deal["ticket"],
                            *self.scope,
                            timeframe,
                            bar,
                            phase,
                        ),
                    )
                    return
            raise MT5ServiceError(
                f"Awaiting broker reconciliation for {comment}; inspect MT5 history"
            )

    def reserve(self, bar: int, strategy: str) -> None:
        with open_journal(self.journal) as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute(
                "SELECT 1 FROM attempts WHERE server=? AND login=? AND symbol=? "
                "AND ((timeframe=? AND bar=?) "
                "OR status='pending' OR status LIKE 'fc-%')",
                (*self.scope, self.timeframe.name, bar),
            ).fetchone():
                raise MT5ServiceError(
                    "Candle already attempted or unresolved order pending"
                )
            db.execute(
                "INSERT INTO attempts VALUES (?,?,?,?,?,?,'pending',NULL,?)",
                (
                    *self.scope,
                    bar,
                    strategy,
                    self.settings.MT5_MAGIC,
                    self.timeframe.name,
                ),
            )

    def finish(self, bar: int, status: str, deal: int | None = None) -> None:
        with open_journal(self.journal) as db:
            db.execute(
                "UPDATE attempts SET status=?,deal=? WHERE server=? AND login=? "
                "AND symbol=? AND timeframe=? AND bar=?",
                (status, deal, *self.scope, self.timeframe.name, bar),
            )

    def daily_position_owned(self, db: sqlite3.Connection, position: int) -> bool:
        history = self.service.position_deals(position)
        entries = [
            deal
            for deal in history
            if deal.get("entry") == self.service.mt5.DEAL_ENTRY_IN
        ]
        if not entries:
            raise MT5ServiceError("Missing opening deal in daily history")
        matched = []
        for deal in entries:
            row = db.execute(
                "SELECT 1 FROM attempts WHERE server=? AND login=? AND symbol=? "
                "AND magic=? AND (deal=? OR 'fb-' || lower(timeframe) || '-' || bar=?) "
                "AND status IN ('filled','partial')",
                (
                    *self.scope,
                    deal.get("magic"),
                    deal.get("ticket"),
                    deal.get("comment"),
                ),
            ).fetchone()
            if not row and str(deal.get("comment", "")).startswith("fb-"):
                raise MT5ServiceError(
                    "Unverified strategy opening deal in daily history"
                )
            matched.append(bool(row))
        if any(matched) and (
            not all(matched) or any(d.get("entry") not in (0, 1, 3) for d in history)
        ):
            raise MT5ServiceError("Ambiguous daily position ownership")
        return all(matched)

    def check_daily_limits(self) -> None:
        profit, loss = self.settings.MAX_PROFIT, self.settings.MAX_LOSS
        if profit is None and loss is None:
            return
        now = int(time())
        offset = self.settings.mt5_quote_utc_offset_seconds
        history = self.service.deals_between(now - now % 86400 + offset, now + offset)
        owned: dict[int, bool] = {}
        net = Decimal(0)
        with open_journal(self.journal) as db:
            for deal in sorted(
                history, key=lambda d: (d.get("time_msc", 0), d.get("ticket", 0))
            ):
                if deal.get("symbol") != self.symbol or deal.get("type") not in (0, 1):
                    continue
                position = deal.get("position_id")
                if not position:
                    raise MT5ServiceError("Missing position in daily history")
                if position not in owned:
                    owned[position] = self.daily_position_owned(db, position)
                if owned[position]:
                    try:
                        change = sum(
                            (
                                Decimal(str(deal[k]))
                                for k in ("profit", "commission", "swap", "fee")
                            ),
                            Decimal(0),
                        )
                        if not change.is_finite():
                            raise ValueError
                    except (InvalidOperation, ValueError, KeyError) as exc:
                        raise MT5ServiceError(
                            "Incomplete realized strategy P&L"
                        ) from exc
                    net += change
                    if (
                        profit is not None
                        and net >= profit
                        or loss is not None
                        and net <= -loss
                    ):
                        raise MT5ServiceError("Daily strategy P&L limit reached")

    def flat(self) -> None:
        if self.service.positions(self.symbol) or self.service.pending_orders(
            self.symbol
        ):
            raise MT5ServiceError("Position or pending order already exists on symbol")

    def strategy_positions(self) -> list[dict[str, Any]]:
        if self.service.pending_orders(self.symbol):
            raise MT5ServiceError("Pending order already exists on symbol")
        positions = self.service.positions(self.symbol)
        with open_journal(self.journal) as db:
            for position in positions:
                identifier = position.get("identifier")
                if not identifier or position.get("magic") != self.settings.MT5_MAGIC:
                    raise MT5ServiceError("Unmanaged position already exists on symbol")
                history = self.service.position_deals(identifier)
                # A netting position may also contain another operator's entries.
                entries = [
                    d
                    for d in history
                    if d.get("entry") != self.service.mt5.DEAL_ENTRY_OUT
                ]
                for entry in entries:
                    if (
                        entry.get("entry") != self.service.mt5.DEAL_ENTRY_IN
                        or entry.get("magic") != self.settings.MT5_MAGIC
                        or not db.execute(
                            "SELECT 1 FROM attempts "
                            "WHERE server=? AND login=? AND symbol=? "
                            "AND deal=? AND status IN ('filled','partial') "
                            "AND 'fb-' || lower(timeframe) || '-' || bar = ?",
                            (*self.scope, entry.get("ticket"), entry.get("comment")),
                        ).fetchone()
                    ):
                        raise MT5ServiceError(
                            "Cannot verify strategy ownership of position"
                        )
                if not entries:
                    raise MT5ServiceError("Missing opening deal for strategy position")
        return positions

    def change_phase(self, bar: int, previous: str, current: str) -> None:
        with open_journal(self.journal) as db:
            updated = db.execute(
                "UPDATE attempts SET status=? WHERE server=? AND login=? AND symbol=? "
                "AND timeframe=? AND bar=? AND status=?",
                (current, *self.scope, self.timeframe.name, bar, previous),
            )
            if updated.rowcount != 1:
                raise MT5ServiceError("Replacement attempt already reconciled")

    def close_previous(
        self, signal: CandleSignal, position: dict[str, Any], login: int
    ) -> None:
        bar = signal.bar
        ticket, identifier = position["ticket"], position["identifier"]
        comment = f"fc-{self.timeframe.name.lower()}-{bar:x}-{identifier:x}"

        def guard() -> None:
            demo_account(self.service, self.settings)
            strategy_quote(self.service, self.settings, self.timeframe, signal)
            current = next(
                (p for p in self.strategy_positions() if p["ticket"] == ticket), {}
            )
            if any(
                current.get(k) != position[k] for k in ("identifier", "type", "volume")
            ):
                raise MT5ServiceError("Strategy position changed before close")
            self.change_phase(bar, "pending", comment)

        result = self.service.close_position(
            ticket,
            self.settings,
            submit=True,
            comment=comment,
            before_send=guard,
            demo_identity=(login, self.settings.MT5_SERVER),
        )
        if result["status"] != "filled":
            raise MT5ServiceError("Previous position only partially closed")
        self.change_phase(bar, comment, "pending")

    def validate_volume(self, info: dict[str, Any]) -> None:
        volume = self.volume
        minimum = amount(info.get("volume_min"), "minimum lot")
        maximum = amount(info.get("volume_max"), "maximum lot")
        step = amount(info.get("volume_step"), "lot step")
        if not volume.is_finite() or not minimum <= volume <= maximum or volume % step:
            raise MT5ServiceError(
                f"{self.symbol} cannot accept {volume} lots. "
                f"Broker minimum {minimum}, maximum {maximum}, step {step} lots."
            )

    def request(
        self, signal: CandleSignal, account: dict[str, Any]
    ) -> tuple[dict[str, Any], Decimal, Decimal, StrategyQuote]:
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
        quote = strategy_quote(service, settings, self.timeframe, signal)
        quote.validate_levels(info)
        self.validate_volume(info)
        point = amount(info.get("point"), "point")
        adverse = self.slip if signal.side == "buy" else -self.slip
        worst_entry, worst_stop = quote.price + adverse, quote.stop - adverse
        if min(worst_entry, worst_stop) <= 0:
            raise MT5ServiceError("Invalid slippage-adjusted price")
        volume = self.volume
        loss = (
            service.calc_profit(side, self.symbol, volume, worst_entry, worst_stop)
            + volume * self.fee
        )
        margin = service.calc_margin(side, self.symbol, volume, worst_entry)
        check_order_limits(account, self.risk_percent, loss, margin)
        return (
            {
                "action": service.mt5.TRADE_ACTION_DEAL,
                "symbol": self.symbol,
                "type": side,
                "volume": float(volume),
                "price": float(quote.price),
                "sl": float(quote.stop),
                "tp": float(quote.target),
                "magic": settings.MT5_MAGIC,
                "comment": f"fb-{self.timeframe.name.lower()}-{signal.bar}",
                "type_time": service.mt5.ORDER_TIME_GTC,
                "type_filling": service.get_filling_mode(self.symbol),
                "deviation": min(service.deviation, int(self.slip // point)),
            },
            loss,
            margin,
            quote,
        )

    def execute(self, signal: CandleSignal) -> str:
        try:
            account = demo_account(self.service, self.settings)
            self.reconcile()
            self.check_daily_limits()
            positions = self.strategy_positions()
            prepared = self.request(signal, account)
            self.reserve(signal.bar, STRATEGY_NAME)
            return self._submit(signal, prepared, positions)
        except MT5ServiceError as exc:
            return f"Skipped · {exc}"

    def recheck_entry(
        self,
        signal: CandleSignal,
        loss: Decimal,
        margin: Decimal,
        quote: StrategyQuote,
    ) -> None:
        self.flat()
        self.check_daily_limits()
        if strategy_quote(self.service, self.settings, self.timeframe, signal) != quote:
            raise EntryQuoteChangedError("Quote changed during broker check")
        current = demo_account(self.service, self.settings)
        check_order_limits(current, self.risk_percent, loss, margin)

    def _submit(
        self,
        signal: CandleSignal,
        prepared: tuple[dict[str, Any], Decimal, Decimal, StrategyQuote],
        positions: list[dict[str, Any]],
    ) -> str:
        bar = signal.bar
        request, loss, margin, quote = prepared
        closed = 0

        def guard() -> None:
            self.recheck_entry(signal, loss, margin, quote)

        login = self.settings.MT5_LOGIN
        if login is None:
            raise MT5ServiceError("Missing configured demo login")
        try:
            if positions:
                self.service.checked_request(request, submit=False)
                for position in positions:
                    self.close_previous(signal, position, login)
                    closed += 1
                self.flat()
                self.check_daily_limits()
                request, loss, margin, quote = self.request(
                    signal, demo_account(self.service, self.settings)
                )
            attempt = 1
            while True:
                try:
                    result = self.service.checked_request(
                        request,
                        submit=True,
                        before_send=guard,
                        demo_identity=(login, self.settings.MT5_SERVER),
                    )
                    break
                except EntryQuoteChangedError as exc:
                    if attempt == MAX_ENTRY_CHECKS:
                        raise MT5ServiceError(f"{exc} ({attempt} attempts)") from exc
                    attempt += 1
                    request, loss, margin, quote = self.request(
                        signal, demo_account(self.service, self.settings)
                    )
        except MT5UncertainOrderError as exc:
            return f"Pending reconciliation · {exc}"
        except MT5ServiceError as exc:
            self.finish(bar, "rejected")
            return (
                f"Closed {closed} · entry skipped · {exc}"
                if closed
                else f"Skipped · {exc}"
            )
        self.finish(bar, result["status"], result["deal"])
        prefix = f"Closed {closed} · " if closed else ""
        return (
            f"{prefix}{result['status']} {request['volume']} lots · deal {result['deal']}"
            f"\nRequested {quote.price} · SL {quote.stop} · TP {quote.target}"
        )
