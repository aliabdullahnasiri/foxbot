"""Checked demo execution and durable per-account candle reservations."""

from __future__ import annotations

import sqlite3
from contextlib import closing, contextmanager
from dataclasses import replace
from decimal import Decimal, InvalidOperation
from time import time
from typing import TYPE_CHECKING, Any

from bot.services.mt5 import MT5ServiceError, MT5UncertainOrderError
from bot.services.strategy import (
    ACTIVE_VOTE_THRESHOLD,
    vote_counts,
    vote_direction,
)
from bot.services.timeframe import Timeframe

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
        timeframe: Timeframe = Timeframe.M1,
    ) -> None:
        self.service = service
        self.settings = settings
        self.timeframe = timeframe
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
        if volume is not None:
            self.validate_volume(volume, service.symbol_info(self.symbol))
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

    def market(self, bar: int, signal: Breakout) -> tuple[Decimal, Decimal, Decimal]:
        settings = self.settings
        age = (
            time()
            + settings.mt5_quote_utc_offset_seconds
            - (bar + self.timeframe.seconds)
        )
        if not 0 <= age < min(self.timeframe.seconds, settings.MAX_SIGNAL_AGE_SECONDS):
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
        self, bar: int, signal: Breakout, position: dict[str, Any], login: int
    ) -> None:
        ticket, identifier = position["ticket"], position["identifier"]
        comment = f"fc-{self.timeframe.name.lower()}-{bar:x}-{identifier:x}"

        def guard() -> None:
            demo_account(self.service, self.settings)
            self.market(bar, signal)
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

    def validate_volume(self, volume: Decimal, info: dict[str, Any]) -> None:
        minimum = amount(info.get("volume_min"), "minimum lot")
        maximum = amount(info.get("volume_max"), "maximum lot")
        step = amount(info.get("volume_step"), "lot step")
        if not volume.is_finite() or not minimum <= volume <= maximum or volume % step:
            raise MT5ServiceError(
                f"{self.symbol} cannot accept {volume} lots. "
                f"Broker minimum {minimum}, maximum {maximum}, step {step} lots."
            )

    def order_volume(
        self,
        info: dict[str, Any],
        side: int,
        budget: Decimal,
        prices: tuple[Decimal, Decimal],
    ) -> Decimal:
        if self.volume is not None:
            self.validate_volume(self.volume, info)
            return self.volume

        minimum = amount(info.get("volume_min"), "minimum lot")
        maximum = amount(info.get("volume_max"), "maximum lot")
        step = amount(info.get("volume_step"), "lot step")
        per_lot = (
            self.service.calc_profit(side, self.symbol, minimum, *prices) / minimum
            + self.fee
        )
        volume = (min(maximum, budget / per_lot) // step) * step
        if volume < minimum:
            raise MT5ServiceError("Minimum lot exceeds risk budget")
        return volume

    def request(
        self,
        bar: int,
        signal: Breakout,
        account: dict[str, Any],
        *,
        require_cross: bool = False,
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
        if require_cross and (
            price <= signal.entry if signal.side == "buy" else price >= signal.entry
        ):
            raise MT5ServiceError("Quote moved back across entry trigger")
        signal = replace(signal, target=price + 2 * (price - signal.stop))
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
                "comment": f"fb-{self.timeframe.name.lower()}-{bar}",
                "type_time": service.mt5.ORDER_TIME_GTC,
                "type_filling": service.get_filling_mode(self.symbol),
                "deviation": min(service.deviation, int(self.slip // point)),
            },
            loss,
            margin,
            (bid, ask),
        )

    def execute(
        self, bar: int, decisions: list[Decision], *, selected: str | None = None
    ) -> str:
        expected_names = [name for name, _, _ in self.settings.strategy_rules]
        if [d.name for d in decisions] != expected_names:
            return "Skipped · incomplete or inconsistent strategy ballot"
        buys, sells = vote_counts(decisions)
        side = vote_direction(
            buys,
            sells,
            len(decisions),
            ignore_abstains=self.settings.STRATEGY_IGNORE_ABSTAINS,
            consensus_entry=self.settings.STRATEGY_CONSENSUS_ENTRY,
        )
        if side is None:
            if self.settings.STRATEGY_CONSENSUS_ENTRY:
                return f"Skipped · need >{ACTIVE_VOTE_THRESHOLD}% of enabled rules"
            if self.settings.STRATEGY_IGNORE_ABSTAINS:
                return f"Skipped · need >{ACTIVE_VOTE_THRESHOLD}% of active votes"
            return "Skipped · no strict majority"
        signals = [d for d in decisions if d.signal and d.signal.side == side]
        try:
            account = demo_account(self.service, self.settings)
            self.reconcile()
            self.check_daily_limits()
            positions = self.strategy_positions()
            reasons = []
            for decision in signals:
                if decision.signal is None or (
                    selected is not None and decision.name != selected
                ):
                    continue
                try:
                    prepared = self.request(
                        bar,
                        decision.signal,
                        account,
                        require_cross=selected is not None,
                    )
                except MT5ServiceError as exc:
                    reasons.append(str(exc))
                    continue
                return self.submit(
                    bar,
                    decision.name,
                    decision.signal,
                    prepared,
                    positions,
                    require_cross=selected is not None,
                )
            return "Skipped · " + ", ".join(dict.fromkeys(reasons))
        except MT5ServiceError as exc:
            return f"Skipped · {exc}"

    def recheck_entry(
        self,
        bar: int,
        signal: Breakout,
        loss: Decimal,
        margin: Decimal,
        quote: tuple[Decimal, Decimal],
    ) -> None:
        self.flat()
        self.check_daily_limits()
        bid, ask, _ = self.market(bar, signal)
        if (bid, ask) != quote:
            raise MT5ServiceError("Quote changed during broker check")
        current = demo_account(self.service, self.settings)
        budget = (
            amount(current.get("equity"), "equity") * self.settings.RISK_PERCENT / 100
        )
        if loss > budget or margin > amount(
            current.get("margin_free"), "free margin", zero=True
        ):
            raise MT5ServiceError("Account risk or margin changed")

    def submit(
        self,
        bar: int,
        name: str,
        signal: Breakout,
        prepared: tuple[dict[str, Any], Decimal, Decimal, tuple[Decimal, Decimal]],
        positions: list[dict[str, Any]],
        *,
        require_cross: bool = False,
    ) -> str:
        request, loss, margin, quote = prepared
        reserved = False
        closed = 0

        def guard() -> None:
            nonlocal reserved
            if not reserved:
                self.reserve(bar, name)
                reserved = True
            self.recheck_entry(bar, signal, loss, margin, quote)

        login = self.settings.MT5_LOGIN
        if login is None:
            raise MT5ServiceError("Missing configured demo login")
        try:
            if positions:
                self.service.checked_request(request, submit=False)
                self.reserve(bar, name)
                reserved = True
                for position in positions:
                    self.close_previous(bar, signal, position, login)
                    closed += 1
                self.flat()
                request, loss, margin, quote = self.request(
                    bar,
                    signal,
                    demo_account(self.service, self.settings),
                    require_cross=require_cross,
                )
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
            return (
                f"Closed {closed} · entry skipped · {exc}"
                if closed
                else f"Skipped · {exc}"
            )
        self.finish(bar, result["status"], result["deal"])
        prefix = f"Closed {closed} · " if closed else ""
        return (
            f"{prefix}{name} · {result['status']} {request['volume']} lots "
            f"· deal {result['deal']}"
        )
