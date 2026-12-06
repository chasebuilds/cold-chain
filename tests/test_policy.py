"""Policy TOML: defaults, validation, the synthetic flag and the organisation name."""

import pytest

from cold_chain.policy import (
    POLICY_TOML,
    THRESHOLD_KEYS,
    Policy,
    PolicyError,
    default_policy,
    load_policy,
    parse_as_of,
    parse_policy,
)


def test_built_in_policy_matches_dataclass_defaults():
    assert default_policy() == Policy()


def test_built_in_policy_is_for_real_data():
    p = default_policy()
    assert p.synthetic is False and p.organisation == "Your organisation" and p.as_of is None


@pytest.mark.parametrize("key", THRESHOLD_KEYS)
def test_every_threshold_is_in_the_toml(key):
    assert f"\n{key} = " in POLICY_TOML


@pytest.mark.parametrize("key", THRESHOLD_KEYS)
def test_every_threshold_can_be_set(key):
    p = parse_policy(f"[thresholds]\n{key} = 7\n")
    assert getattr(p, key) == 7


@pytest.mark.parametrize("key", THRESHOLD_KEYS)
def test_thresholds_reject_text(key):
    with pytest.raises(PolicyError, match="expected a number"):
        parse_policy(f'[thresholds]\n{key} = "7"\n')


@pytest.mark.parametrize("key", THRESHOLD_KEYS)
def test_thresholds_reject_negative(key):
    with pytest.raises(PolicyError):
        parse_policy(f"[thresholds]\n{key} = -1\n")


@pytest.mark.parametrize("key", ["excursion_min_minutes", "gap_minutes", "spike_rise_c",
                                 "activation_energy_kj_mol", "flatline_minutes"])
def test_thresholds_reject_zero(key):
    with pytest.raises(PolicyError, match="above zero"):
        parse_policy(f"[thresholds]\n{key} = 0\n")


@pytest.mark.parametrize("key", ["mkt_margin_c", "calibration_due_days", "transit_slack_pct",
                                 "clock_tolerance_minutes"])
def test_thresholds_allow_zero(key):
    assert getattr(parse_policy(f"[thresholds]\n{key} = 0\n"), key) == 0


@pytest.mark.parametrize("key", ["spikes_per_day", "spike_days_per_week",
                                 "defrost_slow_per_week", "calibration_due_days"])
def test_whole_number_thresholds(key):
    with pytest.raises(PolicyError, match="whole number"):
        parse_policy(f"[thresholds]\n{key} = 2.5\n")


def test_booleans_are_not_numbers():
    with pytest.raises(PolicyError):
        parse_policy("[thresholds]\ngap_minutes = true\n")


@pytest.mark.parametrize("text,msg", [
    ("colour = 1\n", "unknown policy key"), ("[thresholds]\nmystery = 1\n", "unknown threshold"),
    ("[story]\nmystery = 1\n", "unknown story setting"), ("name = \n", "not valid TOML"),
    ('name = ""\n', "expected text"), ("organisation = 3\n", "expected text"),
    ('synthetic = "yes"\n', "true or false"), ('as_of = "2026-07-27T09:00"\n', "UTC offset"),
    ('as_of = "soon"\n', "not an ISO 8601"), ("as_of = 5\n", "with its UTC offset"),
    ("[story]\nmin_share_pct = 150\n", "at most 100"), ("[story]\nmin_weeks = 1.5\n",
                                                         "whole number"),
    ("[thresholds]\ntransit_slack_pct = 5000\n", "at most 1000")])
def test_policy_errors(text, msg):
    with pytest.raises(PolicyError, match=msg):
        parse_policy(text)


def test_synthetic_and_organisation():
    p = parse_policy('organisation = "Example Org"\nsynthetic = true\n')
    assert p.organisation == "Example Org" and p.synthetic is True


@pytest.mark.parametrize("v", ['"2026-07-27T09:00-04:00"', "2026-07-27T09:00:00-04:00"])
def test_as_of_string_or_toml_datetime(v):
    p = parse_policy(f"as_of = {v}\n")
    assert p.as_of.isoformat().startswith("2026-07-27T09:00") and p.as_of.utcoffset()


def test_parse_as_of_needs_offset():
    with pytest.raises(PolicyError):
        parse_as_of("2026-07-27T09:00")


@pytest.mark.parametrize("key,v", [("quiet_weeks", 2), ("min_weeks", 6), ("min_share_pct", 70)])
def test_story_settings(key, v):
    assert getattr(parse_policy(f"[story]\n{key} = {v}\n"), key) == v


def test_load_policy_file(tmp_path):
    p = tmp_path / "p.toml"
    p.write_text("[thresholds]\ngap_minutes = 90\n", encoding="utf-8")
    assert load_policy(p).gap_minutes == 90 and load_policy(None) == default_policy()
    with pytest.raises(PolicyError, match="not found"):
        load_policy(tmp_path / "none.toml")


def test_policy_text_has_no_em_dash_and_says_not_a_standard():
    assert chr(0x2014) not in POLICY_TOML and "not a standard" in POLICY_TOML


def test_default_activation_energy():
    assert default_policy().activation_energy_kj_mol == 83.144
