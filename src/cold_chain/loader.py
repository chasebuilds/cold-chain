"""Read a folder: units.csv, shipments.csv, calibration.csv and loggers/<serial>.csv.

Reference files must be right: any error stops the run with its file and line. A logger row
with an error is left out and listed under DQ001 to DQ003, so one bad row never stops a
review.
"""

from __future__ import annotations

import csv
import io
import math
from datetime import date, datetime
from pathlib import Path

from cold_chain.model import (
    CALIBRATION_COLUMNS,
    KINDS,
    LOGGER_COLUMNS,
    SHIPMENT_COLUMNS,
    TEMP_MAX_C,
    TEMP_MIN_C,
    UNIT_COLUMNS,
    Calibration,
    Inputs,
    Issue,
    LoggerFile,
    Reading,
    Shipment,
    Unit,
)

FILES = ("units.csv", "shipments.csv", "calibration.csv")


class InputError(ValueError):
    pass


def _rows(name: str, text: str, columns: tuple[str, ...]) -> list[tuple[int, dict[str, str]]]:
    reader = csv.reader(io.StringIO(text.lstrip("﻿")))
    try:
        head = next(reader)
    except StopIteration:
        raise InputError(f"{name}: empty file") from None
    head = [h.strip().lower() for h in head]
    if tuple(head) != columns:
        raise InputError(f"{name} line 1: expected columns {', '.join(columns)}")
    out = []
    for n, row in enumerate(reader, 2):
        if not row or all(not c.strip() for c in row):
            continue
        if len(row) != len(columns):
            raise InputError(f"{name} line {n}: expected {len(columns)} values, got {len(row)}")
        out.append((n, {k: v.strip() for k, v in zip(columns, row, strict=True)}))
    return out


def _float(name: str, n: int, key: str, v: str) -> float:
    try:
        x = float(v)
    except ValueError:
        raise InputError(f"{name} line {n}: {key} is not a number: {v!r}") from None
    if not math.isfinite(x):
        raise InputError(f"{name} line {n}: {key} is not a number: {v!r}")
    return x


def parse_time(v: str) -> datetime | None:
    """An ISO 8601 date and time with its UTC offset, or None."""
    try:
        dt = datetime.fromisoformat(v)
    except ValueError:
        return None
    return dt if dt.tzinfo is not None else None


def parse_units(text: str) -> dict[str, Unit]:
    out: dict[str, Unit] = {}
    for n, r in _rows("units.csv", text, UNIT_COLUMNS):
        uid = r["unit"]
        if not uid or any(c in uid for c in "/\\<>&\"'"):
            raise InputError(f"units.csv line {n}: unit id missing or has a reserved character")
        if uid in out:
            raise InputError(f"units.csv line {n}: unit {uid} listed twice")
        kind = r["kind"].lower()
        if kind not in KINDS:
            raise InputError(f"units.csv line {n}: kind must be one of {', '.join(KINDS)}")
        low = _float("units.csv", n, "low_c", r["low_c"])
        high = _float("units.csv", n, "high_c", r["high_c"])
        if low >= high:
            raise InputError(f"units.csv line {n}: low_c must be below high_c")
        if not (TEMP_MIN_C <= low and high <= TEMP_MAX_C):
            raise InputError(f"units.csv line {n}: range outside {TEMP_MIN_C} to {TEMP_MAX_C} C")
        budget = None
        if r["budget_minutes"]:
            budget = _float("units.csv", n, "budget_minutes", r["budget_minutes"])
            if budget < 0:
                raise InputError(f"units.csv line {n}: budget_minutes below zero")
        logger = r["logger"]
        if kind == "lane" and logger:
            raise InputError(f"units.csv line {n}: a lane has no fixed logger; name it per "
                             "shipment in shipments.csv")
        if kind != "lane" and not logger:
            raise InputError(f"units.csv line {n}: a storage unit needs its logger serial")
        out[uid] = Unit(uid, kind, r["serves"], r["product"], low, high, budget, logger)
    if not out:
        raise InputError("units.csv: no units")
    loggers = [u.logger for u in out.values() if u.logger]
    dup = next((x for x in loggers if loggers.count(x) > 1), None)
    if dup:
        raise InputError(f"units.csv: logger {dup} is fixed to two units")
    return out


