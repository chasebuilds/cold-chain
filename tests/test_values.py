"""Number formatting: never a negative zero, durations as hours and minutes."""

import pytest

from cold_chain.values import duration, fixed, num, pct, plain, plural, spell, temp


@pytest.mark.parametrize("x,d,s", [(0.0, 1, "0.0"), (-0.0, 1, "0.0"), (-0.04, 1, "0.0"),
                                   (-0.05, 1, "-0.1"), (-0.004, 2, "0.00"), (1234.5, 1, "1,234.5"),
                                   (-1234.5, 0, "-1,234"), (2.25, 1, "2.2"), (-3, 0, "-3"),
                                   (0.4, 0, "0"), (-0.4, 0, "0")])
def test_num(x, d, s):
    assert num(x, d) == s


@pytest.mark.parametrize("x,s", [(None, "-"), (4.5, "4.5 C"), (-0.01, "0.0 C"), (-20, "-20.0 C")])
def test_temp(x, s):
    assert temp(x) == s


@pytest.mark.parametrize("x,v", [(-0.001, 0.0), (1.005, 1.0), (2.345, 2.35), (-2.3449, -2.34)])
def test_fixed(x, v):
    assert fixed(x) == v and str(fixed(-0.0001)) == "0.0"


@pytest.mark.parametrize("x,s", [(1234.56, "1234.6"), (-0.01, "0.0"), (12.0, "12.0")])
def test_plain(x, s):
    assert plain(x) == s


@pytest.mark.parametrize("m,s", [(0, "0 min"), (15, "15 min"), (59.4, "59 min"), (59.5, "1 h"),
                                 (60, "1 h"), (95, "1 h 35 min"), (1440, "24 h"),
                                 (6285, "104 h 45 min"), (60000, "1,000 h"), (-5, "0 min")])
def test_duration(m, s):
    assert duration(m) == s


def test_pct_and_plural_and_spell():
    assert pct(1, 4) == 25 and pct(1, 0) == 0
    assert plural(1, "day") == "1 day" and plural(2, "day") == "2 days"
    assert plural(2, "story", "stories") == "2 stories" and plural(1200, "reading") == \
        "1,200 readings"
    assert spell(0) == "zero" and spell(4) == "four" and spell(10) == "ten" and spell(11) == "11"
