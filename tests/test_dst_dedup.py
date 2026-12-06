"""Daylight saving and double counting."""

from datetime import UTC, date, datetime, timedelta

import pytest
from helpers import CAL_CSV, UNITS_CSV, WAVE, iso, of, run, series, ship_series, window

from cold_chain.analysis import analyze
from cold_chain.loader import load_text
from cold_chain.policy import default_policy

DST_UTC = datetime(2026, 3, 8, 7, 0, tzinfo=UTC)


def dst_series(base=4.5, hours=72, fn=None, step=15):
    """Readings every `step` UTC minutes from 2026-03-07 00:00 local across the change."""
    t = datetime(2026, 3, 7, 5, 0, tzinfo=UTC)
    rows = ["timestamp,temp_c"]
    for i in range(hours * 60 // step):
        off = -240 if t >= DST_UTC else -300
        local = (t + timedelta(minutes=off)).replace(tzinfo=None)
        v = base + WAVE[i % len(WAVE)]
        if fn:
            got = fn(i, local, v)
            if got is False:
                t += timedelta(minutes=step)
                continue
            v = v if got is None else got
        rows.append(f"{iso(local, off)},{v:.1f}")
        t += timedelta(minutes=step)
    return "\n".join(rows) + "\n"


def dst_run(fridge=None, ship=None):
    dep = datetime(2026, 3, 7, 22, 0)
    arr_local = datetime(2026, 3, 8, 6, 0)  # 7 h of real time across the change
    ships = (f"shipment,lane,logger,departed,arrived\nS1,LN-T,SL-1,{iso(dep)},"
             f"{iso(arr_local, -240)}\n")
    sl = ["timestamp,temp_c"]
    t = datetime(2026, 3, 8, 2, 40, tzinfo=UTC)
    i = 0
    while t <= datetime(2026, 3, 8, 10, 20, tzinfo=UTC):
        off = -240 if t >= DST_UTC else -300
        local = (t + timedelta(minutes=off)).replace(tzinfo=None)
        v = 5.0 + WAVE[i % len(WAVE)]
        if ship:
            got = ship(i, local, v)
            v = v if got is None else got
        sl.append(f"{iso(local, off)},{v:.1f}")
        t += timedelta(minutes=10)
        i += 1
    lg = {"TL-1": dst_series(4.5, fn=fridge), "TL-2": dst_series(-20.0), "SL-1": "\n".join(sl)
          + "\n"}
    return analyze(load_text(UNITS_CSV, ships, CAL_CSV, lg), default_policy())


def test_dst_change_is_not_a_gap():
    an = dst_run()
    assert not of(an, "CC009") and not of(an, "CC012") and not an.findings


def test_dst_day_has_23_hours_of_readings():
    an = dst_run()
    assert date(2026, 3, 8) in an.daily["FR-T"]
    per_day = {}
    for p in an.inputs.loggers["TL-1"].readings:
        per_day[p.local.date()] = per_day.get(p.local.date(), 0) + 1
    assert per_day[date(2026, 3, 7)] == 96 and per_day[date(2026, 3, 8)] == 92


def test_dst_local_clock_jumps_but_spacing_stays_fifteen_minutes():
    an = dst_run()
    pts = an.inputs.loggers["TL-1"].readings
    assert {b.t - a.t for a, b in zip(pts, pts[1:], strict=False)} == {15.0}
    hours = [p.local.strftime("%H:%M") for p in pts if p.local.date() == date(2026, 3, 8)]
    assert "01:45" in hours and "02:00" not in hours and "03:00" in hours


def test_excursion_across_the_change_is_measured_in_real_minutes():
    def fn(i, local, v):
        if local.date() == date(2026, 3, 8) and (local.hour == 1 and local.minute >= 30
                                                 or local.hour == 3 and local.minute < 30):
            return 9.0
        return None
    an = dst_run(fridge=fn)
    (f,) = of(an, "CC001")
    assert f.minutes == 60  # 01:30 to 03:30 local is one real hour
    assert f.start.strftime("%H:%M %z") == "01:30 -0500"
    assert f.end.strftime("%H:%M %z") == "03:30 -0400"


def test_transit_across_the_change_uses_real_time():
    an = dst_run()
    s = an.shipments[0]
    assert s["transit_minutes"] == 7 * 60


def test_mixed_offsets_in_one_file_are_read_as_instants():
    an = dst_run()
    # 72 real hours from local midnight end at 00:45 on the fourth local day (one hour lost)
    assert an.totals["days"] == 4 and an.totals["start"] == "2026-03-07"
    assert an.totals["end"] == "2026-03-10"


# double counting


def test_overlapping_findings_are_not_summed_into_the_headline():
    # 4 h above range is one CC001 excursion and also over the monthly budget (CC003).
    an = run(fridge=window(2, 10, 0, 14, 0, 9.0))
    assert {f.rule for f in an.findings} == {"CC001", "CC003"}
    t = an.totals
    assert t["flagged_sum"] == 480 and t["flagged_minutes"] == 240
    assert t["flagged_overlap"] == 240
    (o,) = an.overlaps
    assert o["subject"] == "FR-T" and o["rules"] == ["CC001", "CC003"]


def test_findings_on_two_units_at_the_same_time_are_both_counted():
    an = run(fridge=window(2, 10, 0, 11, 0, 9.0), freezer=window(2, 10, 0, 11, 0, -14.0))
    assert an.totals["flagged_minutes"] == 120 and an.totals["flagged_overlap"] == 0


def test_two_shipments_are_separate_subjects():
    def fn(k, t, v, dep, arr):
        return 9.0 if k in (0, 1) and (t - dep).total_seconds() / 60 in (30, 40, 50) else None
    an = run(ship=fn)
    assert sorted(f.subject for f in of(an, "CC010")) == ["S1", "S2"]
    assert an.totals["flagged_minutes"] == 60 and an.totals["flagged_overlap"] == 0


def test_shipment_excursion_and_budget_overlap_once():
    def fn(k, t, v, dep, arr):
        return 9.0 if k == 0 and 30 <= (t - dep).total_seconds() / 60 < 130 else None
    an = run(ship=fn)
    assert {f.rule for f in an.findings} >= {"CC003", "CC010"}
    t = an.totals
    assert t["flagged_minutes"] == 100 and t["flagged_sum"] == 200


def test_door_spikes_inside_an_excursion_overlap():
    def fn(i, local, v):
        d = (local.date() - date(2026, 1, 5)).days
        if d in (1, 2) and 8 <= local.hour < 15 and local.minute == 0:
            return v + 3.0
        return None
    an = run(fridge=fn)
    t = an.totals
    assert t["flagged_sum"] >= t["flagged_minutes"] > 0


def test_unit_rows_add_up():
    an = run(fridge=window(2, 10, 0, 14, 0, 9.0))
    u = next(u for u in an.units if u["unit"] == "FR-T")
    assert u["flagged_sum"] - u["overlap"] == pytest.approx(u["flagged"])
    assert sum(x["flagged"] for x in an.units) == pytest.approx(an.totals["flagged_minutes"])


def test_point_rules_carry_no_minutes():
    an = run(extra={1: 9.0})
    (f,) = of(an, "CC011")
    assert f.spans == [] and f.flagged == 0 and an.totals["flagged_minutes"] == 0


def test_series_helper_and_ship_helper_agree_on_format():
    assert series(4.5, 1).splitlines()[1].startswith("2026-01-05T00:00-05:00,")
    assert ship_series([(datetime(2026, 1, 5, 8), datetime(2026, 1, 5, 9))]).count("\n") == 12
