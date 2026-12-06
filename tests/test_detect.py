"""The plain detectors, one function at a time, on hand-built readings."""

import math
from datetime import UTC, date, datetime, timedelta, timezone

import pytest

from cold_chain import detect
from cold_chain.model import Reading

EST = timezone(timedelta(hours=-5))
T0 = datetime(2026, 1, 5, 0, 0, tzinfo=EST)


def pts(values, step=15, start=T0, skip=()):
    out = []
    for i, v in enumerate(values):
        if i in skip:
            continue
        dt = start + timedelta(minutes=step * i)
        out.append(Reading(dt.timestamp() / 60, dt, v, i + 2))
    return out


# mean kinetic temperature


def test_mkt_two_readings_by_hand():
    # T = 293.15 K and 303.15 K; dH/R = 10,000 K.
    # exp(-10000/293.15) = exp(-34.1122) = 1.528e-15; exp(-10000/303.15) = exp(-32.9870)
    # = 4.708e-15; mean 3.118e-15; -ln = 33.401; 10000 / 33.401 = 299.41 K = 26.26 C.
    a, b = math.exp(-10000 / 293.15), math.exp(-10000 / 303.15)
    assert a == pytest.approx(1.528e-15, rel=1e-3) and b == pytest.approx(4.708e-15, rel=1e-3)
    assert detect.mkt([20, 30]) == pytest.approx(26.2599, abs=1e-3)


@pytest.mark.parametrize("temps,expected", [
    ([20, 30], 26.2599), ([2, 8], 5.5364), ([5, 5, 5, 15], 8.7859), ([-20, -10], -13.363),
    ([25, 25, 25, 40], 31.2751), ([4] * 9 + [12], 5.2455)])
def test_mkt_hand_computed_values(temps, expected):
    assert detect.mkt(temps) == pytest.approx(expected, abs=1e-3)


@pytest.mark.parametrize("t", [-80.0, -20.0, 0.0, 2.0, 5.0, 8.0, 25.0, 40.0])
def test_mkt_of_a_constant_is_that_constant(t):
    assert detect.mkt([t] * 50) == pytest.approx(t, abs=1e-9)


@pytest.mark.parametrize("temps", [[2, 8], [0, 10, 5], [3, 3, 9], [-25, -10], [4, 5, 6, 12]])
def test_mkt_lies_between_mean_and_max(temps):
    m = detect.mkt(temps)
    assert sum(temps) / len(temps) <= m + 1e-9 and m <= max(temps)


@pytest.mark.parametrize("ea,expected", [(60.0, 25.9075), (83.144, 26.2599), (120.0, 26.7668)])
def test_mkt_activation_energy_is_configurable(ea, expected):
    assert detect.mkt([20, 30], ea) == pytest.approx(expected, abs=1e-3)


def test_mkt_higher_activation_energy_weights_warm_readings_more():
    assert detect.mkt([2, 8], 60) < detect.mkt([2, 8], 83.144) < detect.mkt([2, 8], 150)


def test_mkt_default_ratio_is_ten_thousand_kelvin():
    assert 83.144 * 1000 / detect.R_J_PER_MOL_K == pytest.approx(10000)


def test_mkt_order_does_not_matter():
    assert detect.mkt([1, 9, 4, 7]) == pytest.approx(detect.mkt([9, 7, 4, 1]))


def test_mkt_needs_readings():
    with pytest.raises(ValueError):
        detect.mkt([])


# weights, intervals and runs


def test_interval_is_the_median_step():
    assert detect.interval(pts([1, 2, 3, 4, 5])) == 15
    assert detect.interval(pts([1, 2, 3], step=10)) == 10
    assert detect.interval(pts([1])) == 15 and detect.interval([], 10.0) == 10.0


def test_weights_until_next_reading_and_one_interval_across_a_gap():
    p = pts([1, 2, 3, 4, 5, 6], skip={2, 3, 4})  # 0, 15, then 75
    assert detect.weights(p, 15, 45) == [15, 15, 15]
    assert detect.weights(p, 15, 60) == [15, 60, 15]
    p = pts([1, 2, 3, 4], skip={1})  # 0, 30, 45
    assert detect.weights(p, 15, 60) == [30, 15, 15]


def test_weights_stop_caps_the_last_reading():
    p = pts([1, 2, 3])
    assert detect.weights(p, 15, 60, stop=p[-1].t + 5) == [15, 15, 5]
    assert detect.weights(p, 15, 60, stop=p[-1].t - 5) == [15, 10, 0]


