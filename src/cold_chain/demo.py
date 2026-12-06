"""Seeded generator for Synthetic Cold Chain Co. (fictional): five storage units, three lanes.

Everything is invented. The generator plants behaviour, never answers: one pharmacy fridge
loses capacity from a date, so its door-open spikes recover more slowly and its mean creeps
up; one freezer's defrost recovery slows; one lane's van runs warm on most summer trips; one
logger's clock runs fast and is set back at each download. Noise that should rarely fire is
planted too: compressor cycling, defrost cycles, door openings in working hours with quieter
weekends, restocking sessions, a stuck relay now and then, warm first readings when a box is
packed late, cold trailer nights, single dropped samples, a battery change, a frozen probe,
delayed shipments and the daylight saving change. The analysis finds what it finds.
"""

from __future__ import annotations

import bisect
import math
import random
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from cold_chain.analysis import analyze
from cold_chain.html_report import to_html
from cold_chain.loader import load_text
from cold_chain.policy import POLICY_TOML, parse_policy
from cold_chain.reports import findings_csv, to_json, to_text

SEED = 20260302
ORGANISATION = "Synthetic Cold Chain Co. (fictional)"
START = date(2026, 3, 2)  # a Monday, standard time
AS_OF = "2026-07-27T09:00-04:00"  # the export; every logger stops here (by its own clock)
DST_DAY = date(2026, 3, 8)
DST_UTC = datetime(2026, 3, 8, 7, 0, tzinfo=UTC)  # 02:00 local becomes 03:00

UNITS = (
    ("FR-1", "fridge", "Branch pharmacy 1 dispensary", "Vaccines and insulin", 2, 8, 120,
     "TL-2041"),
    ("FR-2", "fridge", "Branch pharmacy 2 dispensary", "Vaccines and biologics", 2, 8, 120,
     "TL-2042"),
    ("FZ-1", "freezer", "Central depot freezer room", "Frozen vaccines", -25, -15, 240,
     "TL-3051"),
    ("FZ-2", "freezer", "Central depot freezer room", "Frozen reagents", -25, -15, 240,
     "TL-3052"),
    ("WC-1", "cooler", "Central depot cold room", "Chilled stock and returns", 2, 8, 180,
     "TL-4061"),
    ("LN-1", "lane", "Central depot to Branch pharmacy 1", "Chilled medicines", 2, 8, 60, ""),
    ("LN-2", "lane", "Central depot to Branch pharmacy 2", "Chilled medicines", 2, 8, 60, ""),
    ("LN-3", "lane", "Partner warehouse to Central depot", "Chilled stock", 2, 8, 90, ""),
)
SHIP_LOGGERS = ("SL-01", "SL-02", "SL-03", "SL-04", "SL-05", "SL-06")
CALIBRATION = (
    ("TL-2041", "2025-11-10", 365), ("TL-2042", "2025-08-14", 365),
    ("TL-3051", "2026-01-20", 365), ("TL-3052", "2025-12-02", 365),
    ("TL-4061", "2025-06-30", 365),
    ("SL-01", "2026-02-02", 365), ("SL-02", "2026-02-02", 365), ("SL-03", "2026-02-03", 365),
    ("SL-04", "2026-01-12", 180), ("SL-05", "2026-02-03", 365), ("SL-06", "2026-02-04", 365),
)

# planted behaviour (the analysis is never told any of this)
WARM_UNIT, WARM_FROM = "FR-1", date(2026, 5, 11)
WARM_C_PER_DAY = 0.036  # at 60% load, up to 160% on afternoons
WARM_FADE_PER_DAY = 0.02  # door-open spikes on that unit fade 2% of their start more slowly a day
SLOW_UNIT, SLOW_FROM = "FZ-1", date(2026, 4, 20)
SLOW_PER_DAY = 0.035  # defrost recovery time constant grows 3.5% of its start a day
WARM_LANE, SUMMER = "LN-2", (date(2026, 6, 8), date(2026, 7, 19))
SUMMER_SHARE = 0.75
DRIFT_UNIT, DRIFT_MIN_PER_DAY = "FZ-2", 3.0
RESYNCS = (datetime(2026, 4, 14, 10, 0), datetime(2026, 6, 9, 10, 0))  # local downloads
FLATLINE = ("FR-2", datetime(2026, 6, 3, 10, 0), datetime(2026, 6, 3, 17, 30))
OUTAGE = ("WC-1", datetime(2026, 4, 22, 11, 10), datetime(2026, 4, 22, 16, 40))
SHIP_GAP = ("LN-3", 6)  # the sixth shipment on this lane loses 80 minutes of readings
DROP_SHARE = 0.003
DELAY_SHARE = 0.04
STORY_UNITS = (WARM_UNIT, SLOW_UNIT, WARM_LANE)
PLANTED_DQ = (("DQ001", 2), ("DQ002", 2), ("DQ003", 2))
STEP = 15  # storage loggers, minutes
SHIP_STEP = 10  # shipping loggers, minutes