def parse_shipments(text: str, units: dict[str, Unit]) -> list[Shipment]:
    out: list[Shipment] = []
    seen: set[str] = set()
    for n, r in _rows("shipments.csv", text, SHIPMENT_COLUMNS):
        sid = r["shipment"]
        if not sid or sid in seen:
            raise InputError(f"shipments.csv line {n}: shipment id missing or listed twice")
        seen.add(sid)
        lane = units.get(r["lane"])
        if lane is None or not lane.is_lane:
            raise InputError(f"shipments.csv line {n}: {r['lane']!r} is not a lane in units.csv")
        if not r["logger"]:
            raise InputError(f"shipments.csv line {n}: logger serial missing")
        dep, arr = parse_time(r["departed"]), parse_time(r["arrived"])
        if dep is None or arr is None:
            raise InputError(f"shipments.csv line {n}: departed and arrived need ISO 8601 with "
                             "a UTC offset")
        if arr <= dep:
            raise InputError(f"shipments.csv line {n}: arrived is not after departed")
        out.append(Shipment(sid, r["lane"], r["logger"], dep, arr))
    fixed = {u.logger for u in units.values() if u.logger}
    clash = next((s for s in out if s.logger in fixed), None)
    if clash:
        raise InputError(f"shipments.csv: logger {clash.logger} is fixed to a storage unit")
    by_logger: dict[str, list[Shipment]] = {}
    for s in out:
        by_logger.setdefault(s.logger, []).append(s)
    for serial, ss in by_logger.items():
        ss = sorted(ss, key=lambda s: s.departed)
        for a, b in zip(ss, ss[1:], strict=False):
            if b.departed < a.arrived:
                raise InputError(f"shipments.csv: logger {serial} is on {a.id} and {b.id} at "
                                 "the same time")
    return out


def parse_calibration(text: str) -> dict[str, Calibration]:
    out: dict[str, Calibration] = {}
    for n, r in _rows("calibration.csv", text, CALIBRATION_COLUMNS):
        serial = r["logger"]
        if not serial or serial in out:
            raise InputError(f"calibration.csv line {n}: logger missing or listed twice")
        try:
            last = date.fromisoformat(r["last_calibrated"])
        except ValueError:
            raise InputError(f"calibration.csv line {n}: last_calibrated is not a date") from None
        days = _float("calibration.csv", n, "interval_days", r["interval_days"])
        if days <= 0 or days != int(days):
            raise InputError(f"calibration.csv line {n}: interval_days must be a whole number "
                             "above zero")
        out[serial] = Calibration(serial, last, int(days))
    return out


def parse_logger(serial: str, text: str, issues: list[Issue]) -> LoggerFile:
    """Readings in file order. Errors become issues; an exact duplicate row is left out."""
    name = f"loggers/{serial}.csv"
    lf = LoggerFile(serial)
    reader = csv.reader(io.StringIO(text.lstrip("﻿")))
    head = next(reader, None)
    if head is None or tuple(h.strip().lower() for h in head) != LOGGER_COLUMNS:
        raise InputError(f"{name} line 1: expected columns {', '.join(LOGGER_COLUMNS)}")
    seen: dict[float, float] = {}
    for n, row in enumerate(reader, 2):
        if not row or all(not c.strip() for c in row):
            continue
        lf.rows += 1
        if len(row) != 2:
            issues.append(Issue(name, n, "DQ002", serial, f"expected 2 values, got {len(row)}"))
            continue
        ts, raw = row[0].strip(), row[1].strip()
        dt = parse_time(ts)
        if dt is None:
            issues.append(Issue(name, n, "DQ001", serial,
                                f"timestamp {ts!r} is not ISO 8601 with a UTC offset"))
            continue
        try:
            v = float(raw)
        except ValueError:
            v = math.nan
        if not math.isfinite(v) or not TEMP_MIN_C <= v <= TEMP_MAX_C:
            issues.append(Issue(name, n, "DQ002", serial,
                                f"temperature {raw!r} is not a reading between "
                                f"{TEMP_MIN_C:.0f} and {TEMP_MAX_C:.0f} C"))
            continue
        t = dt.timestamp() / 60
        if seen.get(t) == v:
            issues.append(Issue(name, n, "DQ003", serial,
                                f"duplicate row {ts}, {raw} (left out)"))
            continue
        seen.setdefault(t, v)
        lf.readings.append(Reading(t, dt, v, n))
    return lf


def load_text(units: str, shipments: str, calibration: str,
              loggers: dict[str, str]) -> Inputs:
    u = parse_units(units)
    s = parse_shipments(shipments, u)
    c = parse_calibration(calibration)
    issues: list[Issue] = []
    files = {serial: parse_logger(serial, text, issues) for serial, text in sorted(loggers.items())}
    needed = {x.logger for x in u.values() if x.logger} | {x.logger for x in s}
    missing = sorted(needed - set(files))
    if missing:
        raise InputError(f"loggers/{missing[0]}.csv: file not found for a logger in use")
    return Inputs(u, s, c, files, issues)


def load(folder: str | Path) -> Inputs:
    root = Path(folder)
    if not root.is_dir():
        raise InputError(f"folder not found: {root}")
    texts = []
    for name in FILES:
        p = root / name
        if not p.is_file():
            raise InputError(f"{name}: file not found in {root}")
        texts.append(p.read_text(encoding="utf-8"))
    ldir = root / "loggers"
    if not ldir.is_dir():
        raise InputError(f"loggers: folder not found in {root}")
    loggers = {p.stem: p.read_text(encoding="utf-8") for p in sorted(ldir.glob("*.csv"))}
    return load_text(*texts, loggers)
