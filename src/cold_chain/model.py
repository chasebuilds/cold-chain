"""Input records: storage units and lanes, shipments, calibration and logger readings."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime

UNIT_COLUMNS = ("unit", "kind", "serves", "product", "low_c", "high_c", "budget_minutes",
                "logger")
SHIPMENT_COLUMNS = ("shipment", "lane", "logger", "departed", "arrived")
CALIBRATION_COLUMNS = ("logger", "last_calibrated", "interval_days")
LOGGER_COLUMNS = ("timestamp", "temp_c")
STORAGE_KINDS = ("fridge", "freezer", "cooler")
KINDS = (*STORAGE_KINDS, "lane")
KIND_NAMES = {"fridge": "fridge", "freezer": "freezer", "cooler": "walk-in cooler",
              "lane": "shipping lane"}
TEMP_MIN_C, TEMP_MAX_C = -90.0, 60.0


@dataclass(frozen=True)
class Unit:
    """A storage unit with a fixed logger, or a shipping lane whose shipments carry loggers."""
    id: str
    kind: str
    serves: str
    product: str
    low: float
    high: float
    budget: float | None  # allowed minutes out of range per month (storage) or per shipment
    logger: str  # blank for a lane

    @property
    def is_lane(self) -> bool:
        return self.kind == "lane"


@dataclass(frozen=True)
class Shipment:
    id: str
    lane: str
    logger: str
    departed: datetime
    arrived: datetime

    @property
    def transit_minutes(self) -> float:
        return (self.arrived - self.departed).total_seconds() / 60


@dataclass(frozen=True)
class Calibration:
    logger: str
    last: date
    interval_days: int

    @property
    def due(self) -> date:
        from datetime import timedelta

        return self.last + timedelta(days=self.interval_days)


@dataclass(frozen=True)
class Reading:
    """One logger row. t is UTC minutes since the epoch; local keeps the row's own offset."""
    t: float
    local: datetime
    temp: float
    line: int


@dataclass(frozen=True)
class Issue:
    file: str
    line: int
    rule: str
    logger: str
    text: str
    severity: str = "error"


@dataclass
class LoggerFile:
    serial: str
    rows: int = 0
    readings: list[Reading] = field(default_factory=list)  # file order, errors left out


@dataclass
class Inputs:
    units: dict[str, Unit]
    shipments: list[Shipment]
    calibration: dict[str, Calibration]
    loggers: dict[str, LoggerFile]
    issues: list[Issue] = field(default_factory=list)

    @property
    def storage(self) -> list[Unit]:
        return [u for u in self.units.values() if not u.is_lane]

    @property
    def lanes(self) -> list[Unit]:
        return [u for u in self.units.values() if u.is_lane]
