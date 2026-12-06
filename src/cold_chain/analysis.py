"""Run every rule over the inputs, then total without double counting.

Each finding keeps the UTC spans it covers. The headline adds a subject's spans once (a
storage unit, or a shipment), so an excursion that is also part of a month over budget, a
slow defrost or a door-open spike is not counted twice; the overlap is reported on its own.
"""

from __future__ import annotations

import math
import statistics
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

from cold_chain import detect
from cold_chain.detect import at, stamp, union, week_of
from cold_chain.model import KIND_NAMES, Inputs, Reading, Shipment, Unit
from cold_chain.policy import Policy
from cold_chain.rules import RULES
from cold_chain.story import find_stories
from cold_chain.values import duration as duration_text
from cold_chain.values import num, plural

SPAN_RULES = ("CC001", "CC002", "CC003", "CC005", "CC006", "CC007", "CC009", "CC010")


@dataclass
class Finding:
    rule: str
    unit: str
    subject: str
    logger: str
    start: datetime | None
    end: datetime | None
    minutes: float
    peak: float | None
    degree_minutes: float
    count: int
    text: str
    spans: list[tuple[float, float]] = field(default_factory=list)
    days: dict[str, float] = field(default_factory=dict)
    shipment: str = ""
    period: str = ""

    @property
    def title(self) -> str:
        return RULES[self.rule].title

    @property
    def area(self) -> str:
        return RULES[self.rule].area

    @property
    def next_step(self) -> str:
        return RULES[self.rule].next_step

    @property
    def causes(self) -> tuple[str, ...]:
        return RULES[self.rule].causes

    @property
    def flagged(self) -> float:
        return union(self.spans)


@dataclass
class Analysis:
    inputs: Inputs
    policy: Policy
    findings: list[Finding]
    units: list[dict[str, Any]]
    shipments: list[dict[str, Any]]
    lanes: list[dict[str, Any]]
    months: list[dict[str, Any]]
    heat: dict[str, dict[date, float]]
    daily: dict[str, dict[date, tuple[float, float, float]]]
    weekly: dict[str, list[dict[str, Any]]]
    cycles: dict[str, list[tuple[date, float, float]]]
    stories: list[dict[str, Any]]
    overlaps: list[dict[str, Any]]
    totals: dict[str, Any]

    @property
    def issues(self) -> list[Any]:
        return self.inputs.issues


def _days(items: list[tuple[Reading, float]]) -> dict[str, float]:
    return {d.isoformat(): m for d, m in sorted(detect.by_day(items).items())}


def _span_days(points: list[Reading], w: list[float], s: float, e: float) -> dict[str, float]:
    return _days([(p, w[i]) for i, p in enumerate(points) if s <= p.t < e])


def _spans_days(points: list[Reading], w: list[float], spans: list[tuple[float, float]]
                ) -> dict[str, float]:
    return _days([(p, w[i]) for i, p in enumerate(points)
                  if any(s <= p.t < e for s, e in spans)])


def _month(d: date) -> str:
    return f"{d.year}-{d.month:02d}"


def _excursion_text(side: str, limit: float, ep: detect.Episode, end: datetime) -> str:
    word = "Above" if side == "high" else "Below"
    text = (f"{word} {num(limit)} C from {stamp(ep.first.local)} to {stamp(end)}: "
            f"{duration_text(ep.minutes)} out of range, peak {num(ep.peak)} C, "
            f"{num(ep.degree_minutes, 0)} degree-minutes over {plural(ep.readings, 'reading')}")
    if ep.runs:
        back = max(b[0] - a[1] for a, b in zip(ep.runs, ep.runs[1:], strict=False))
        text += (f"; one excursion in {len(ep.runs)} runs, back in range for at most "
                 f"{duration_text(back)} between them")
    return text


