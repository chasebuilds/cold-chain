"""Story finder: changes over time that the weekly figures show, found from the data alone.

Three kinds, each with the same test of a change: a start week after the first quiet weeks,
from which the pattern shows in at least the policy's share of weeks (or shipments), and is
rare before it.

- warming: a storage unit whose above-range excursions start, keep coming back and grow longer;
- defrost: a freezer whose time to recover from the defrost peak grows;
- lane: a shipping lane whose shipments run out of range in one run of weeks and rarely outside.
"""

from __future__ import annotations

import statistics
from datetime import date
from typing import Any

from cold_chain.detect import week_of
from cold_chain.policy import Policy
from cold_chain.values import num, pct, spell


def warming(unit: str, rows: list[dict[str, Any]], pol: Policy) -> dict[str, Any] | None:
    q = pol.quiet_weeks
    for k in range(q, len(rows)):
        if not rows[k]["excursions"]:
            continue
        after, before = rows[k:], rows[:k]
        hit = sum(1 for r in after if r["excursions"])
        hit_before = sum(1 for r in before if r["excursions"])
        if hit < pol.min_weeks or pct(hit, len(after)) < pol.min_share_pct:
            continue
        if pct(hit_before, len(before)) > pol.min_share_pct / 2:
            continue
        lens = [m for r in after for m in r["excursions"]]
        third = max(len(lens) // 3, 1)
        early, late = statistics.fmean(lens[:third]), statistics.fmean(lens[-third:])
        if len(lens) < 4 or late <= early:
            continue
        m0 = statistics.fmean(r["mean"] for r in before[-q:])
        m1 = statistics.fmean(r["mean"] for r in rows[-q:])
        wk = rows[k]["week"]
        return {
            "unit": unit, "rule": "CC001", "kind": "warming", "first_week": wk.isoformat(),
            "weeks": hit, "weeks_after": len(after), "share_pct": pct(hit, len(after)),
            "weeks_before_with": hit_before, "weeks_before": len(before),
            "excursions": len(lens), "early_minutes": early, "late_minutes": late,
            "third": third, "mean_before": m0, "mean_last": m1,
            "title": "Excursions above range start and grow longer",
            "text": (f"{unit} runs warmer from the week of {wk}: above-range excursions in {hit} "
                     f"of the {len(after)} weeks since ({num(pct(hit, len(after)), 0)}%), "
                     f"against {hit_before} of the {len(before)} weeks before. The excursions "
                     f"grow longer: {num(early, 0)} min on average for the first {third} and "
                     f"{num(late, 0)} min for the last {third}. The weekly mean went from "
                     f"{num(m0, 2)} C over the {spell(q)} weeks before to {num(m1, 2)} C over "
                     f"the last {spell(q)}. A unit losing capacity (door gasket, condenser "
                     "coil, fan or compressor) is the first thing to check."),
        }
    return None


def defrost(unit: str, cycles: list[tuple[date, float, float]], pol: Policy
            ) -> dict[str, Any] | None:
    weeks: dict[date, list[float]] = {}
    for d, _, rec in cycles:
        weeks.setdefault(week_of(d), []).append(rec)
    keys = sorted(weeks)
    q = pol.quiet_weeks
    if len(keys) < q * 2 + pol.min_weeks:
        return None
    base = statistics.median([x for k in keys[:q] for x in weeks[k]])
    last = statistics.median([x for k in keys[-q:] for x in weeks[k]])
    if last < base * 1.5 or last - base < 15:
        return None
    mid = (base + last) / 2
    for i in range(q, len(keys)):
        if statistics.median(weeks[keys[i]]) < mid:
            continue
        after = keys[i:]
        hit = sum(1 for k in after if statistics.median(weeks[k]) >= mid)
        if hit < pol.min_weeks or pct(hit, len(after)) < pol.min_share_pct:
            continue
        slow = [x for k in after for x in weeks[k]]
        slow_n = sum(1 for x in slow if x > pol.defrost_recovery_minutes)
        before = [x for k in keys[:i] for x in weeks[k]]
        before_n = sum(1 for x in before if x > pol.defrost_recovery_minutes)
        wk = keys[i]
        return {
            "unit": unit, "rule": "CC006", "kind": "defrost", "first_week": wk.isoformat(),
            "weeks": hit, "weeks_after": len(after), "share_pct": pct(hit, len(after)),
            "base_minutes": base, "last_minutes": last, "cycles_after": len(slow),
            "slow_after": slow_n, "cycles_before": len(before), "slow_before": before_n,
            "title": "Defrost recovery grows slower",
            "text": (f"{unit} recovers more slowly after each defrost from the week of {wk}: "
                     f"the median time from the defrost peak back to the level before was "
                     f"{num(base, 0)} min over the first {spell(q)} weeks and {num(last, 0)} min "
                     f"over the last {spell(q)}. From that week, {slow_n} of {len(slow)} cycles "
                     f"({num(pct(slow_n, len(slow)), 0)}%) took more than "
                     f"{num(pol.defrost_recovery_minutes, 0)} min to recover, against "
                     f"{before_n} of {len(before)} before; the weekly median was over "
                     f"{num(mid, 0)} min in {hit} of the {len(after)} weeks. Evaporator icing, "
                     "the defrost heater or its termination sensor, and the condenser are the "
                     "first things to check."),
        }
    return None


def lane(name: str, ships: list[tuple[date, bool, float | None]], pol: Policy
         ) -> dict[str, Any] | None:
    weeks: dict[date, list[tuple[date, bool, float | None]]] = {}
    for s in ships:
        weeks.setdefault(week_of(s[0]), []).append(s)
    keys = sorted(weeks)
    best: tuple[tuple[float, int, int], int, int, int] | None = None
    for a in range(pol.quiet_weeks, len(keys)):
        for b in range(a + pol.min_weeks - 1, len(keys)):
            inside = [s for k in keys[a:b + 1] for s in weeks[k]]
            outside = [s for k in keys[:a] + keys[b + 1:] for s in weeks[k]]
            hit = sum(1 for s in inside if s[1])
            hit_out = sum(1 for s in outside if s[1])
            r_in, r_out = pct(hit, len(inside)), pct(hit_out, len(outside))
            if hit < 3 or r_in < pol.min_share_pct or r_out > pol.min_share_pct / 2:
                continue
            score = (round(r_in - r_out, 6), b - a, -a)
            if best is None or score > best[0]:
                best = (score, a, b, hit)
    if best is None:
        return None
    _, a, b, hit = best
    inside = [s for k in keys[a:b + 1] for s in weeks[k]]
    outside = [s for k in keys[:a] + keys[b + 1:] for s in weeks[k]]
    hit_out = sum(1 for s in outside if s[1])
    t_in = [s[2] for s in inside if s[2] is not None]
    t_out = [s[2] for s in outside if s[2] is not None]
    m_in = statistics.fmean(t_in) if t_in else 0.0
    m_out = statistics.fmean(t_out) if t_out else 0.0
    first, last = min(s[0] for s in inside), max(s[0] for s in inside)
    return {
        "unit": name, "rule": "CC010", "kind": "lane", "first_week": keys[a].isoformat(),
        "last_week": keys[b].isoformat(), "first_day": first.isoformat(),
        "last_day": last.isoformat(), "weeks_window": b - a + 1,
        "shipments": len(inside), "with": hit, "share_pct": pct(hit, len(inside)),
        "outside": len(outside), "with_outside": hit_out,
        "mean_inside": m_in, "mean_outside": m_out,
        "title": "Shipments run out of range in one run of weeks",
        "text": (f"{name} shipments run out of range in transit from {first} to {last}: "
                 f"{hit} of the {len(inside)} shipments in those {b - a + 1} weeks "
                 f"({num(pct(hit, len(inside)), 0)}%), against {hit_out} of the "
                 f"{len(outside)} shipments outside them. The mean transit temperature was "
                 f"{num(m_in, 2)} C in those weeks and {num(m_out, 2)} C outside. The vehicle "
                 "refrigeration on hot days and the seasonal pack-out are the first things to "
                 "check."),
    }


def find_stories(weekly: dict[str, list[dict[str, Any]]],
                 cycles: dict[str, list[tuple[date, float, float]]],
                 lanes: dict[str, list[tuple[date, bool, float | None]]],
                 pol: Policy) -> list[dict[str, Any]]:
    out = []
    for unit, rows in sorted(weekly.items()):
        s = warming(unit, rows, pol)
        if s:
            out.append(s)
    for unit, cs in sorted(cycles.items()):
        s = defrost(unit, cs, pol)
        if s:
            out.append(s)
    for name, ss in sorted(lanes.items()):
        s = lane(name, ss, pol)
        if s:
            out.append(s)
    return out
