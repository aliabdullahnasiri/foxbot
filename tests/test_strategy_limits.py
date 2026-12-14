from decimal import Decimal

import pytest

from bot.services.mt5 import MT5ServiceError
from bot.services.strategy_execution import check_order_limits


@pytest.mark.parametrize(
    ("loss", "margin", "risk_blocked", "margin_blocked"),
    [
        ("2.0001", "1.86", True, False),
        ("0.05", "10.01", False, True),
        ("0.0501", "10.01", True, True),
    ],
)
def test_order_limit_diagnostics(loss, margin, risk_blocked, margin_blocked):
    with pytest.raises(MT5ServiceError) as error:
        check_order_limits(
            {"equity": 10, "margin_free": 10}, Decimal("0.5"), Decimal(loss), Decimal(margin)
        )
    message = str(error.value)
    assert (f"{loss} > 0.05 (0.5% of equity 10)" in message) == risk_blocked
    assert (f"required {margin} > free 10" in message) == margin_blocked


def test_exact_order_limits_pass():
    check_order_limits(
        {"equity": 10, "margin_free": 10}, Decimal("0.5"), Decimal("0.05"), Decimal(10)
    )