def _storage(u: Unit, pts: list[Reading], pol: Policy, out: list[Finding],
             weekly_rows: list[dict[str, Any]], cycles_out: list[detect.Cycle]
             ) -> dict[str, Any]:
    gap = pol.gap_minutes
    nominal = detect.interval(pts)
    w = detect.weights(pts, nominal, gap)
    lg = u.logger
    for a, b, m in detect.gaps(pts, gap):
        out.append(Finding("CC009", u.id, u.id, lg, a.local, b.local, m, None, 0.0, 1,
                           f"No reading from {stamp(a.local)} to {stamp(b.local)} "
                           f"({duration_text(m)}) on logger {lg}",
                           [(a.t, b.t)], {a.local.date().isoformat(): m}))
    eps: dict[str, list[detect.Episode]] = {}
    for side, rule, limit in (("high", "CC001", u.high), ("low", "CC002", u.low)):
        eps[side] = detect.excursions(pts, w, u.low, u.high, side, gap,
                                      pol.excursion_min_minutes, pol.excursion_rejoin_minutes)
        for ep in eps[side]:
            end = at(ep.end, ep.last.local)
            out.append(Finding(rule, u.id, u.id, lg, ep.first.local, end, ep.minutes, ep.peak,
                               ep.degree_minutes, 1, _excursion_text(side, limit, ep, end),
                               ep.spans, _spans_days(pts, w, ep.spans)))
    oor = detect.out_of_range(pts, w, u.low, u.high)
    months: dict[str, list[Reading]] = {}
    for p in pts:
        months.setdefault(_month(p.local.date()), []).append(p)
    month_rows = []
    for m, mp in sorted(months.items()):
        items = [(p, x) for p, x in oor if _month(p.local.date()) == m]
        total = math.fsum(x for _, x in items)
        value = detect.mkt([p.temp for p in mp], pol.activation_energy_kj_mol)
        month_rows.append({"unit": u.id, "month": m, "readings": len(mp), "mkt": value,
                           "mean": statistics.fmean(p.temp for p in mp),
                           "max": max(p.temp for p in mp), "min": min(p.temp for p in mp),
                           "out_minutes": total, "budget": u.budget,
                           "above": value > u.high - pol.mkt_margin_c})
        if u.budget is not None and total > u.budget:
            long_ = sum(1 for side in eps for e in eps[side] if _month(e.first.local.date()) == m)
            spans = [(p.t, p.t + x) for p, x in items]
            out.append(Finding(
                "CC003", u.id, u.id, lg, items[0][0].local, at(spans[-1][1], items[-1][0].local),
                total, None, 0.0, 1,
                f"{m}: {duration_text(total)} out of range in total against a budget of "
                f"{duration_text(u.budget)} a month, over "
                f"{plural(_runs_in(pts, w, u, gap, m), 'separate time')} out of range, "
                f"reported as {plural(long_, 'excursion')}",
                spans, _days(items), period=m))
        if month_rows[-1]["above"]:
            out.append(Finding(
                "CC004", u.id, u.id, lg, mp[0].local, mp[-1].local, 0.0, max(p.temp for p in mp),
                0.0, 1,
                f"{m}: mean kinetic temperature {num(value, 2)} C from "
                f"{plural(len(mp), 'reading')}, above the {num(u.high)} C top of range "
                f"(activation energy {num(pol.activation_energy_kj_mol, 3)} kJ/mol); mean "
                f"{num(month_rows[-1]['mean'], 2)} C", period=m))
    # door-open spikes, leaving freezer defrost cycles out
    cycles = (detect.defrost_cycles(pts, pol.defrost_rise_c, pol.defrost_recover_c, gap)
              if u.kind == "freezer" else [])
    cycles_out.extend(cycles)
    sp = detect.spikes(pts, pol.spike_rise_c, pol.spike_recover_minutes, gap,
                       [(c.start, c.end) for c in cycles])
    per_day: dict[date, list[tuple[Reading, float, float]]] = {}
    for s in sp:
        per_day.setdefault(s[0].local.date(), []).append(s)
    busy = {d: v for d, v in per_day.items() if len(v) >= pol.spikes_per_day}
    weeks: dict[date, list[date]] = {}
    for d in sorted(busy):
        weeks.setdefault(week_of(d), []).append(d)
    for wk, ds in sorted(weeks.items()):
        if len(ds) < pol.spike_days_per_week:
            continue
        ss = [s for d in ds for s in busy[d]]
        top = max(ds, key=lambda d: (len(busy[d]), d))
        spans = [(s[1], s[2]) for s in ss]
        out.append(Finding(
            "CC005", u.id, u.id, lg, ss[0][0].local, at(ss[-1][2], ss[-1][0].local),
            union(spans), None, 0.0, len(ss),
            f"Week of {wk}: {plural(len(ds), 'day')} with {pol.spikes_per_day} or more "
            f"door-open spikes ({len(ss)} spikes on those days, up to {len(busy[top])} on "
            f"{top})", spans, _days([(s[0], s[2] - s[1]) for s in ss]), period=f"week of {wk}"))
    # defrost cycles that run long or recover slowly
    if cycles:
        flagged = [c for c in cycles if c.minutes > pol.defrost_max_minutes
                   or c.recovery > pol.defrost_recovery_minutes or not c.recovered]
        cw: dict[date, list[detect.Cycle]] = {}
        for c in cycles:
            cw.setdefault(week_of(c.local.date()), []).append(c)
        fw: dict[date, list[detect.Cycle]] = {}
        for c in flagged:
            fw.setdefault(week_of(c.local.date()), []).append(c)
        for wk, cs in sorted(fw.items()):
            if len(cs) < pol.defrost_slow_per_week:
                continue
            spans = [(c.start, c.end) for c in cs]
            allc = cw[wk]
            out.append(Finding(
                "CC006", u.id, u.id, lg, cs[0].local, at(cs[-1].end, cs[-1].local),
                union(spans), max(c.peak for c in cs), 0.0, len(cs),
                f"Week of {wk}: {len(cs)} of {len(allc)} defrost cycles ran longer than "
                f"{num(pol.defrost_max_minutes, 0)} min or took more than "
                f"{num(pol.defrost_recovery_minutes, 0)} min from the peak to recover; median "
                f"cycle {num(statistics.median(c.minutes for c in allc), 0)} min, median "
                f"recovery {num(statistics.median(c.recovery for c in allc), 0)} min, highest "
                f"peak {num(max(c.peak for c in cs))} C",
                spans, _days([(_reading_at(pts, c), c.minutes) for c in cs]),
                period=f"week of {wk}"))
    for ep in detect.flatlines(pts, pol.flatline_minutes, gap):
        out.append(Finding(
            "CC007", u.id, u.id, lg, ep.first.local, ep.last.local, ep.minutes, ep.peak, 0.0, 1,
            f"Logger {lg} read {num(ep.peak)} C without change from {stamp(ep.first.local)} to "
            f"{stamp(ep.last.local)} ({duration_text(ep.minutes)}, "
            f"{plural(ep.readings, 'reading')})", [(ep.start, ep.end)],
            _span_days(pts, w, ep.start, ep.end)))
    # weekly figures for the story finder and the charts
    wk_rows: dict[date, dict[str, Any]] = {}
    for p in pts:
        r = wk_rows.setdefault(week_of(p.local.date()), {"temps": [], "excursions": [],
                                                         "out_minutes": 0.0})
        r["temps"].append(p.temp)
    for p, x in oor:
        wk_rows[week_of(p.local.date())]["out_minutes"] += x
    for ep in eps["high"]:
        wk_rows[week_of(ep.first.local.date())]["excursions"].append(ep.minutes)
    for wk, r in sorted(wk_rows.items()):
        weekly_rows.append({"week": wk, "mean": statistics.fmean(r["temps"]),
                            "readings": len(r["temps"]), "excursions": r["excursions"],
                            "out_minutes": r["out_minutes"]})
    temps = [p.temp for p in pts]
    expected = int(round((pts[-1].t - pts[0].t) / nominal)) + 1 if pts else 0
    return {"unit": u.id, "kind": u.kind, "kind_name": KIND_NAMES[u.kind], "serves": u.serves,
            "product": u.product, "low": u.low, "high": u.high, "budget": u.budget,
            "logger": lg, "interval": nominal, "readings": len(pts), "expected": expected,
            "missing": max(expected - len(pts), 0),
            "min": min(temps) if temps else None, "max": max(temps) if temps else None,
            "mean": statistics.fmean(temps) if temps else None,
            "mkt": detect.mkt(temps, pol.activation_energy_kj_mol) if temps else None,
            "out_minutes": math.fsum(x for _, x in oor),
            "excursions": len(eps["high"]) + len(eps["low"]),
            "excursion_minutes": math.fsum(e.minutes for s in eps for e in eps[s]),
            "heat": detect.by_day(oor), "months": month_rows, "cycles": len(cycles)}


