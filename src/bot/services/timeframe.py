"""Fixed-duration intraday candles supported by MetaTrader 5."""

from enum import Enum


class Timeframe(Enum):
    M1 = 1
    M2 = 2
    M3 = 3
    M4 = 4
    M5 = 5
    M6 = 6
    M10 = 10
    M12 = 12
    M15 = 15
    M20 = 20
    M30 = 30
    H1 = 60
    H2 = 120
    H3 = 180
    H4 = 240
    H6 = 360
    H8 = 480
    H12 = 720

    @property
    def seconds(self) -> int:
        return self.value * 60