def test_runs_break_at_gaps():
    p = pts([9, 9, 9, 9, 1, 9], skip={2})
    w = detect.weights(p, 15, 60)
    assert detect.runs(p, w, lambda r: r.temp > 8, 20) == [(0, 1), (2, 2), (4, 4)]
    assert detect.runs(p, w, lambda r: r.temp > 8, 60) == [(0, 2), (4, 4)]


# excursions


@pytest.mark.parametrize("n,minutes", [(1, 15), (2, 30), (3, 45), (8, 120)])
def test_excursion_length_is_first_out_to_first_back(n, minutes):
    p = pts([5] * 3 + [9] * n + [5] * 3)
    w = detect.weights(p, 15, 60)
    (e,) = detect.excursions(p, w, 2, 8, "high", 60)
    assert e.minutes == minutes and e.readings == n and e.start == p[3].t


def test_excursion_at_end_of_file_adds_one_interval():
    p = pts([5, 5, 9, 9])
    (e,) = detect.excursions(p, detect.weights(p, 15, 60), 2, 8, "high", 60)
    assert e.minutes == 30


def test_excursion_minimum_filters():
    p = pts([5, 9, 5, 9, 9, 5])
    w = detect.weights(p, 15, 60)
    assert [e.minutes for e in detect.excursions(p, w, 2, 8, "high", 60, 30)] == [30]
    assert len(detect.excursions(p, w, 2, 8, "high", 60, 0)) == 2


def test_excursion_rejoins_a_short_return_to_range():
    p = pts([5, 9, 9, 5, 10, 9, 5])
    w = detect.weights(p, 15, 60)
    assert len(detect.excursions(p, w, 2, 8, "high", 60, 0)) == 2
    (e,) = detect.excursions(p, w, 2, 8, "high", 60, 0, rejoin=30)
    assert e.minutes == 60 and e.end - e.start == 75 and e.peak == 10
    assert e.spans == [(p[1].t, p[3].t), (p[4].t, p[6].t)] and e.readings == 4
    assert e.degree_minutes == pytest.approx((1 + 1 + 2 + 1) * 15)


def test_excursion_does_not_rejoin_across_a_gap():
    p = pts([5, 9, 5, 5, 5, 5, 5, 9, 5], skip={2, 3, 4, 5, 6})
    w = detect.weights(p, 15, 60)
    assert len(detect.excursions(p, w, 2, 8, "high", 60, 0, rejoin=120)) == 2


def test_excursion_minimum_needs_one_long_run_when_rejoined():
    p = pts([5, 9, 5, 9, 5])
    w = detect.weights(p, 15, 60)
    assert detect.excursions(p, w, 2, 8, "high", 60, 30, rejoin=30) == []
    p = pts([5, 9, 9, 5, 9, 5])
    (e,) = detect.excursions(p, detect.weights(p, 15, 60), 2, 8, "high", 60, 30, rejoin=30)
    assert e.minutes == 45 and e.end - e.start == 60


def test_excursion_degree_minutes_and_peak():
    p = pts([5, 8.5, 10, 9, 5])
    (e,) = detect.excursions(p, detect.weights(p, 15, 60), 2, 8, "high", 60)
    assert e.peak == 10 and e.degree_minutes == pytest.approx((0.5 + 2 + 1) * 15)


def test_low_excursion_peak_is_the_lowest():
    p = pts([5, 1.5, 0.5, 1.9, 5])
    (e,) = detect.excursions(p, detect.weights(p, 15, 60), 2, 8, "low", 60)
    assert e.peak == 0.5 and e.degree_minutes == pytest.approx((0.5 + 1.5 + 0.1) * 15)


@pytest.mark.parametrize("v,out", [(8.0, False), (8.05, True), (2.0, False), (1.95, True)])
def test_limits_are_inclusive(v, out):
    p = pts([5, v, 5])
    w = detect.weights(p, 15, 60)
    assert bool(detect.out_of_range(p, w, 2, 8)) == out


def test_by_day_splits_on_local_date():
    p = pts([9] * 8, start=T0.replace(hour=23))
    days = detect.by_day(detect.out_of_range(p, detect.weights(p, 15, 60), 2, 8))
    assert days == {date(2026, 1, 5): 60, date(2026, 1, 6): 60}


# gaps, flatlines, spikes, defrost


@pytest.mark.parametrize("missing,found", [(0, 0), (1, 0), (2, 0), (3, 0), (4, 1), (20, 1)])
def test_gaps(missing, found):
    p = pts([5] * 40, skip=set(range(10, 10 + missing)))
    assert len(detect.gaps(p, 60)) == found


def test_gap_minutes_are_between_neighbours():
    p = pts([5] * 30, skip=set(range(10, 20)))
    ((a, b, m),) = detect.gaps(p, 60)
    assert m == 165 and a.line == 11 and b.line == 22