def _reading_at(pts: list[Reading], c: detect.Cycle) -> Reading:
    return next(p for p in pts if p.t >= c.start)


def _runs_in(pts: list[Reading], w: list[float], u: Unit, gap: float, m: str) -> int:
    return sum(1 for i, _ in detect.runs(pts, w, lambda p: p.temp > u.high or p.temp < u.low, gap)
               if _month(pts[i].local.date()) == m)


def _shipment(s: Shipment, lane: Unit, pts_all: list[Reading], nominal: float, median: float,
              pol: Policy, out: list[Finding]) -> dict[str, Any]:
    gap = pol.gap_minutes
    dep, arr = s.departed.timestamp() / 60, s.arrived.timestamp() / 60
    pts = [p for p in pts_all if dep <= p.t <= arr]
    w = detect.weights(pts, nominal, gap, stop=arr)
    rules: list[str] = []

    def add(f: Finding) -> None:
        out.append(f)
        rules.append(f.rule)

    edges = []
    if not pts:
        edges.append((s.departed, s.arrived, arr - dep, dep, arr))
    else:
        if pts[0].t - dep > gap:
            edges.append((s.departed, pts[0].local, pts[0].t - dep, dep, pts[0].t))
        edges += [(a.local, b.local, m, a.t, b.t) for a, b, m in detect.gaps(pts, gap)]
        if arr - pts[-1].t > gap:
            edges.append((pts[-1].local, s.arrived, arr - pts[-1].t, pts[-1].t, arr))
    for a_l, b_l, m, a_t, b_t in edges:
        add(Finding("CC009", s.lane, s.id, s.logger, a_l, b_l, m, None, 0.0, 1,
                    f"Shipment {s.id}: no reading from {stamp(a_l)} to {stamp(b_l)} "
                    f"({duration_text(m)}) on logger {s.logger}", [(a_t, b_t)],
                    {a_l.date().isoformat(): m}, shipment=s.id))
    eps = [e for side in ("high", "low") for e in detect.excursions(
        pts, w, lane.low, lane.high, side, gap, pol.shipment_min_minutes,
        pol.excursion_rejoin_minutes)]
    eps.sort(key=lambda e: e.start)
    oor = detect.out_of_range(pts, w, lane.low, lane.high)
    out_minutes = math.fsum(x for _, x in oor)
    if eps:
        total = math.fsum(e.minutes for e in eps)
        first = eps[0]
        hot = [e for e in eps if e.peak > lane.high]
        peak = max(e.peak for e in hot) if hot else min(e.peak for e in eps)
        add(Finding(
            "CC010", s.lane, s.id, s.logger, first.first.local, at(eps[-1].end, eps[-1].last.local),
            total, peak, math.fsum(e.degree_minutes for e in eps), len(eps),
            f"Shipment {s.id} on {s.lane}: {duration_text(total)} out of range in transit over "
            f"{plural(len(eps), 'excursion')}, the first from {stamp(first.first.local)} to "
            f"{stamp(at(first.end, first.last.local))}; peak {num(peak)} C, "
            f"{num(math.fsum(e.degree_minutes for e in eps), 0)} degree-minutes; departed "
            f"{stamp(s.departed)}, arrived {stamp(s.arrived)}",
            [sp for e in eps for sp in e.spans],
            _spans_days(pts, w, [sp for e in eps for sp in e.spans]),
            shipment=s.id))
    if lane.budget is not None and out_minutes > lane.budget:
        add(Finding(
            "CC003", s.lane, s.id, s.logger, oor[0][0].local, at(oor[-1][0].t + oor[-1][1],
                                                                 oor[-1][0].local),
            out_minutes, None, 0.0, 1,
            f"Shipment {s.id}: {duration_text(out_minutes)} out of range in transit in total "
            f"against a lane budget of {duration_text(lane.budget)}",
            [(p.t, p.t + x) for p, x in oor], _days(oor), shipment=s.id))
    value = detect.mkt([p.temp for p in pts], pol.activation_energy_kj_mol) if pts else None
    if value is not None and value > lane.high - pol.mkt_margin_c:
        add(Finding(
            "CC004", s.lane, s.id, s.logger, s.departed, s.arrived, 0.0,
            max(p.temp for p in pts), 0.0, 1,
            f"Shipment {s.id}: mean kinetic temperature {num(value, 2)} C over the transit, "
            f"above the {num(lane.high)} C top of range (activation energy "
            f"{num(pol.activation_energy_kj_mol, 3)} kJ/mol)", shipment=s.id))
    slack = median * (1 + pol.transit_slack_pct / 100)
    if s.transit_minutes > slack:
        add(Finding(
            "CC011", s.lane, s.id, s.logger, s.departed, s.arrived, 0.0, None, 0.0, 1,
            f"Shipment {s.id}: transit {duration_text(s.transit_minutes)} against a lane median "
            f"of {duration_text(median)} ({num(100 * (s.transit_minutes / median - 1), 0)}% "
            "longer)", shipment=s.id))
    for ep in detect.flatlines(pts, pol.flatline_minutes, gap):
        add(Finding(
            "CC007", s.lane, s.id, s.logger, ep.first.local, ep.last.local, ep.minutes, ep.peak,
            0.0, 1,
            f"Shipment {s.id}: logger {s.logger} read {num(ep.peak)} C without change from "
            f"{stamp(ep.first.local)} to {stamp(ep.last.local)} ({duration_text(ep.minutes)})",
            [(ep.start, ep.end)], _span_days(pts, w, ep.start, ep.end), shipment=s.id))
    temps = [p.temp for p in pts]
    return {"shipment": s.id, "lane": s.lane, "logger": s.logger, "departed": s.departed,
            "arrived": s.arrived, "transit_minutes": s.transit_minutes, "lane_median": median,
            "readings": len(pts), "min": min(temps) if temps else None,
            "max": max(temps) if temps else None,
            "mean": statistics.fmean(temps) if temps else None, "mkt": value,
            "out_minutes": out_minutes, "excursion": bool(eps),
            "excursion_minutes": math.fsum(e.minutes for e in eps), "rules": sorted(set(rules))}


