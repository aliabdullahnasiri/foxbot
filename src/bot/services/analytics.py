"""Read the published comparison and the operator's local strategy journal."""

import csv
import sqlite3
from contextlib import closing
from datetime import UTC, date, datetime
from importlib.resources import files
from pathlib import Path

from bot.core.settings import Settings
from bot.schemas.analytics import AttemptData, ComparisonData, JournalData, ResearchData
from bot.services.strategy import RULES


class JournalUnavailableError(Exception):
    """The journal exists but cannot provide a consistent report."""


class AnalyticsService:
    @staticmethod
    def research() -> ResearchData:
        """Return the fixed, two-half comparison published in the project README."""
        resource = files("bot").joinpath("resources/m1_comparison.csv")
        with resource.open(encoding="utf-8") as stream:
            rules = [
                ComparisonData.model_validate(row) for row in csv.DictReader(stream)
            ]
        published = {rule.name for rule in rules}
        return ResearchData(
            symbol="XAUUSD.m",
            timeframe="M1",
            start=date(2026, 11, 9),
            end=date(2026, 11, 30),
            bars=20000,
            rules=rules,
            unreported_rules=sorted(
                name for name, _, _ in RULES if name not in published
            ),
        )

    @staticmethod
    def journal(path: Path, settings: Settings, limit: int, offset: int) -> JournalData:
        """Read one snapshot scoped to the strategy operator's account and symbol."""
        if not settings.MT5_LOGIN or not settings.MT5_SERVER:
            return JournalData(source="unconfigured")
        scope = (settings.MT5_SERVER, settings.MT5_LOGIN, settings.MT5_SYMBOL)
        where = " FROM attempts WHERE server=? AND login=? AND symbol=?"
        try:
            path.stat()
        except FileNotFoundError:
            return JournalData(source="missing")
        except OSError as exc:
            raise JournalUnavailableError from exc
        try:
            with closing(
                sqlite3.connect(
                    path.resolve().as_uri() + "?mode=ro", uri=True, timeout=1
                )
            ) as db:
                db.execute("BEGIN")
                columns = {row[1] for row in db.execute("PRAGMA table_info(attempts)")}
                if not columns:
                    return JournalData(source="missing")
                frame = "timeframe" if "timeframe" in columns else "'M1'"
                status = "CASE WHEN status LIKE 'fc-%' THEN 'closing' ELSE status END"
                counts = dict(
                    db.execute(
                        f"SELECT {status}, count(*)" + where + " GROUP BY 1", scope
                    )
                )
                rows = db.execute(
                    f"SELECT bar,symbol,{frame},strategy,{status}"
                    + where
                    + " ORDER BY bar DESC,3 ASC LIMIT ? OFFSET ?",
                    (*scope, limit, offset),
                )
                attempts = [
                    AttemptData(
                        candle_utc=datetime.fromtimestamp(
                            bar - settings.mt5_quote_utc_offset_seconds, UTC
                        ),
                        symbol=symbol,
                        timeframe=period,
                        strategy=rule,
                        status=phase,
                    )
                    for bar, symbol, period, rule, phase in rows
                ]
        except (sqlite3.Error, OSError, OverflowError, ValueError, TypeError) as exc:
            raise JournalUnavailableError from exc
        return JournalData(
            source="ready", total=sum(counts.values()), counts=counts, attempts=attempts
        )
