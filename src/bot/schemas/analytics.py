"""Public, read-only analytics contracts."""

from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field


class ComparisonData(BaseModel):
    name: str
    first: float = Field(ge=0, le=100)
    second: float = Field(ge=0, le=100)
    wins: int = Field(ge=0)
    resolved: int = Field(gt=0)
    unresolved: int = Field(ge=0)


class ResearchData(BaseModel):
    symbol: str
    timeframe: str
    start: date
    end: date
    bars: int
    rules: list[ComparisonData]
    unreported_rules: list[str]


class ResearchResponse(BaseModel):
    data: ResearchData


class AttemptData(BaseModel):
    candle_utc: datetime
    symbol: str
    timeframe: str
    strategy: str
    status: str


class JournalData(BaseModel):
    source: Literal["ready", "missing", "unconfigured"]
    total: int = 0
    counts: dict[str, int] = Field(default_factory=dict)
    attempts: list[AttemptData] = Field(default_factory=list)


class JournalResponse(BaseModel):
    data: JournalData


class FillData(BaseModel):
    ticket: str
    order: str
    time: datetime
    side: Literal["Buy", "Sell"]
    phase: str
    strategy: str | None = None
    lots: Decimal = Field(gt=0)
    price: Decimal = Field(gt=0)
    profit: Decimal
    commission: Decimal
    swap: Decimal
    fee: Decimal


class FillStrategyData(BaseModel):
    rule: str
    orders: int
    fills: int
    net: Decimal


class FillsData(BaseModel):
    source: Literal["ready", "unconfigured"] = "ready"
    symbol: str
    days: int
    currency: str | None = None
    fills: list[FillData] = Field(default_factory=list)
    orders: int = 0
    strategies: list[FillStrategyData] = Field(default_factory=list)
    total_lots: Decimal = Decimal(0)
    net: Decimal = Decimal(0)


class FillsResponse(BaseModel):
    data: FillsData