def _clock(serial: str, unit: str, readings: list[Reading], as_of: datetime | None,
           pol: Policy, out: list[Finding]) -> None:
    steps = detect.clock_steps(readings)
    _, back = detect.ordered(readings)
    future: list[Reading] = []
    if as_of is not None:
        limit = as_of.timestamp() / 60 + pol.clock_tolerance_minutes
        future = [r for r in readings if r.t > limit]
    if not steps and not future:
        return
    parts = []
    if steps:
        parts.append(f"{plural(len(back), 'reading')} behind a reading already logged, after "
                     f"{plural(len(steps), 'step')} back in time (the largest "
                     f"{duration_text(max(m for _, m in steps))})")
    if future:
        parts.append(f"{plural(len(future), 'reading')} timestamped after the export time "
                     f"{stamp(as_of)}, up to {duration_text(future[-1].t - as_of.timestamp() / 60)}"
                     " later")
    first = min([r for r, _ in steps] + future, key=lambda r: r.t)
    last = max([r for r, _ in steps] + future, key=lambda r: r.t)
    out.append(Finding("CC012", unit, unit, serial, first.local, last.local, 0.0, None, 0.0,
                       len(back) + len(future),
                       f"Logger {serial}: " + " and ".join(parts)
                       + "; readings behind are left out of the other rules"))