UNIT_HEAD = "unit,kind,serves,product,low_c,high_c,budget_minutes,logger"
SHIP_HEAD = "shipment,lane,logger,departed,arrived"
CAL_HEAD = "logger,last_calibrated,interval_days"
EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


def offset_minutes(t: float) -> int:
    """UTC offset of the fictional site at UTC minute t (daylight time from DST_UTC)."""
    return -240 if t >= (DST_UTC - EPOCH).total_seconds() / 60 else -300


def utc_of(local: datetime) -> float:
    """UTC minutes for a naive local time on the site clock."""
    std = (local - datetime(1970, 1, 1)).total_seconds() / 60 + 300
    return std - 60 if std - 60 >= (DST_UTC - EPOCH).total_seconds() / 60 else std


def local_of(t: float) -> datetime:
    return datetime(1970, 1, 1) + timedelta(minutes=t + offset_minutes(t))


def iso(t: float) -> str:
    off = offset_minutes(t)
    lt = local_of(t)
    sign = "-" if off < 0 else "+"
    hh, mm = divmod(abs(off), 60)
    return lt.strftime("%Y-%m-%dT%H:%M") + f"{sign}{hh:02d}:{mm:02d}"


def fmt(v: float) -> str:
    s = f"{v:.1f}"
    return "0.0" if s == "-0.0" else s


T0 = utc_of(datetime(START.year, START.month, START.day))
T_END = (datetime.fromisoformat(AS_OF) - EPOCH).total_seconds() / 60


def _poisson(rng: random.Random, lam: float) -> int:
    k, p, limit = 0, 1.0, math.exp(-lam)
    while True:
        p *= rng.random()
        if p <= limit:
            return k
        k += 1


@dataclass
class Events:
    """Added temperature from events that start at t0 and fade: (t0, shape, args)."""
    starts: list[float] = field(default_factory=list)
    items: list[tuple[float, str, tuple[float, ...]]] = field(default_factory=list)

    def add(self, t0: float, shape: str, *args: float) -> None:
        self.items.append((t0, shape, args))

    def done(self) -> None:
        self.items.sort()
        self.starts = [x[0] for x in self.items]

    def at(self, t: float) -> float:
        lo = bisect.bisect_left(self.starts, t - 600)
        hi = bisect.bisect_right(self.starts, t)
        v = 0.0
        for t0, shape, a in self.items[lo:hi]:
            age = t - t0
            if shape == "door":  # magnitude, time constant
                v += a[0] * math.exp(-age / a[1])
            elif shape == "defrost":  # magnitude, heater minutes, time constant
                m, h, tau = a
                v += m * age / h if age < h else m * math.exp(-(age - h) / tau)
            elif shape == "dip":  # depth, hold minutes
                depth, hold = a
                if age < 20:
                    v -= depth * age / 20
                elif age < 20 + hold:
                    v -= depth
                elif age < 50 + hold:
                    v -= depth * (1 - (age - 20 - hold) / 30)
        return v


def _rates(kind: str, weekday: int, hour: int) -> float:
    """Door openings an hour on the site clock: working hours busy, weekends quieter."""
    if kind == "fridge":
        if weekday < 5:
            return 0.55 if 8 <= hour < 20 else 0.0
        if weekday == 5:
            return 0.4 if 9 <= hour < 17 else 0.0
        return 0.15 if 10 <= hour < 16 else 0.0
    if kind == "cooler":
        if weekday < 5:
            busy = 2.4 if weekday in (1, 4) else 1.6
            return busy if 6 <= hour < 18 else 0.0
        if weekday == 5:
            return 0.9 if 7 <= hour < 12 else 0.0
        return 0.0
    if weekday < 5:
        return 0.5 if 6 <= hour < 18 else 0.0
    return 0.2 if weekday == 5 and 7 <= hour < 12 else 0.0


SPEC = {  # setpoint, compressor swing, cycle minutes, door size, door fade minutes
    "fridge": (4.6, 1.0, 37, (1.2, 3.4), 7.0),
    "freezer": (-21.5, 1.4, 55, (0.8, 2.2), 6.0),
    "cooler": (4.4, 0.6, 30, (1.0, 2.9), 12.0),
}


