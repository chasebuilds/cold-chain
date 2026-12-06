"""Every rule fires on a crafted case and stays quiet on the clean site."""

import math
from datetime import timedelta

import pytest
from helpers import CAL_CSV, POLICY, START, iso, of, policy, rules_of, run, series, window

from cold_chain.rules import RULES


def test_clean_site_is_quiet():
    an = run()
    assert an.findings == [] and an.issues == []


@pytest.mark.parametrize("rule", [r for r in RULES if r.startswith("CC")])
def test_clean_site_has_no_finding_for(rule):
    assert rule not in rules_of()


# CC001 / CC002: excursions with a minimum duration


@pytest.mark.parametrize("minutes,fires", [(15, False), (30, True), (45, True), (60, True),
                                           (120, True), (240, True), (600, True)])
def test_cc001_fires_from_the_minimum_duration(minutes, fires):
    end = 10 * 60 + minutes
    an = run(fridge=window(2, 10, 0, end // 60, end % 60, 9.0))
    assert bool(of(an, "CC001")) == fires


@pytest.mark.parametrize("minutes", [30, 45, 60, 90, 180])
def test_cc001_reports_start_end_duration_peak_and_degree_minutes(minutes):
    end = 10 * 60 + minutes
    an = run(fridge=window(2, 10, 0, end // 60, end % 60, 9.0))
    f = of(an, "CC001")[0]
    assert f.unit == "FR-T" and f.minutes == minutes
    assert f.start.strftime("%Y-%m-%d %H:%M") == "2026-01-07 10:00"
    assert f.end.strftime("%H:%M") == f"{end // 60:02d}:{end % 60:02d}"
    assert f.peak == 9.0 and f.degree_minutes == pytest.approx(1.0 * minutes)
    assert f.count == 1 and f.spans == [(f.start.timestamp() / 60, f.end.timestamp() / 60)]


@pytest.mark.parametrize("value,dm", [(8.5, 30), (9.0, 60), (10.0, 120), (12.0, 240)])
def test_cc001_degree_minutes_scale_with_distance(value, dm):
    an = run(fridge=window(2, 10, 0, 11, 0, value))
    f = of(an, "CC001")[0]
    assert f.degree_minutes == pytest.approx(dm) and f.peak == value


def test_cc001_peak_is_the_highest_reading():
    seq = iter([8.4, 9.9, 8.6, 8.2])
    an = run(fridge=window(2, 10, 0, 11, 0, lambda v: next(seq)))
    f = of(an, "CC001")[0]
    assert f.peak == 9.9 and f.degree_minutes == pytest.approx((0.4 + 1.9 + 0.6 + 0.2) * 15)


def test_cc001_reading_exactly_at_the_limit_is_in_range():
    assert "CC001" not in rules_of(fridge=window(2, 10, 0, 14, 0, 8.0))


def test_cc002_reading_exactly_at_the_limit_is_in_range():
    assert "CC002" not in rules_of(fridge=window(2, 10, 0, 14, 0, 2.0))


@pytest.mark.parametrize("min_minutes,fires", [(15, True), (30, True), (60, True),
                                               (75, False), (120, False)])
def test_cc001_minimum_is_configurable(min_minutes, fires):
    an = run(policy(excursion_min_minutes=min_minutes),
             fridge=window(2, 10, 0, 11, 0, 9.0))
    assert bool(of(an, "CC001")) == fires


@pytest.mark.parametrize("minutes,fires", [(15, False), (30, True), (60, True), (240, True)])
def test_cc002_below_range(minutes, fires):
    end = 3 * 60 + minutes
    an = run(fridge=window(4, 3, 0, end // 60, end % 60, 1.0))
    assert bool(of(an, "CC002")) == fires
    if fires:
        f = of(an, "CC002")[0]
        assert f.peak == 1.0 and f.degree_minutes == pytest.approx(minutes)
        assert "Below 2.0 C" in f.text


def test_cc001_on_a_freezer():
    an = run(freezer=window(3, 12, 0, 13, 0, -14.0))
    f = of(an, "CC001")[0]
    assert f.unit == "FZ-T" and f.peak == -14.0 and "Above -15.0 C" in f.text


def test_two_excursions_are_two_findings():
    def fn(i, local, v):
        if (local - START).days in (1, 3) and 10 <= local.hour < 11:
            return 9.0
        return None
    assert len(of(run(fridge=fn), "CC001")) == 2


def test_excursion_ends_at_a_gap():
    def fn(i, local, v):
        if (local - START).days == 2 and 10 <= local.hour < 13:
            return False if local.hour == 11 else 9.0
        return None
    an = run(fridge=fn)
    assert [f.minutes for f in of(an, "CC001")] == [60, 60]
    assert of(an, "CC009")


def test_excursion_bridges_a_single_missing_reading():
    def fn(i, local, v):
        if (local - START).days == 2 and 10 <= local.hour < 12:
            return False if (local.hour, local.minute) == (10, 45) else 9.0
        return None
    an = run(fridge=fn)
    assert [f.minutes for f in of(an, "CC001")] == [120] and not of(an, "CC009")


def test_excursion_text_says_review_before_use_not_a_decision():
    f = of(run(fridge=window(2, 10, 0, 11, 0, 9.0)), "CC001")[0]
    assert "before use" in f.next_step and "pharmacist" not in f.text


# CC003: cumulative time out of range against the budget


def _short(per_day):
    hours = (9, 13, 17)[:per_day]

    def fn(i, local, v):
        return 9.0 if local.hour in hours and local.minute == 0 else None
    return fn


@pytest.mark.parametrize("per_day,fires", [(1, False), (2, True), (3, True)])
def test_cc003_many_short_excursions_over_budget(per_day, fires):
    an = run(fridge=_short(per_day))
    assert not of(an, "CC001")
    assert bool(of(an, "CC003")) == fires


def test_cc003_reports_total_and_budget():
    f = of(run(fridge=_short(2)), "CC003")[0]
    assert f.minutes == 7 * 2 * 15 and "against a budget of 2 h a month" in f.text
    assert f.period == "2026-01" and "14 separate times" in f.text


@pytest.mark.parametrize("budget,fires", [(60, True), (209, True), (210, False), (500, False)])
def test_cc003_budget_comes_from_units_csv(budget, fires):
    units = f"unit,kind,serves,product,low_c,high_c,budget_minutes,logger\n" \
            f"FR-T,fridge,Test,Stock,2,8,{budget},TL-1\nFZ-T,freezer,Test,Stock,-25,-15,240," \
            "TL-2\nLN-T,lane,Test,Stock,2,8,60,\n"
    assert bool(of(run(units=units, fridge=_short(2)), "CC003")) == fires


def test_cc003_blank_budget_is_not_checked():
    units = ("unit,kind,serves,product,low_c,high_c,budget_minutes,logger\n"
             "FR-T,fridge,Test,Stock,2,8,,TL-1\nFZ-T,freezer,Test,Stock,-25,-15,240,TL-2\n"
             "LN-T,lane,Test,Stock,2,8,,\n")
    assert not of(run(units=units, fridge=_short(3)), "CC003")


def test_cc003_on_a_shipment_over_its_lane_budget():
    def fn(k, t, v, dep, arr):
        return 9.0 if k == 1 and dep + (arr - dep) / 3 <= t <= arr - (arr - dep) / 3 else None
    an = run(ship=fn)
    f = of(an, "CC003")[0]
    assert f.unit == "LN-T" and f.subject == "S2" and f.minutes > 60


# CC004: mean kinetic temperature


@pytest.mark.parametrize("base,fires", [(7.4, False), (7.8, False), (8.6, True), (9.5, True)])
def test_cc004_mkt_above_range(base, fires):
    an = run(fridge=lambda i, local, v: v - 4.5 + base)
    assert bool(of(an, "CC004")) == fires


@pytest.mark.parametrize("margin,fires", [(0, False), (0.5, True), (1.5, True)])
def test_cc004_margin(margin, fires):
    an = run(policy(mkt_margin_c=margin), fridge=lambda i, local, v: v + 3.0)
    assert bool(of(an, "CC004")) == fires


def test_cc004_text_names_the_formula_basis():
    f = of(run(fridge=lambda i, local, v: v + 4.5), "CC004")[0]
    assert "mean kinetic temperature" in f.text and "83.144 kJ/mol" in f.text
    assert f.period == "2026-01"


def test_cc004_on_a_warm_shipment():
    an = run(ship=lambda k, t, v, dep, arr: 9.5 if k == 0 else None)
    assert [f.subject for f in of(an, "CC004")] == ["S1"]


def test_month_rows_have_an_mkt_for_every_unit_month():
    an = run()
    assert {(m["unit"], m["month"]) for m in an.months} == {("FR-T", "2026-01"),
                                                           ("FZ-T", "2026-01")}
    assert all(not m["above"] for m in an.months)


def _two_windows(a, b):
    def fn(i, local, v):
        return a(i, local, v) if a(i, local, v) is not None else b(i, local, v)
    return fn


@pytest.mark.parametrize("back,joined", [(15, True), (45, True), (60, False), (120, False)])
def test_cc001_a_short_return_to_range_continues_the_excursion(back, joined):
    m = 11 * 60 + back
    fn = _two_windows(window(2, 10, 0, 11, 0, 9.0),
                      window(2, m // 60, m % 60, m // 60 + 1, m % 60, 9.5))
    fs = of(run(fridge=fn), "CC001")
    assert len(fs) == (1 if joined else 2)
    assert math.fsum(f.minutes for f in fs) == 120
    assert math.fsum(f.flagged for f in fs) == 120
    if joined:
        assert fs[0].peak == 9.5 and fs[0].count == 1
        assert f"in 2 runs, back in range for at most {back} min" in fs[0].text


def test_cc001_rejoin_can_be_turned_off():
    fn = _two_windows(window(2, 10, 0, 11, 0, 9.0), window(2, 11, 15, 12, 15, 9.0))
    assert len(of(run(policy(excursion_rejoin_minutes=0), fridge=fn), "CC001")) == 2


def test_cc001_short_blips_close_together_are_not_an_excursion():
    fn = _two_windows(window(2, 10, 0, 10, 15, 9.0), window(2, 10, 30, 10, 45, 9.0))
    assert not of(run(fridge=fn), "CC001")


def test_cc001_a_short_blip_after_an_excursion_joins_it():
    fn = _two_windows(window(2, 10, 0, 10, 30, 9.0), window(2, 11, 0, 11, 15, 9.0))
    (f,) = of(run(fridge=fn), "CC001")
    assert f.minutes == 45 and f.end - f.start == timedelta(minutes=75)


# CC005: door-open spikes


def _doors(days, per_day, rise=3.0):
    hours = list(range(8, 8 + per_day))

    def fn(i, local, v):
        if (local - START).days in days and local.hour in hours and local.minute == 0:
            return v + rise
        return None
    return fn


@pytest.mark.parametrize("per_day,fires", [(4, False), (5, False), (6, True), (8, True)])
def test_cc005_busy_days(per_day, fires):
    assert bool(of(run(fridge=_doors((1, 2), per_day)), "CC005")) == fires


@pytest.mark.parametrize("days,fires", [((1,), False), ((1, 2), True), ((1, 2, 3), True)])
def test_cc005_needs_busy_days_in_a_week(days, fires):
    assert bool(of(run(fridge=_doors(days, 7)), "CC005")) == fires


@pytest.mark.parametrize("rise,fires", [(1.5, False), (1.7, False), (2.3, True), (3.5, True)])
def test_cc005_rise_threshold(rise, fires):
    assert bool(of(run(fridge=_doors((1, 2), 7, rise)), "CC005")) == fires


def test_cc005_counts_and_text():
    f = of(run(fridge=_doors((1, 2), 7)), "CC005")[0]
    assert f.count == 14 and "2 days with 6 or more door-open spikes" in f.text
    assert f.period == "week of 2026-01-05"


def test_cc005_a_slow_recovery_is_not_a_door_spike():
    def fn(i, local, v):
        if (local - START).days in (1, 2) and 8 <= local.hour < 16:
            return v + 3.0  # stays up: an excursion shape, not a spike
        return None
    assert not of(run(fridge=fn), "CC005")


# CC006: freezer defrost


def _defrost(days, slow, per_day=3):
    shape = ([-14.0, -15.0, -16.0, -17.0, -17.5, -18.0, -18.5] if slow
             else [-14.0, -19.5])
    hours = (3, 11, 19)[:per_day]

    def fn(i, local, v):
        if (local - START).days not in days:
            return None
        for h in hours:
            k = (local.hour * 60 + local.minute - h * 60) // 15
            if 0 <= k < len(shape) and (local.hour * 60 + local.minute - h * 60) % 15 == 0:
                return shape[k]
        return None
    return fn


def test_cc006_fast_defrost_is_quiet():
    an = run(freezer=_defrost((0, 1, 2, 3, 4, 5, 6), slow=False))
    assert not of(an, "CC006") and not of(an, "CC001")
    assert len(an.cycles["FZ-T"]) == 21


@pytest.mark.parametrize("days,fires", [((1,), True), ((0,), True)])
def test_cc006_slow_cycles_in_a_week(days, fires):
    an = run(freezer=_defrost(days, slow=True))
    assert bool(of(an, "CC006")) == fires


@pytest.mark.parametrize("per_day,fires", [(1, False), (2, False), (3, True)])
def test_cc006_needs_enough_slow_cycles(per_day, fires):
    an = run(freezer=_defrost((2,), slow=True, per_day=per_day))
    assert bool(of(an, "CC006")) == fires


def test_cc006_text_and_recovery():
    an = run(freezer=_defrost((2,), slow=True))
    f = of(an, "CC006")[0]
    assert f.unit == "FZ-T" and f.count == 3 and "3 of 3 defrost cycles" in f.text
    assert f.peak == -14.0
    assert all(90 <= rec <= 105 for d, _, rec in an.cycles["FZ-T"])


def test_cc006_only_on_freezers():
    an = run(fridge=lambda i, local, v: v + 6 if local.minute == 0 and local.hour in (3, 11, 19)
             else None)
    assert not of(an, "CC006") and "FR-T" not in an.cycles


@pytest.mark.parametrize("limit,fires", [(60, True), (89, True), (90, False), (120, False)])
def test_cc006_recovery_limit(limit, fires):
    pol = policy(defrost_recovery_minutes=limit, defrost_max_minutes=500)
    assert bool(of(run(pol, freezer=_defrost((2,), slow=True)), "CC006")) == fires


# CC007: flatline


@pytest.mark.parametrize("minutes,fires", [(120, False), (225, False), (255, True), (480, True)])
def test_cc007_flatline(minutes, fires):
    end = 9 * 60 + minutes
    an = run(fridge=window(3, 9, 0, end // 60, end % 60, 3.3))
    assert bool(of(an, "CC007")) == fires


def test_cc007_on_a_shipment_logger():
    pol = policy(flatline_minutes=60)
    an = run(pol, ship=lambda k, t, v, dep, arr: 5.0 if k == 2 else None)
    assert [f.subject for f in of(an, "CC007")] == ["S3"]


def test_cc007_text():
    f = of(run(fridge=window(3, 9, 0, 15, 0, 3.3)), "CC007")[0]
    assert "read 3.3 C without change" in f.text and f.minutes == 345
    assert "(5 h 45 min, 24 readings)" in f.text


# CC008: calibration


def _cal(tl1):
    return CAL_CSV.replace("TL-1,2026-01-01,365", tl1)


@pytest.mark.parametrize("row,state", [
    ("TL-1,2025-01-01,365", "was due"), ("TL-1,2025-06-01,180", "was due"),
    ("TL-1,2025-01-20,365", "is due"), ("TL-1,2025-12-20,40", "is due"),
    ("TL-1,2025-12-01,365", None), ("TL-1,2026-01-10,30", "is due")])
def test_cc008_overdue_and_due_soon(row, state):
    an = run(pol=policy(as_of="2026-01-12T09:00-05:00"), cal=_cal(row))
    fs = of(an, "CC008")
    assert (fs[0].text.split(" for calibration")[0].endswith(state) if state else not fs)


def test_cc008_missing_record():
    an = run(cal="logger,last_calibrated,interval_days\nTL-1,2026-01-01,365\n"
                 "TL-2,2026-01-01,365\n")
    f = of(an, "CC008")[0]
    assert f.logger == "SL-1" and f.unit == "SL-1" and "no row in calibration.csv" in f.text
    assert an.totals["calibration_missing"] == 1


@pytest.mark.parametrize("due_days,fires", [(0, False), (5, False), (8, True), (30, True)])
def test_cc008_due_window(due_days, fires):
    an = run(pol=policy(as_of="2026-01-12T09:00-05:00", calibration_due_days=due_days),
             cal=_cal("TL-1,2025-01-20,365"))
    assert bool(of(an, "CC008")) == fires


def test_cc008_without_as_of_uses_the_latest_reading():
    an = run(cal=_cal("TL-1,2025-01-10,365"))
    assert "before 2026-01-11" in of(an, "CC008")[0].text


# CC009: gaps


@pytest.mark.parametrize("missing,fires", [(15, False), (30, False), (45, False), (60, True),
                                           (90, True), (600, True)])
def test_cc009_gap(missing, fires):
    end = 12 * 60 + missing
    an = run(fridge=window(2, 12, 0, end // 60, end % 60, lambda v: False))
    assert bool(of(an, "CC009")) == fires


def test_cc009_reports_the_whole_gap():
    f = of(run(fridge=window(2, 12, 0, 17, 30, lambda v: False)), "CC009")[0]
    assert f.minutes == 5 * 60 + 45 and "No reading from 2026-01-07 11:45" in f.text


@pytest.mark.parametrize("gap,fires", [(30, True), (60, False), (120, False)])
def test_cc009_threshold(gap, fires):
    an = run(policy(gap_minutes=gap), fridge=window(2, 12, 0, 12, 30, lambda v: False))
    assert bool(of(an, "CC009")) == fires


def test_cc009_in_transit():
    def fn(k, t, v, dep, arr):
        return False if k == 3 and dep + (arr - dep) / 4 < t < arr - (arr - dep) / 4 else None
    an = run(ship=fn)
    assert [f.subject for f in of(an, "CC009")] == ["S4"]


def test_cc009_whole_transit_without_readings():
    an = run(ship=lambda k, t, v, dep, arr: False if k == 0 else None)
    f = of(an, "CC009")[0]
    assert f.subject == "S1" and f.minutes == 180


def test_cc009_time_between_trips_is_not_a_gap():
    assert not of(run(), "CC009")


# CC010: shipment out of range


@pytest.mark.parametrize("minutes,fires", [(10, False), (20, True), (40, True), (120, True)])
def test_cc010_in_transit(minutes, fires):
    from datetime import timedelta

    def fn(k, t, v, dep, arr):
        s = dep + timedelta(minutes=60)
        return 9.5 if k == 1 and s <= t < s + timedelta(minutes=minutes) else None
    an = run(ship=fn)
    assert bool(of(an, "CC010")) == fires
    if fires:
        f = of(an, "CC010")[0]
        assert f.subject == "S2" and f.minutes == minutes and f.peak == 9.5
        assert f.shipment == "S2" and "before use or release" in f.next_step


def test_cc010_below_range_in_transit():
    an = run(ship=lambda k, t, v, dep, arr: 1.0 if k == 4 and t.hour == 9 else None)
    f = of(an, "CC010")[0]
    assert f.subject == "S5" and f.peak == 1.0


def test_cc010_ignores_readings_before_departure_and_after_arrival():
    def fn(k, t, v, dep, arr):
        return 20.0 if t < dep or t > arr else None
    assert not run(ship=fn).findings


def test_cc010_counts_every_excursion_of_a_shipment():
    def fn(k, t, v, dep, arr):
        m = (t - dep).total_seconds() / 60
        return 9.0 if k == 0 and (20 <= m < 50 or 130 <= m < 170) else None
    f = of(run(ship=fn), "CC010")[0]
    assert f.count == 2 and f.minutes == 70


def test_cc010_a_short_return_to_range_is_one_excursion():
    def fn(k, t, v, dep, arr):
        m = (t - dep).total_seconds() / 60
        return 9.0 if k == 0 and (20 <= m < 50 or 70 <= m < 110) else None
    f = of(run(ship=fn), "CC010")[0]
    assert f.count == 1 and f.minutes == 70 and f.flagged == 70
    f = of(run(policy(excursion_rejoin_minutes=0), ship=fn), "CC010")[0]
    assert f.count == 2 and f.minutes == 70


# CC011: transit time


@pytest.mark.parametrize("hours,fires", [(3.5, False), (4.4, False), (4.6, True), (9.0, True)])
def test_cc011_transit_against_median(hours, fires):
    an = run(extra={2: hours})
    assert bool(of(an, "CC011")) == fires


@pytest.mark.parametrize("slack,fires", [(0, True), (25, True), (40, False), (100, False)])
def test_cc011_slack(slack, fires):
    assert bool(of(run(policy(transit_slack_pct=slack), extra={2: 4.0}), "CC011")) == fires


def test_cc011_text():
    f = of(run(extra={1: 6.0}), "CC011")[0]
    assert f.subject == "S2" and "transit 6 h against a lane median of 3 h (100% longer)" in f.text


# CC012: clock drift


def _with_step_back():
    lines = series(4.5, 7).splitlines()
    head, rows = lines[0], lines[1:]
    k = 300
    back = [r for r in rows[k - 4:k]]  # four readings logged again 1 h later in the file
    moved = [f"{b.split(',')[0][:-6]}{b.split(',')[0][-6:]},{float(b.split(',')[1]) + 0.05:.2f}"
             for b in back]
    return "\n".join([head, *rows[:k], *moved, *rows[k:]]) + "\n"


def test_cc012_step_back():
    an = run(loggers={"TL-1": _with_step_back()})
    f = of(an, "CC012")[0]
    assert f.unit == "FR-T" and f.count == 4 and "step back in time" in f.text


def test_cc012_readings_behind_are_left_out_of_other_rules():
    an = run(loggers={"TL-1": _with_step_back()})
    assert {f.rule for f in an.findings} == {"CC012"}
    u = next(u for u in an.units if u["unit"] == "FR-T")
    assert u["readings"] == 7 * 96


@pytest.mark.parametrize("as_of,fires", [("2026-01-11T23:45-05:00", False),
                                         ("2026-01-11T23:40-05:00", False),
                                         ("2026-01-11T23:00-05:00", True),
                                         ("2026-01-11T12:00-05:00", True)])
def test_cc012_future_readings(as_of, fires):
    an = run(policy(as_of=as_of))
    assert bool(of(an, "CC012")) == fires


def test_cc012_future_text():
    f = of(run(policy(as_of="2026-01-11T22:00-05:00")), "CC012")[0]
    assert "timestamped after the export time 2026-01-11 22:00 -05:00" in f.text


def test_cc012_same_instant_different_value_is_an_overlap_not_a_duplicate():
    rows = series(4.5, 7).splitlines()
    rows.insert(200, rows[199].split(",")[0] + ",6.6")
    an = run(loggers={"TL-1": "\n".join(rows) + "\n"})
    assert of(an, "CC012") and not an.issues


# area, order and wording


def test_queue_order_puts_product_first():
    an = run(fridge=window(2, 10, 0, 11, 0, 9.0), extra={1: 9.0},
             cal=CAL_CSV.replace("SL-1,2026-01-01,365\n", ""))
    assert [f.rule for f in an.findings] == ["CC001", "CC011", "CC008"]


@pytest.mark.parametrize("rule", [r for r in RULES if r.startswith("CC")])
def test_rule_has_causes_and_a_next_step(rule):
    r = RULES[rule]
    assert r.causes and r.next_step and r.area in ("product", "equipment", "logger")


@pytest.mark.parametrize("rule", [r for r in RULES if RULES[r].area == "product"])
def test_product_rules_never_decide(rule):
    text = RULES[rule].next_step.lower()
    assert "discar" + "d" not in text and "destroy" not in text
    assert "review" in text or "compare" in text or "input" in text


def test_iso_helper_offsets():
    from datetime import datetime
    assert iso(datetime(2026, 3, 8, 3, 0), -240) == "2026-03-08T03:00-04:00"
    assert POLICY.excursion_min_minutes == 30
