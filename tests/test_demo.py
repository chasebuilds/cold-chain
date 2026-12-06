"""The generator: deterministic, realistic noise, planted behaviour present in the files."""

import statistics
from datetime import date, datetime, timedelta

import pytest
from helpers import demo_run

from cold_chain import demo
from cold_chain.loader import load_text
from cold_chain.policy import parse_policy

D, AN = demo_run()
INP = AN.inputs


def readings(unit):
    return INP.loggers[INP.units[unit].logger].readings


def test_deterministic():
    a, b = demo.generate(), demo.generate()
    assert a == b


def test_other_seed_differs():
    assert demo.generate(1).loggers != D.loggers


def test_units_and_lanes():
    kinds = [u[1] for u in demo.UNITS]
    assert kinds.count("fridge") == 2 and kinds.count("freezer") == 2
    assert kinds.count("cooler") == 1 and kinds.count("lane") == 3


def test_ranges():
    for u in INP.storage:
        if u.kind == "freezer":
            assert (u.low, u.high) == (-25, -15)
        else:
            assert (u.low, u.high) == (2, 8)


def test_policy_is_synthetic_with_export_time():
    p = parse_policy(D.policy)
    assert p.synthetic and p.organisation == demo.ORGANISATION
    assert p.as_of == datetime.fromisoformat(demo.AS_OF)


def test_window():
    t = AN.totals
    assert t["start"] == demo.START.isoformat() and t["end"] == "2026-07-27"


def test_every_storage_logger_reads_every_fifteen_minutes():
    for u in INP.storage:
        pts = readings(u.id)
        steps = [b.t - a.t for a, b in zip(pts, pts[1:], strict=False) if b.t > a.t]
        assert statistics.median(steps) == demo.STEP


@pytest.mark.parametrize("unit", ["FR-1", "FR-2", "FZ-1", "FZ-2", "WC-1"])
def test_readings_move(unit):
    temps = [p.temp for p in readings(unit)]
    assert len(set(temps)) > 40 and statistics.pstdev(temps) > 0.3


@pytest.mark.parametrize("unit", ["FR-1", "FR-2", "WC-1"])
def test_fridges_sit_mostly_in_range(unit):
    pts = readings(unit)
    inside = sum(1 for p in pts if 2 <= p.temp <= 8)
    assert inside / len(pts) > 0.95


@pytest.mark.parametrize("unit", ["FZ-1", "FZ-2"])
def test_freezers_sit_mostly_in_range(unit):
    pts = readings(unit)
    inside = sum(1 for p in pts if -25 <= p.temp <= -15)
    assert inside / len(pts) > 0.97


def test_dst_change_in_the_files():
    text = D.loggers["TL-2041"]
    assert "2026-03-08T01:45-05:00" in text and "2026-03-08T03:00-04:00" in text
    assert "2026-03-08T02:00" not in text


def test_some_readings_are_dropped_but_not_many():
    pts = readings("FR-2")
    expected = (pts[-1].t - pts[0].t) / demo.STEP + 1
    missing = expected - len(pts)
    assert 0 < missing < expected * 0.03


def test_weekends_are_quieter_on_fridges():
    by = {True: [], False: []}
    for p in readings("FR-2"):
        if 9 <= p.local.hour < 17:
            by[p.local.weekday() >= 5].append(p.temp)
    assert statistics.pstdev(by[False]) > statistics.pstdev(by[True])


def test_drift_unit_clock_steps_back():
    pts = readings(demo.DRIFT_UNIT)
    backs = sum(1 for a, b in zip(pts, pts[1:], strict=False) if b.t < a.t)
    assert backs == len(demo.RESYNCS)


def test_drift_unit_last_reading_after_the_export():
    last = readings(demo.DRIFT_UNIT)[-1].t
    assert last > datetime.fromisoformat(demo.AS_OF).timestamp() / 60 + 5


def test_flatline_planted():
    uid, a, b = demo.FLATLINE
    vals = {p.temp for p in readings(uid) if a <= p.local.replace(tzinfo=None) <= b}
    assert len(vals) == 1


