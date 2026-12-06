"""Plain detectors over one logger's readings: excursions, gaps, spikes, defrost cycles,
flatlines, clock steps and mean kinetic temperature. Times are UTC minutes, so a daylight
saving change is neither a gap nor an overlap."""

from __future__ import annotations

import math
import statistics
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from cold_chain.model import Reading

R_J_PER_MOL_K = 8.3144  # gas constant; with 83.144 kJ/mol the ratio delta H / R is 10,000 K
KELVIN = 273.15


@dataclass(frozen=True)
class Episode:
    """A run of readings. start is the first reading; end is when the run stops (the next
    reading, or the last reading plus its weight)."""
    start: float
    end: float
    first: Reading
    last: Reading
    peak: float
    degree_minutes: float
    readings: int
    runs: tuple[tuple[float, float], ...] = ()

    @property
    def minutes(self) -> float:
        """Minutes out of range: the runs added when an excursion rejoined, else end - start."""
        return math.fsum(e - s for s, e in self.runs) if self.runs else self.end - self.start

    @property
    def spans(self) -> list[tuple[float, float]]:
        return list(self.runs) if self.runs else [(self.start, self.end)]


@dataclass(frozen=True)
class Cycle:
    """A freezer defrost: from the last reading before the rise to the first reading back
    near the level before it."""
    start: float
    peak_t: float
    end: float
    base: float
    peak: float
    local: datetime
    recovered: bool

    @property
    def minutes(self) -> float:
        return self.end - self.start

    @property
    def recovery(self) -> float:
        return self.end - self.peak_t


def ordered(readings: Sequence[Reading]) -> tuple[list[Reading], list[tuple[Reading, float]]]:
    """Readings that move forward in time, in file order, and every reading that does not
    (with how many minutes it is behind the latest kept reading). The second list is what
    the clock drift rule reports; the other rules read only the first."""
    kept: list[Reading] = []
    back: list[tuple[Reading, float]] = []
    for r in readings:
        if kept and r.t <= kept[-1].t:
            back.append((r, kept[-1].t - r.t))
        else:
            kept.append(r)
    return kept, back


def clock_steps(readings: Sequence[Reading]) -> list[tuple[Reading, float]]:
    """Each place where the file steps back in time: the reading and the step in minutes."""
    out = []
    for a, b in zip(readings, readings[1:], strict=False):
        if b.t <= a.t:
            out.append((b, a.t - b.t))
    return out


def interval(points: Sequence[Reading], default: float = 15.0) -> float:
    """The logging interval: the median time between readings."""
    d = [b.t - a.t for a, b in zip(points, points[1:], strict=False) if b.t > a.t]
    return float(statistics.median(d)) if d else default


def weights(points: Sequence[Reading], nominal: float, gap: float,
            stop: float | None = None) -> list[float]:
    """Minutes each reading stands for: until the next reading, or one logging interval when
    the next is a gap away or there is none. stop caps the last weight (an arrival time)."""
    w = []
    for i, p in enumerate(points):
        nxt = points[i + 1].t - p.t if i + 1 < len(points) else None
        v = nxt if nxt is not None and nxt <= gap else nominal
        if stop is not None:
            v = max(0.0, min(v, stop - p.t))
        w.append(v)
    return w


def runs(points: Sequence[Reading], w: Sequence[float], mark: Callable[[Reading], bool],
         gap: float) -> list[tuple[int, int]]:
    """Index ranges [i, j] of consecutive marked readings, broken by a gap."""
    out, i, n = [], 0, len(points)
    while i < n:
        if not mark(points[i]):
            i += 1
            continue
        j = i
        while j + 1 < n and mark(points[j + 1]) and points[j + 1].t - points[j].t <= gap:
            j += 1
        out.append((i, j))
        i = j + 1
    return out


def excursions(points: Sequence[Reading], w: Sequence[float], low: float, high: float,
               side: str, gap: float, min_minutes: float = 0.0,
               rejoin: float = 0.0) -> list[Episode]:
    """Runs above high (side "high") or below low (side "low"); a reading exactly at a limit
    is in range. Runs back in range for less than `rejoin` minutes, with no gap in logging
    between, are one excursion: its minutes are the time out of range, its start and end the
    first and last run's. It is reported when one of its runs lasts min_minutes, so short
    blips close together never add up to an excursion on their own."""
    if side == "high":
        def mark(p: Reading) -> bool:
            return p.temp > high
    else:
        def mark(p: Reading) -> bool:
            return p.temp < low
    groups: list[list[tuple[int, int]]] = []
    for i, j in runs(points, w, mark, gap):
        if groups:
            pi, pj = groups[-1][-1]
            back = points[i].t - (points[pj].t + w[pj])
            if back < rejoin and all(points[k + 1].t - points[k].t <= gap
                                     for k in range(pj, i)):
                groups[-1].append((i, j))
                continue
        groups.append([(i, j)])
    out = []
    for g in groups:
        spans = tuple((points[i].t, points[j].t + w[j]) for i, j in g)
        if max(e - s for s, e in spans) < min_minutes:
            continue
        idx = [k for i, j in g for k in range(i, j + 1)]
        seg = [points[k] for k in idx]
        if side == "high":
            peak = max(p.temp for p in seg)
            dm = math.fsum((points[k].temp - high) * w[k] for k in idx)
        else:
            peak = min(p.temp for p in seg)
            dm = math.fsum((low - points[k].temp) * w[k] for k in idx)
        out.append(Episode(spans[0][0], spans[-1][1], seg[0], seg[-1], peak, dm, len(seg),
                           spans if len(spans) > 1 else ()))
    return out


