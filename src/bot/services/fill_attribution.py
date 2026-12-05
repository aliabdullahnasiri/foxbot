"""Join broker executions to strategy reservations without writing to the journal."""

from __future__ import annotations

import sqlite3
from collections import defaultdict
from contextlib import closing
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from pathlib import Path


def _journal_rules(
    path: Path, scope: tuple[str, int, str]
) -> list[tuple[int | None, int, str, str, int]]:
    try:
        with closing(
            sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=1)
        ) as db:
            db.execute("BEGIN")
            columns = {row[1] for row in db.execute("PRAGMA table_info(attempts)")}
            frame = "timeframe" if "timeframe" in columns else "'M1'"
            return db.execute(
                "SELECT deal, magic, strategy, " + frame + ", bar FROM attempts "
                "WHERE server=? AND login=? AND symbol=? AND status IN ('filled','partial')",
                scope,
            ).fetchall()
    except (sqlite3.Error, OSError):
        return []


def fill_rules(
    path: Path, scope: tuple[str, int, str], deals: list[dict[str, Any]]
) -> dict[int, str]:
    """Use confirmed entry deals or verified journal comments to name the rule."""
    rules = _journal_rules(path, scope)
    by_ticket = {(ticket, magic): rule for ticket, magic, rule, _, _ in rules if ticket}
    by_comment = {
        (f"fb-{frame.lower()}-{bar}", magic): rule
        for _, magic, rule, frame, bar in rules
    }
    entries: dict[int, str] = {}
    orders: dict[int, set[str]] = defaultdict(set)
    positions: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for deal in deals:
        position = deal.get("position_id")
        if position:
            positions[position].append(deal)
        if deal.get("entry") != 0:
            continue
        magic = deal.get("magic")
        if not isinstance(magic, int):
            continue
        rule = by_ticket.get((deal["ticket"], magic))
        comment = deal.get("comment")
        if not rule and isinstance(comment, str):
            rule = by_comment.get((comment, magic))
        if rule:
            entries[deal["ticket"]] = rule
            orders[deal["order"]].add(rule)

    for deal in deals:
        candidates = orders.get(deal["order"], set())
        if deal.get("entry") == 0 and len(candidates) == 1:
            entries.setdefault(deal["ticket"], next(iter(candidates)))

    # MT5's position identifier is the original opening order ticket. Require
    # that order in this window and abstain if another entry or a reversal exists.
    for position, history in positions.items():
        opening = [deal for deal in history if deal.get("entry") == 0]
        if not opening or any(deal.get("entry") not in (0, 1, 3) for deal in history):
            continue
        if any(deal["order"] != position for deal in opening):
            continue
        candidates = orders.get(position, set())
        if len(candidates) == 1:
            rule = next(iter(candidates))
            for deal in history:
                if deal.get("entry") in (1, 3):
                    entries[deal["ticket"]] = rule
    return entries