def test_outage_planted():
    uid, a, b = demo.OUTAGE
    assert not [p for p in readings(uid) if a < p.local.replace(tzinfo=None) < b]


def test_planted_data_errors():
    assert sorted(i.rule for i in INP.issues) == ["DQ001", "DQ001", "DQ002", "DQ002", "DQ003",
                                                  "DQ003"]


def test_shipments_use_every_shipping_logger():
    assert {s.logger for s in INP.shipments} == set(demo.SHIP_LOGGERS)


def test_shipments_per_lane():
    per = {}
    for s in INP.shipments:
        per[s.lane] = per.get(s.lane, 0) + 1
    assert set(per) == {"LN-1", "LN-2", "LN-3"} and all(n > 30 for n in per.values())


def test_some_shipments_are_delayed():
    assert AN.totals["rule_counts"]["CC011"] >= 2


def test_calibration_planted():
    cc8 = sorted(f.logger for f in AN.findings if f.rule == "CC008")
    assert cc8 == ["SL-04", "TL-2042", "TL-4061"]


def test_warm_unit_mean_rises_after_the_planted_date():
    pts = readings(demo.WARM_UNIT)
    before = [p.temp for p in pts if p.local.date() < demo.WARM_FROM]
    late = [p.temp for p in pts if p.local.date() >= date(2026, 7, 1)]
    assert statistics.fmean(late) > statistics.fmean(before) + 1


def test_other_fridge_does_not_warm():
    pts = readings("FR-2")
    a = [p.temp for p in pts if p.local.date() < demo.WARM_FROM]
    b = [p.temp for p in pts if p.local.date() >= date(2026, 7, 1)]
    assert abs(statistics.fmean(b) - statistics.fmean(a)) < 0.5


def test_noise_fires_a_little():
    c = AN.totals["rule_counts"]
    others = [f for f in AN.findings if f.rule == "CC001" and f.unit != demo.WARM_UNIT]
    assert 0 < len(others) < 30
    assert c["CC003"] > 0


def test_noise_rules_fire_without_exact_counts():
    c = AN.totals["rule_counts"]
    assert c["CC001"] > 20 and c["CC010"] >= 5 and c["CC006"] >= 3


def test_lane_summer_shipments_are_warmer():
    by = {True: [], False: []}
    a, b = demo.SUMMER
    for s in AN.shipments:
        if s["lane"] == demo.WARM_LANE and s.get("mean") is not None:
            d = s["departed"].date()
            by[a <= d <= b].append(s["mean"])
    assert statistics.fmean(by[True]) > statistics.fmean(by[False]) + 1


def test_text_round_trip():
    again = load_text(*D.texts())
    assert len(again.loggers) == len(INP.loggers) and again.issues == INP.issues


def test_write_demo_inputs_only(tmp_path):
    files = demo.write_demo(tmp_path, inputs_only=True)
    assert len(files) == 4 + len(D.loggers)
    assert not (tmp_path / "out").exists()


def test_iso_helper_keeps_offsets():
    t = datetime(2026, 3, 8, 8, 0, tzinfo=demo.UTC).timestamp() / 60
    assert demo.iso(t).endswith("-04:00") and demo.iso(t - 120).endswith("-05:00")
    assert demo.iso(t - 60) == "2026-03-08T03:00-04:00"
    assert demo.iso(t - 120) == "2026-03-08T01:00-05:00"


@pytest.mark.parametrize("v,s", [(0.0, "0.0"), (-0.04, "0.0"), (-21.46, "-21.5"), (4.25, "4.2")])
def test_fmt_has_no_negative_zero(v, s):
    assert demo.fmt(v) in (s, s.replace(".2", ".3"))


def test_offset_minutes_across_the_change():
    before = (demo.DST_UTC - timedelta(minutes=1)).timestamp() / 60
    assert demo.offset_minutes(before) == -300
    assert demo.offset_minutes(demo.DST_UTC.timestamp() / 60) == -240