def out_of_range(points: Sequence[Reading], w: Sequence[float], low: float,
                 high: float) -> list[tuple[Reading, float]]:
    """Every reading outside the range with the minutes it stands for."""
    return [(p, w[i]) for i, p in enumerate(points) if p.temp > high or p.temp < low]


def by_day(items: Sequence[tuple[Reading, float]]) -> dict[date, float]:
    out: dict[date, float] = {}
    for p, m in items:
        d = p.local.date()
        out[d] = out.get(d, 0.0) + m
    return out


def gaps(points: Sequence[Reading], gap: float) -> list[tuple[Reading, Reading, float]]:
    """Pairs of neighbouring readings more than gap minutes apart."""
    return [(a, b, b.t - a.t) for a, b in zip(points, points[1:], strict=False)
            if b.t - a.t > gap]


def flatlines(points: Sequence[Reading], min_minutes: float, gap: float) -> list[Episode]:
    """Runs of identical readings spanning at least min_minutes (first to last reading)."""
    out, i, n = [], 0, len(points)
    while i < n:
        j = i
        while (j + 1 < n and abs(points[j + 1].temp - points[i].temp) < 1e-9
               and points[j + 1].t - points[j].t <= gap):
            j += 1
        if j > i and points[j].t - points[i].t >= min_minutes:
            out.append(Episode(points[i].t, points[j].t, points[i], points[j], points[i].temp,
                               0.0, j - i + 1))
        i = j + 1
    return out


def defrost_cycles(points: Sequence[Reading], rise: float, recover: float, gap: float,
                   window: float = 120.0, longest: float = 480.0) -> list[Cycle]:
    """Defrost cycles: a reading at least `rise` above the median of the readings in the
    `window` minutes before it starts one; the first reading back within `recover` of that
    median ends it. A cycle that does not recover within `longest` minutes, or runs into a
    gap, ends at its last reading and is marked not recovered."""
    out: list[Cycle] = []
    n, i, lo = len(points), 1, 0
    while i < n:
        p = points[i]
        while points[lo].t < p.t - window:
            lo += 1
        before = [q.temp for q in points[lo:i]]
        if len(before) < 4 or p.t - points[i - 1].t > gap:
            i += 1
            continue
        base = statistics.median(before)
        if p.temp - base < rise:
            i += 1
            continue
        start = points[i - 1].t
        k, peak_i, end_i, ok = i, i, i, False
        while k < n and points[k].t - start <= longest:
            if k > i and points[k].t - points[k - 1].t > gap:
                break
            if points[k].temp > points[peak_i].temp:
                peak_i = k
            end_i = k
            if k > i and points[k].temp <= base + recover:
                ok = True
                break
            k += 1
        out.append(Cycle(start, points[peak_i].t, points[end_i].t, base, points[peak_i].temp,
                         points[i - 1].local, ok))
        i = end_i + 1
    return out


def spikes(points: Sequence[Reading], rise: float, recover_minutes: float, gap: float,
           skip: Sequence[tuple[float, float]] = ()) -> list[tuple[Reading, float, float]]:
    """Door-open spikes: a rise of at least `rise` from one reading to the next, back within
    half of that rise of the level before inside `recover_minutes`. Returns the reading
    before the rise with the spike's start and end. Times inside `skip` are left out."""
    out = []
    n, i = len(points), 1
    while i < n:
        a, b = points[i - 1], points[i]
        if (b.t - a.t > gap or b.temp - a.temp < rise
                or any(s <= b.t <= e for s, e in skip)):
            i += 1
            continue
        found, k = None, i + 1
        while k < n and points[k].t - b.t <= recover_minutes:
            if points[k].temp <= a.temp + rise / 2:
                found = k
                break
            k += 1
        if found is None:
            i += 1
            continue
        out.append((a, a.t, points[found].t))
        i = found + 1
    return out


def mkt(temps: Sequence[float], ea_kj_mol: float = 83.144) -> float:
    """Mean kinetic temperature in deg C, every reading weighted equally:
    MKT = (dH/R) / -ln(mean(exp(-dH / (R * T)))) with T in kelvin."""
    if not temps:
        raise ValueError("mkt needs at least one reading")
    h = ea_kj_mol * 1000 / R_J_PER_MOL_K
    s = math.fsum(math.exp(-h / (t + KELVIN)) for t in temps) / len(temps)
    return h / -math.log(s) - KELVIN


def merged(spans: Sequence[tuple[float, float]]) -> list[tuple[float, float]]:
    out: list[tuple[float, float]] = []
    for s, e in sorted(x for x in spans if x[1] > x[0]):
        if out and s <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], e))
        else:
            out.append((s, e))
    return out


def union(spans: Sequence[tuple[float, float]]) -> float:
    """Minutes covered by the spans, overlaps counted once."""
    return math.fsum(e - s for s, e in merged(spans))


def at(t: float, like: datetime) -> datetime:
    """UTC minutes as a datetime in the same UTC offset as `like`."""
    tz = like.tzinfo or UTC
    return datetime.fromtimestamp(t * 60, tz=UTC).astimezone(tz)


def week_of(d: date) -> date:
    return d - timedelta(days=d.weekday())


def stamp(dt: datetime | None) -> str:
    """2026-05-12 14:15 -04:00, the local time with its offset."""
    if dt is None:
        return "-"
    off = dt.strftime("%z")
    return dt.strftime("%Y-%m-%d %H:%M") + (f" {off[:3]}:{off[3:]}" if off else "")