def _calibration(serial: str, unit: str, inputs: Inputs, as_of: date, pol: Policy,
                 out: list[Finding]) -> str:
    c = inputs.calibration.get(serial)
    if c is None:
        out.append(Finding("CC008", unit, unit, serial, None, None, 0.0, None, 0.0, 1,
                           f"Logger {serial} has no row in calibration.csv"))
        return "missing"
    days = (c.due - as_of).days
    if days < 0:
        out.append(Finding("CC008", unit, unit, serial, None, None, 0.0, None, 0.0, 1,
                           f"Logger {serial} was due for calibration on {c.due}, "
                           f"{plural(-days, 'day')} before {as_of}; last calibrated {c.last}, "
                           f"every {c.interval_days} days"))
        return "overdue"
    if days <= pol.calibration_due_days:
        out.append(Finding("CC008", unit, unit, serial, None, None, 0.0, None, 0.0, 1,
                           f"Logger {serial} is due for calibration on {c.due}, "
                           f"{plural(days, 'day')} after {as_of}; last calibrated {c.last}, "
                           f"every {c.interval_days} days"))
        return "due soon"
    return "ok"


def sort_key(f: Finding) -> tuple[Any, ...]:
    return (RULES[f.rule].priority, -round(f.degree_minutes, 6), -round(f.minutes, 6), f.rule,
            f.unit, f.subject, f.start.timestamp() if f.start else 0.0)


