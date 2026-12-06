"""The story finder works from the weekly figures alone: crafted series, then the demo."""

import re
from datetime import date, timedelta
from pathlib import Path

import pytest
from helpers import POLICY, demo_run, policy

from cold_chain import demo, story

MON = date(2026, 3, 2)


def wk(i):
    return MON + timedelta(weeks=i)


def weekly(pattern, mean0=4.6, mean1=6.0):
    """pattern: one list of excursion minutes per week."""
    n = len(pattern)
    return [{"week": wk(i), "excursions": list(p), "mean": mean0 if i < n // 2 else mean1}
            for i, p in enumerate(pattern)]


GROWING = [[]] * 8 + [[30], [40], [45, 50], [60], [70, 80], [90], [100, 120]]


def test_warming_found_with_start_week_and_lengths():
    s = story.warming("U", weekly(GROWING), POLICY)
    assert s["first_week"] == wk(8).isoformat() and s["weeks"] == 7 and s["share_pct"] == 100
    assert s["late_minutes"] > s["early_minutes"] and s["excursions"] == 10
    assert s["weeks_before_with"] == 0 and s["rule"] == "CC001"


def test_warming_quiet_when_excursions_do_not_grow():
    flat = [[]] * 8 + [[60, 60]] * 7
    assert story.warming("U", weekly(flat), POLICY) is None


def test_warming_quiet_when_too_few_weeks():
    assert story.warming("U", weekly([[]] * 8 + [[30], [60], [90]]), POLICY) is None


def test_warming_quiet_when_the_pattern_was_there_from_the_start():
    rows = [[30], [], [35], [40], [], [45]] + GROWING[8:]
    assert story.warming("U", weekly(rows), POLICY) is None


def test_warming_ignores_first_quiet_weeks():
    rows = [[50], [20]] + [[]] * 6 + GROWING[8:]
    s = story.warming("U", weekly(rows), POLICY)
    assert s and s["first_week"] == wk(8).isoformat() and s["weeks_before_with"] == 2


def test_warming_share_follows_policy():
    rows = [[]] * 8 + [[30], [], [45], [], [70], [], [100], [120]]
    assert story.warming("U", weekly(rows), POLICY) is not None
    assert story.warming("U", weekly(rows), policy(min_share_pct=80)) is None


def test_warming_text_names_the_numbers():
    s = story.warming("U", weekly(GROWING), POLICY)
    assert "7 of the 7 weeks" in s["text"] and "0 of the 8 weeks before" in s["text"]
    assert "blame" not in s["text"].lower() and chr(0x2014) not in s["text"]


def cycles(base, last, weeks=14, per_week=7, turn=8):
    out = []
    for w in range(weeks):
        rec = base if w < turn else last
        for k in range(per_week):
            out.append((wk(w) + timedelta(days=k), -15.0, rec + (k % 3)))
    return out


def test_defrost_found():
    s = story.defrost("Z", cycles(30, 80), POLICY)
    assert s["first_week"] == wk(8).isoformat() and s["base_minutes"] < 35
    assert s["last_minutes"] > 75 and s["slow_after"] == s["cycles_after"] == 42
    assert s["slow_before"] == 0


@pytest.mark.parametrize("last", [30, 40, 44])
def test_defrost_quiet_without_a_big_change(last):
    assert story.defrost("Z", cycles(30, last), POLICY) is None


def test_defrost_quiet_with_too_few_weeks():
    assert story.defrost("Z", cycles(30, 80, weeks=10, turn=6), POLICY) is None


def test_defrost_quiet_when_recovery_falls():
    assert story.defrost("Z", cycles(80, 30), POLICY) is None


def ships(hot_weeks, weeks=20, per_week=4):
    out = []
    for w in range(weeks):
        for k in range(per_week):
            hot = w in hot_weeks and k < 3
            out.append((wk(w) + timedelta(days=k), hot, 8.5 if hot else 5.0))
    return out


def test_lane_window_found():
    s = story.lane("L", ships(range(10, 15)), POLICY)
    assert s["first_week"] == wk(10).isoformat() and s["last_week"] == wk(14).isoformat()
    assert s["with"] == 15 and s["shipments"] == 20 and s["with_outside"] == 0
    assert s["mean_inside"] > s["mean_outside"]


def test_lane_quiet_when_spread_out():
    assert story.lane("L", ships({4, 9, 14, 19}), POLICY) is None


def test_lane_quiet_when_nothing_happens():
    assert story.lane("L", ships(set()), POLICY) is None


def test_lane_quiet_when_only_in_the_first_weeks():
    assert story.lane("L", ships({0, 1, 2}), POLICY) is None


def test_find_stories_orders_by_kind():
    out = story.find_stories({"U": weekly(GROWING)}, {"Z": cycles(30, 80)},
                             {"L": ships(range(10, 15))}, POLICY)
    assert [s["kind"] for s in out] == ["warming", "defrost", "lane"]


# the demo


def test_demo_finds_the_three_planted_stories():
    _, an = demo_run()
    got = {(s["kind"], s["unit"]) for s in an.stories}
    assert ("warming", demo.WARM_UNIT) in got and ("defrost", demo.SLOW_UNIT) in got
    assert ("lane", demo.WARM_LANE) in got


def test_demo_story_weeks_match_the_planted_dates():
    _, an = demo_run()
    by = {(s["kind"], s["unit"]): s for s in an.stories}
    warm = date.fromisoformat(by["warming", demo.WARM_UNIT]["first_week"])
    assert demo.WARM_FROM <= warm <= demo.WARM_FROM + timedelta(weeks=5)
    slow = date.fromisoformat(by["defrost", demo.SLOW_UNIT]["first_week"])
    assert demo.SLOW_FROM <= slow <= demo.SLOW_FROM + timedelta(weeks=8)
    ln = by["lane", demo.WARM_LANE]
    a, b = demo.SUMMER
    assert a - timedelta(days=7) <= date.fromisoformat(ln["first_day"]) <= b
    assert a <= date.fromisoformat(ln["last_day"]) <= b + timedelta(days=7)


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_planted_stories_found_for_other_seeds(seed):
    _, an = demo_run(seed)
    got = {(s["kind"], s["unit"]) for s in an.stories}
    assert {("warming", demo.WARM_UNIT), ("defrost", demo.SLOW_UNIT),
            ("lane", demo.WARM_LANE)} <= got


def test_unplanted_units_are_quiet_in_the_demo():
    _, an = demo_run()
    planted = {demo.WARM_UNIT, demo.SLOW_UNIT, demo.WARM_LANE}
    assert not [s for s in an.stories if s["unit"] not in planted]


def test_story_module_has_no_names_or_dates():
    src = Path(story.__file__).read_text(encoding="utf-8")
    names = [u[0] for u in demo.UNITS] + [u[7] for u in demo.UNITS if u[7]]
    assert not [n for n in names if n in src]
    assert not re.search(r"20\d\d-\d\d-\d\d", src)
    assert "demo" not in src.replace("demonstr", "")


def test_story_input_is_built_from_findings_and_weeks_only():
    _, an = demo_run()
    for rows in an.weekly.values():
        assert set(rows[0]) >= {"week", "excursions", "mean"}