def _days_since(t: float, d: date) -> float:
    return max(0.0, (t - utc_of(datetime(d.year, d.month, d.day))) / 1440)


def _storage_events(uid: str, kind: str, rng: random.Random) -> Events:
    ev = Events()
    _, _, _, (m_lo, m_hi), fade = SPEC[kind]
    day = START
    while utc_of(datetime(day.year, day.month, day.day)) < T_END:
        for hour in range(24):
            lam = _rates(kind, day.weekday(), hour)
            h0 = utc_of(datetime(day.year, day.month, day.day, hour))
            for _ in range(_poisson(rng, lam)):
                t0 = h0 + rng.uniform(0, 60)
                tau = fade * rng.uniform(0.7, 1.4)
                if uid == WARM_UNIT:
                    tau *= 1 + WARM_FADE_PER_DAY * _days_since(t0, WARM_FROM)
                ev.add(t0, "door", rng.uniform(m_lo, m_hi), tau)
        if kind == "fridge" and day.weekday() in (1, 3) and rng.random() < 0.8:
            t0 = utc_of(datetime(day.year, day.month, day.day, 10)) + rng.uniform(0, 50)
            tau = rng.uniform(10, 16) * (1 + WARM_FADE_PER_DAY * _days_since(t0, WARM_FROM)
                                         if uid == WARM_UNIT else 1)
            ev.add(t0, "door", rng.uniform(3.0, 4.6), tau)
        if kind == "freezer":
            for hour in (3, 11, 19):
                t0 = utc_of(datetime(day.year, day.month, day.day, hour)) + rng.uniform(-8, 8)
                slow = _days_since(t0, SLOW_FROM) if uid == SLOW_UNIT else 0.0
                tau = 12 * math.exp(rng.gauss(0, 0.2)) * (1 + SLOW_PER_DAY * slow)
                m = rng.uniform(6.0, 8.0) + 0.008 * slow
                ev.add(t0, "defrost", m, rng.uniform(18, 24), tau)
        dip_p = {"FR-2": 0.014, "WC-1": 0.006}.get(uid, 0.0)
        if rng.random() < dip_p:
            t0 = utc_of(datetime(day.year, day.month, day.day)) + rng.uniform(0, 1440)
            ev.add(t0, "dip", rng.uniform(3.2, 4.4), rng.uniform(20, 70))
        day += timedelta(days=1)
    ev.done()
    return ev


def _storage_rows(uid: str, kind: str, rng: random.Random) -> list[tuple[str, str]]:
    ev = _storage_events(uid, kind, rng)
    setp, swing, cycle, _, _ = SPEC[kind]
    rows: list[tuple[str, str]] = []
    phase, wander, day_key, period = rng.random(), 0.0, None, float(cycle)
    drift_rate = DRIFT_MIN_PER_DAY / 1440 if uid == DRIFT_UNIT else 0.0
    resync = [utc_of(r) for r in RESYNCS] if uid == DRIFT_UNIT else []
    clock = T0  # the logger's own clock
    real = T0
    flat_v = None
    while real <= T_END:
        if resync and real >= resync[0]:
            clock -= (clock - real)  # set to the true time; timestamps step back
            resync.pop(0)
        lt = local_of(real)
        if lt.date() != day_key:
            day_key = lt.date()
            wander = 0.85 * wander + rng.gauss(0, 0.08)
            period = cycle * rng.uniform(0.85, 1.2)
        frac = phase % 1.0
        saw = swing * (1 - 2 * frac / 0.35) if frac < 0.35 else \
            swing * (-1 + 2 * (frac - 0.35) / 0.65)
        v = setp + wander + saw + ev.at(real) + rng.gauss(0, 0.07)
        if uid == WARM_UNIT:
            d = _days_since(real, WARM_FROM)
            load = max(0.0, math.cos(2 * math.pi * (lt.hour + lt.minute / 60 - 15) / 24))
            v += (WARM_C_PER_DAY * d * (0.6 + load)
                  + 0.35 * math.sin(2 * math.pi * d / 19) * min(1.0, d / 10)
                  - saw * min(0.6, 0.008 * d))
        if FLATLINE[0] == uid:
            a, b = utc_of(FLATLINE[1]), utc_of(FLATLINE[2])
            if a <= real <= b:
                flat_v = flat_v if flat_v is not None else round(v, 1)
                v = flat_v
        skip = OUTAGE[0] == uid and utc_of(OUTAGE[1]) <= real <= utc_of(OUTAGE[2])
        if not skip and rng.random() >= DROP_SHARE:
            rows.append((iso(clock), fmt(v)))
        step = STEP * (1 - drift_rate)
        real += step
        clock += STEP
        phase += step / period
    return rows