def analyze(inputs: Inputs, pol: Policy) -> Analysis:
    findings: list[Finding] = []
    ordered = {k: detect.ordered(v.readings)[0] for k, v in inputs.loggers.items()}
    latest = max((r.local for v in ordered.values() for r in v), key=lambda d: d.timestamp(),
                 default=None)
    as_of_dt = pol.as_of or latest
    as_of = as_of_dt.date() if as_of_dt else date(1970, 1, 1)
    units, weekly, cycles_by_unit = [], {}, {}
    for u in inputs.storage:
        pts = ordered[u.logger]
        if not pts:
            continue
        weekly[u.id], cycles_by_unit[u.id] = [], []
        units.append(_storage(u, pts, pol, findings, weekly[u.id], cycles_by_unit[u.id]))
    medians = {}
    for lane in inputs.lanes:
        ts = [s.transit_minutes for s in inputs.shipments if s.lane == lane.id]
        if ts:
            medians[lane.id] = float(statistics.median(ts))
    ships = []
    for s in sorted(inputs.shipments, key=lambda s: (s.departed.timestamp(), s.id)):
        pts = ordered[s.logger]
        ships.append(_shipment(s, inputs.units[s.lane], pts, detect.interval(pts, 10.0),
                               medians[s.lane], pol, findings))
    fixed = {u.logger: u.id for u in inputs.storage}
    cal = Counter()
    for serial in sorted({u.logger for u in inputs.storage} | {s.logger for s in inputs.shipments}):
        name = fixed.get(serial, serial)
        _clock(serial, name, inputs.loggers[serial].readings, pol.as_of, pol, findings)
        cal[_calibration(serial, name, inputs, as_of, pol, findings)] += 1
    findings.sort(key=sort_key)
    lanes = []
    for lane in inputs.lanes:
        ls = [x for x in ships if x["lane"] == lane.id]
        temps = [x["mean"] for x in ls if x["mean"] is not None]
        lanes.append({"lane": lane.id, "serves": lane.serves, "product": lane.product,
                      "low": lane.low, "high": lane.high, "budget": lane.budget,
                      "shipments": len(ls), "with_excursion": sum(x["excursion"] for x in ls),
                      "median_transit": medians.get(lane.id),
                      "mean": statistics.fmean(temps) if temps else None,
                      "out_minutes": math.fsum(x["out_minutes"] for x in ls)})
    # deduplicated minutes per subject
    by_subject: dict[str, list[Finding]] = {}
    for f in findings:
        if f.rule in SPAN_RULES:
            by_subject.setdefault(f.subject, []).append(f)
    overlaps, flagged_sum, flagged = [], 0.0, 0.0
    for subj, fs in sorted(by_subject.items()):
        s_sum = math.fsum(f.flagged for f in fs)
        s_union = union([sp for f in fs for sp in f.spans])
        flagged_sum += s_sum
        flagged += s_union
        if s_sum - s_union > 0.5:
            overlaps.append({"subject": subj, "unit": fs[0].unit, "sum": s_sum,
                             "union": s_union, "overlap": s_sum - s_union,
                             "rules": sorted({f.rule for f in fs})})
    for u in units:
        fs = by_subject.get(u["unit"], [])
        u["flagged_sum"] = math.fsum(f.flagged for f in fs)
        u["flagged"] = union([sp for f in fs for sp in f.spans])
        u["overlap"] = u["flagged_sum"] - u["flagged"]
        u["findings"] = sum(1 for f in findings if f.subject == u["unit"])
    months = [m for u in units for m in u.pop("months")]
    heat = {u["unit"]: u.pop("heat") for u in units}
    daily: dict[str, dict[date, tuple[float, float, float]]] = {}
    for u in inputs.storage:
        dd: dict[date, list[float]] = {}
        for p in ordered.get(u.logger, []):
            dd.setdefault(p.local.date(), []).append(p.temp)
        daily[u.id] = {d: (min(v), statistics.fmean(v), max(v)) for d, v in sorted(dd.items())}
    all_days = sorted({d for v in daily.values() for d in v})
    if pol.as_of is not None:
        all_days = [d for d in all_days if d <= as_of] or all_days
    start, end = (all_days[0], all_days[-1]) if all_days else (as_of, as_of)
    cycles = {k: [(c.local.date(), c.minutes, c.recovery) for c in v]
              for k, v in cycles_by_unit.items() if v}
    stories = find_stories(
        {u["unit"]: weekly[u["unit"]] for u in units}, cycles,
        {lane["lane"]: [(x["departed"].date(), x["excursion"], x["mean"]) for x in ships
                        if x["lane"] == lane["lane"]] for lane in lanes},
        pol)
    counts = Counter(f.rule for f in findings)
    counts.update(i.rule for i in inputs.issues)
    exc = [f for f in findings if f.rule in ("CC001", "CC002")]
    max_month = max(months, key=lambda m: (m["mkt"] - m_high(units, m["unit"])), default=None)
    totals = {
        "units": len(units), "lanes": len(lanes), "shipments": len(ships),
        "loggers": sum(cal.values()),
        "rows_read": sum(v.rows for v in inputs.loggers.values()),
        "readings": sum(len(v.readings) for v in inputs.loggers.values()),
        "data_issues": len(inputs.issues), "start": start.isoformat(), "end": end.isoformat(),
        "days": (end - start).days + 1, "as_of": stamp(as_of_dt),
        "as_of_given": pol.as_of is not None,
        "findings": len(findings),
        "by_area": {a: sum(1 for f in findings if f.area == a)
                    for a in ("product", "equipment", "logger")},
        "subjects_with_findings": len({f.subject for f in findings}),
        "excursions": len(exc), "excursions_high": counts["CC001"],
        "excursions_low": counts["CC002"],
        "excursion_minutes": math.fsum(f.minutes for f in exc),
        "units_with_excursions": len({f.unit for f in exc}),
        "excursion_days": len({(f.unit, f.start.date()) for f in exc if f.start}),
        "shipments_with_excursion": sum(x["excursion"] for x in ships),
        "flagged_minutes": flagged, "flagged_sum": flagged_sum,
        "flagged_overlap": flagged_sum - flagged,
        "calibration_overdue": cal["overdue"], "calibration_due_soon": cal["due soon"],
        "calibration_missing": cal["missing"],
        "unit_months": len(months), "unit_months_mkt_above": sum(m["above"] for m in months),
        "max_mkt_unit": max_month["unit"] if max_month else "",
        "max_mkt_month": max_month["month"] if max_month else "",
        "max_mkt": max_month["mkt"] if max_month else None,
        "rule_counts": {r: counts[r] for r in RULES},
        "quiet_rules": [r for r in RULES if r.startswith("CC") and not counts[r]],
    }
    return Analysis(inputs, pol, findings, units, ships, lanes, months, heat, daily, weekly,
                    cycles, stories, overlaps, totals)


def m_high(units: list[dict[str, Any]], uid: str) -> float:
    return next(u["high"] for u in units if u["unit"] == uid)


def rule_counts(an: Analysis) -> dict[str, int]:
    return dict(an.totals["rule_counts"])


def window_days(an: Analysis) -> list[date]:
    s, e = date.fromisoformat(an.totals["start"]), date.fromisoformat(an.totals["end"])
    return [s + timedelta(days=k) for k in range((e - s).days + 1)]