@pytest.mark.parametrize("n,found", [(5, 0), (16, 0), (17, 1), (30, 1)])
def test_flatline_needs_min_minutes(n, found):
    p = pts([4.1, 4.3] + [4.4] * n + [4.6, 4.2])
    assert len(detect.flatlines(p, 240, 60)) == found


def test_flatline_breaks_at_a_gap():
    p = pts([4.4] * 30, skip={10, 11, 12, 13, 14})
    assert len(detect.flatlines(p, 240, 120)) == 1
    assert len(detect.flatlines(p, 240, 60)) == 0


def test_spike_found_and_left_out_when_skipped():
    p = pts([5, 5.1, 8.2, 5.2, 5.0, 5.1])
    (s,) = detect.spikes(p, 2, 45, 60)
    assert s[0] is p[1] and s[2] == p[3].t
    assert detect.spikes(p, 2, 45, 60, [(p[2].t, p[2].t)]) == []


def test_spike_needs_recovery():
    p = pts([5, 5.1, 8.2, 8.0, 7.9, 7.8, 7.7])
    assert detect.spikes(p, 2, 45, 60) == []


def test_spike_across_a_gap_is_not_a_spike():
    p = pts([5, 5.1, 8.2, 5.2, 5.0], skip={1})
    assert detect.spikes(p, 2, 45, 20) == []


def _freezer(shape, at=20):
    base = [-20 + 0.1 * (i % 3) for i in range(60)]
    base[at:at + len(shape)] = shape
    return pts(base)


def test_defrost_cycle_found_with_start_peak_end():
    p = _freezer([-14, -16, -19.5])
    (c,) = detect.defrost_cycles(p, 4, 1.5, 60)
    assert c.start == p[19].t and c.peak_t == p[20].t and c.end == p[22].t
    assert c.recovered and c.minutes == 45 and c.recovery == 30 and c.peak == -14


def test_slow_defrost_recovery():
    p = _freezer([-14, -15, -16, -17, -17.5, -18, -18.4])
    (c,) = detect.defrost_cycles(p, 4, 1.5, 60)
    assert c.recovery == 90 and c.minutes == 105


def test_small_rise_is_not_a_defrost():
    assert detect.defrost_cycles(_freezer([-17, -19]), 4, 1.5, 60) == []


def test_defrost_needs_history():
    p = _freezer([-14, -19.8], at=2)
    assert detect.defrost_cycles(p, 4, 1.5, 60) == []


def test_unrecovered_defrost_is_marked():
    p = pts([-20 + 0.1 * (i % 3) for i in range(20)] + [-12] * 40)
    (c,) = detect.defrost_cycles(p, 4, 1.5, 60, longest=120)
    assert not c.recovered


# ordering, clock steps, spans


def test_ordered_drops_readings_behind():
    p = pts([1, 2, 3, 4])
    q = [p[0], p[1], p[2], p[1], p[3]]
    kept, back = detect.ordered(q)
    assert kept == [p[0], p[1], p[2], p[3]] and back == [(p[1], 15)]


def test_clock_steps_counts_each_step():
    p = pts([1, 2, 3, 4, 5])
    q = [p[0], p[1], p[2], p[0], p[1], p[3], p[4]]
    assert [m for _, m in detect.clock_steps(q)] == [30]


@pytest.mark.parametrize("spans,total", [
    ([], 0), ([(0, 10)], 10), ([(0, 10), (5, 15)], 15), ([(0, 10), (10, 20)], 20),
    ([(0, 10), (20, 30)], 20), ([(0, 30), (5, 10), (12, 14)], 30), ([(5, 5)], 0),
    ([(10, 20), (0, 5), (4, 11)], 20)])
def test_union(spans, total):
    assert detect.union(spans) == total


def test_merged_sorts_and_joins():
    assert detect.merged([(10, 20), (0, 5), (4, 11)]) == [(0, 20)]


def test_at_keeps_the_offset():
    dt = detect.at(T0.timestamp() / 60 + 90, T0)
    assert dt.utcoffset() == timedelta(hours=-5) and dt.hour == 1 and dt.minute == 30


def test_stamp_formats_with_offset():
    assert detect.stamp(T0) == "2026-01-05 00:00 -05:00"
    assert detect.stamp(datetime(2026, 7, 1, 12, 5, tzinfo=UTC)) == "2026-07-01 12:05 +00:00"
    assert detect.stamp(None) == "-"


@pytest.mark.parametrize("d,monday", [(date(2026, 1, 5), date(2026, 1, 5)),
                                      (date(2026, 1, 11), date(2026, 1, 5)),
                                      (date(2026, 3, 8), date(2026, 3, 2))])
def test_week_of(d, monday):
    assert detect.week_of(d) == monday