def _plant_dq(loggers: dict[str, list[tuple[str, str]]]) -> None:
    serial = {u[0]: u[7] for u in UNITS}

    def find(uid: str, prefix: str) -> int:
        rows = loggers[serial[uid]]
        return next(i for i, r in enumerate(rows) if r[0] >= prefix)

    i = find("FR-2", "2026-04-07T13:00")
    loggers[serial["FR-2"]][i] = ("2026-04-07 25:00", loggers[serial["FR-2"]][i][1])
    i = find("FZ-1", "2026-05-19T14:15")
    loggers[serial["FZ-1"]][i] = ("2026-05-19T14:15", loggers[serial["FZ-1"]][i][1])
    i = find("WC-1", "2026-05-05T08:00")
    loggers[serial["WC-1"]][i] = (loggers[serial["WC-1"]][i][0], "-999.0")
    i = find("FR-1", "2026-03-24T16:30")
    loggers[serial["FR-1"]][i] = (loggers[serial["FR-1"]][i][0], "ERR")
    rows = loggers[serial["FZ-1"]]
    i = find("FZ-1", "2026-06-23T06:00")
    rows[i + 2:i + 2] = rows[i:i + 2]  # an export window read twice


def _ambient(t: float) -> float:
    lt = local_of(t)
    doy = lt.timetuple().tm_yday
    season = 17.5 - 10.5 * math.cos(2 * math.pi * (doy - 20) / 365)
    hour = lt.hour + lt.minute / 60
    return season + 6.0 * math.cos(2 * math.pi * (hour - 15) / 24)


LANES = {  # weekdays, depart hour, depart spread minutes, transit minutes, stops
    "LN-1": ((0, 3), 7.5, 30, 180, 1),
    "LN-2": ((1, 4), 9.0, 40, 510, 2),
    "LN-3": ((2, 5), 17.0, 30, 1560, 0),
}


@dataclass
class Trip:
    id: str
    lane: str
    logger: str
    dep: float
    arr: float
    warm: float
    leak: float
    packed: float
    stops: list[float]
    cool: float  # minutes for a freshly packed logger to settle to the box temperature
    lost: tuple[float, float] | None = None


def _trips(rng: random.Random) -> list[Trip]:
    plans = []
    day = START
    while day < date.fromisoformat(AS_OF[:10]):
        for lane, (days, hour, spread, transit, stops) in LANES.items():
            if day.weekday() not in days or rng.random() < 0.06:
                continue
            dep = utc_of(datetime(day.year, day.month, day.day)) + hour * 60 + \
                rng.uniform(-spread, spread)
            dep = round(dep / 5) * 5
            minutes = transit * math.exp(rng.gauss(0, 0.07))
            if rng.random() < DELAY_SHARE:
                minutes *= rng.uniform(1.6, 2.3)
            arr = round((dep + minutes) / 5) * 5
            if arr > T_END - 120:
                continue
            plans.append((dep, lane, arr, stops, day))
        day += timedelta(days=1)
    plans.sort()
    free = {s: T0 - 1 for s in SHIP_LOGGERS}
    count: dict[str, int] = {}
    trips = []
    for dep, lane, arr, stops, day in plans:
        serial = min((s for s in SHIP_LOGGERS if free[s] <= dep - 120),
                     key=lambda s: (free[s], s))  # the logger back on the shelf longest
        free[serial] = arr + 1440
        count[lane] = count.get(lane, 0) + 1
        sid = f"{lane}-{day.strftime('%m%d')}"
        warm, leak = 0.0, 0.03
        if lane == WARM_LANE and SUMMER[0] <= day <= SUMMER[1] and rng.random() < SUMMER_SHARE:
            warm, leak = rng.uniform(1.8, 3.2), 0.12
        elif lane == "LN-3" and day.month <= 4 and rng.random() < 0.18:
            leak = 0.16  # an unheated trailer on a cold night
        lost = None
        if (lane, count[lane]) == SHIP_GAP:
            a = dep + (arr - dep) * 0.4
            lost = (a, a + 80)
        packed = dep - rng.choice((5, 10, 20, 30, 40, 45))
        st = sorted(dep + (arr - dep) * rng.uniform(0.25, 0.85) for _ in range(stops))
        cool = rng.uniform(14, 22) if rng.random() < 0.12 else rng.uniform(5, 8)
        trips.append(Trip(sid, lane, serial, dep, arr, warm, leak, packed, st, cool, lost))
    return trips


def _ship_rows(trips: list[Trip], rng: random.Random) -> dict[str, list[tuple[str, str]]]:
    out: dict[str, list[tuple[str, str]]] = {s: [] for s in SHIP_LOGGERS}
    for tr in trips:
        start = tr.packed - rng.uniform(10, 30)
        stop = tr.arr + rng.uniform(15, 40)
        t = round(start)
        box = 4.6 + rng.gauss(0, 0.3)
        phase = rng.random()
        room = 18 + rng.uniform(-2, 3)
        while t <= stop:
            amb = _ambient(t)
            if t < tr.packed:
                v = room + rng.gauss(0, 0.2)
            elif t <= tr.arr:
                base = box + tr.leak * (amb - 20) + tr.warm
                saw = 0.7 * math.sin(2 * math.pi * phase)
                v = base + saw + (room - base) * math.exp(-(t - tr.packed) / tr.cool)
                for s in tr.stops:
                    if s <= t:
                        v += rng.uniform(1.5, 2.5) * math.exp(-(t - s) / 12)
            else:
                v = box + (room - box) * (1 - math.exp(-(t - tr.arr) / 45))
            v += rng.gauss(0, 0.08)
            phase += SHIP_STEP / 26
            lost = tr.lost and tr.lost[0] <= t <= tr.lost[1]
            if not lost:
                out[tr.logger].append((iso(t), fmt(v)))
            t += SHIP_STEP
    return out


@dataclass
class Demo:
    units: str
    shipments: str
    calibration: str
    policy: str
    loggers: dict[str, str]

    def texts(self) -> tuple[str, str, str, dict[str, str]]:
        return self.units, self.shipments, self.calibration, self.loggers


def demo_policy() -> str:
    return (POLICY_TOML
            .replace('organisation = "Your organisation"', f'organisation = "{ORGANISATION}"')
            .replace("synthetic = false                  # true only for generated data, "
                     "never for a real export",
                     "synthetic = true                   # generated demo data")
            .replace(f'# as_of = "{AS_OF}" # when the export was taken (default: the '
                     "latest reading)",
                     f'as_of = "{AS_OF}"   # when the export was taken'))


def generate(seed: int = SEED) -> Demo:
    loggers: dict[str, list[tuple[str, str]]] = {}
    for k, u in enumerate(UNITS):
        if u[1] == "lane":
            continue
        loggers[u[7]] = _storage_rows(u[0], u[1], random.Random(seed * 100 + k))
    _plant_dq(loggers)
    trips = _trips(random.Random(seed * 100 + 50))
    loggers.update(_ship_rows(trips, random.Random(seed * 100 + 51)))
    units = "\n".join([UNIT_HEAD, *(f"{u[0]},{u[1]},{u[2]},{u[3]},{u[4]},{u[5]},{u[6]},{u[7]}"
                                    for u in UNITS)]) + "\n"
    ships = "\n".join([SHIP_HEAD, *(f"{tr.id},{tr.lane},{tr.logger},{iso(tr.dep)},{iso(tr.arr)}"
                                    for tr in trips)]) + "\n"
    cal = "\n".join([CAL_HEAD, *(f"{a},{b},{c}" for a, b, c in CALIBRATION)]) + "\n"
    texts = {s: "timestamp,temp_c\n" + "".join(f"{a},{b}\n" for a, b in rows)
             for s, rows in sorted(loggers.items())}
    return Demo(units, ships, cal, demo_policy(), texts)


def write_demo(folder: str | Path, inputs_only: bool = False, seed: int = SEED) -> list[Path]:
    root = Path(folder)
    d = generate(seed)
    files = {"units.csv": d.units, "shipments.csv": d.shipments,
             "calibration.csv": d.calibration, "policy.toml": d.policy,
             **{f"loggers/{k}.csv": v for k, v in d.loggers.items()}}
    if not inputs_only:
        an = analyze(load_text(*d.texts()), parse_policy(d.policy))
        files.update({"out/report.html": to_html(an), "out/report.json": to_json(an),
                      "out/report.txt": to_text(an), "out/findings.csv": findings_csv(an)})
    written = []
    for name, text in files.items():
        p = root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8", newline="\n")
        written.append(p)
    return written
