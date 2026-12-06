"""README claims are backed by real output: demo numbers, stories, counts and the rule table."""

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
from helpers import demo_run

from cold_chain import demo
from cold_chain.loader import FILES
from cold_chain.model import CALIBRATION_COLUMNS, LOGGER_COLUMNS, SHIPMENT_COLUMNS, UNIT_COLUMNS
from cold_chain.policy import THRESHOLD_KEYS, default_policy
from cold_chain.rules import RULES
from cold_chain.values import duration, num

ROOT = Path(__file__).resolve().parents[1]
README = (ROOT / "README.md").read_text(encoding="utf-8")
FLAT = " ".join(README.split())
POLICY = default_policy()
D, AN = demo_run()
T = AN.totals
STORY = {(s["kind"], s["unit"]): s for s in AN.stories}


def test_first_line():
    assert README.splitlines()[0] == "# cold-chain"


def test_badge_line_is_second_block():
    badge = README.split("\n\n")[1]
    assert badge.startswith("[![ci](https://github.com/chasebuilds/cold-chain/actions/"
                            "workflows/ci.yml/badge.svg)](https://github.com/chasebuilds/"
                            "cold-chain/actions)")


def test_top_section_order():
    order = ["**Who it's for:**", "**All data in this repository is synthetic.**",
             "**This is a review queue, not a verdict.**",
             "![Overview of the cold-chain report, light theme](docs/overview-light.png)",
             "(docs/units-dark.png)",
             "[Live example report](https://chasebuilds.github.io/cold-chain/"
             "example-report.html)", "## What it answers"]
    at = [README.index(s) for s in order]
    assert at == sorted(at)


def test_who_its_for():
    who = README.split("**Who it's for:**")[1].split("\n\n")[0].lower()
    assert "pharmacist" in who and "qa lead" in who and "review before use" in who


@pytest.mark.parametrize("name", ["hvac-fdd", "supply-par"])
def test_related_repo_links(name):
    assert f"[{name}](https://chasebuilds.github.io/{name}/example-report.html)" in README


def test_framing():
    assert "A finding is a pattern in the logger data with likely causes to check" in FLAT
    assert "modeled on USP <1079>; nothing here claims compliance with it" in FLAT
    assert "the pharmacist or QA lead under their own SOP and the manufacturer's stability data" \
        in FLAT


def test_usp_always_with_modeled_on():
    for m in re.finditer(r"USP", FLAT):
        assert "modeled on" in FLAT[max(m.start() - 20, 0):m.start()].lower()


def test_fictional_org_and_units():
    assert "Synthetic Cold Chain Co. (fictional)" in FLAT
    assert ("two pharmacy fridges in two branch pharmacies, two freezers and a walk-in cooler "
            "at a central depot, and three shipping lanes") in FLAT


def test_synthetic_flag_explained():
    assert "`synthetic = true`" in FLAT and "says `false`" in FLAT


def test_window_claim():
    assert (f"{T['days']} days from {T['start']} to {T['end']}, {T['units']} storage units and "
            f"{T['lanes']} lanes with {T['shipments']} shipments, with the daylight saving "
            f"change on {demo.DST_DAY} inside the window") in FLAT


def test_rows_claim():
    assert (f"{T['rows_read']:,} logger rows read from {T['loggers']} loggers; "
            f"{T['data_issues']} rows have a data-quality error") in FLAT
    assert T["rows_read"] - T["readings"] == T["data_issues"]


def test_data_quality_claim():
    assert dict(demo.PLANTED_DQ) == {"DQ001": 2, "DQ002": 2, "DQ003": 2}
    assert "two unreadable timestamps, two logger error values (`ERR` and `-999.0`) and two " \
        "duplicate rows" in FLAT
    texts = " ".join(i.text for i in AN.issues)
    assert "'ERR'" in texts and "'-999.0'" in texts


def test_findings_claim():
    a = T["by_area"]
    assert (f"{T['findings']} findings ({a['product']} product, {a['equipment']} equipment, "
            f"{a['logger']} logger), product first") in FLAT


def test_top_of_queue_claim():
    f = AN.findings[0]
    assert f.unit == "LN-2" and f.rule == "CC010"
    assert (f"the longest out of range for {duration(f.minutes)} with a peak of "
            f"{num(f.peak, 1)} C") in FLAT
    assert max(x.minutes for x in AN.findings if x.rule == "CC010") == f.minutes


def test_excursion_claim():
    assert (f"{T['excursions']} storage excursions with a run of at least 30 min "
            f"({T['excursions_high']} above range, {T['excursions_low']} below) on "
            f"{T['units_with_excursions']} units and {T['excursion_days']} unit-days, "
            f"{duration(T['excursion_minutes'])} out of range in total; "
            f"{T['shipments_with_excursion']} of {T['shipments']} shipments") in FLAT


def test_rejoin_claim():
    from dataclasses import replace

    from cold_chain.analysis import analyze
    from cold_chain.loader import load_text
    from cold_chain.policy import parse_policy
    assert POLICY.excursion_rejoin_minutes == 60
    assert "A return to range shorter than 60 min continues the same excursion" in FLAT
    split = analyze(load_text(*D.texts()),
                    replace(parse_policy(D.policy), excursion_rejoin_minutes=0)).totals
    assert split["excursions"] > T["excursions"]
    assert f"counted run by run, the same data gives {split['excursions']} excursions" in FLAT
    per_day = {}
    for f in AN.findings:
        if f.rule == "CC001" and f.unit == "FR-1":
            per_day[f.start.date()] = per_day.get(f.start.date(), 0) + 1
    assert max(per_day.values()) <= 2


def test_quiet_door_spike_claim():
    import collections
    from datetime import date

    from cold_chain import detect
    assert T["quiet_rules"] == ["CC005"]
    busy = {}
    for u in AN.inputs.storage:
        pts = detect.ordered(AN.inputs.loggers[u.logger].readings)[0]
        sp = detect.spikes(pts, POLICY.spike_rise_c, POLICY.spike_recover_minutes, 60)
        assert sp, u.id
        per = collections.Counter(s[0].local.date() for s in sp)
        busy[u.id] = [d for d, n in per.items() if n >= POLICY.spikes_per_day]
    assert len(busy["WC-1"]) == 5 and all(len(v) < 5 for k, v in busy.items() if k != "WC-1")
    assert "WC-1 has 5 days with 6 or more, but never two such days in one week" in FLAT
    fr = detect.ordered(AN.inputs.loggers["TL-2041"].readings)[0]
    pre = [p for p in fr if p.local.date() < date(2026, 6, 1)]
    runs = detect.excursions(pre, detect.weights(pre, 15, 60), 2, 8, "high", 60)
    assert len({p.local.date() for p in pre if p.temp > 8}) == 12
    assert max(p.temp for p in pre) == 11.0 and all(e.readings == 1 for e in runs)
    assert "reach 8 to 11 C on 12 days, each for one reading (15 min)" in FLAT


def test_flagged_claim():
    assert (f"{duration(T['flagged_minutes'])} of unit and shipment time with at least one "
            f"finding, deduplicated. Adding the findings one by one gives "
            f"{duration(T['flagged_sum'])}; {duration(T['flagged_overlap'])} of that") in FLAT
    assert T["flagged_sum"] - T["flagged_overlap"] == T["flagged_minutes"]


def test_mkt_claim():
    assert (f"{T['unit_months_mkt_above']} of {T['unit_months']} unit-months have an MKT above "
            f"range; the highest is {T['max_mkt_unit']} in {T['max_mkt_month']} at "
            f"{num(T['max_mkt'], 2)} C") in FLAT
    n = sum(1 for f in AN.findings if f.rule == "CC004")
    assert n == 6 and all(f.unit == "LN-2" for f in AN.findings if f.rule == "CC004")
    assert "Six LN-2 shipments have a transit MKT above 8 C" in FLAT


def test_story_count_claim():
    assert "It finds three, from the data alone" in FLAT and len(AN.stories) == 3


def test_warming_story_claim():
    s = STORY["warming", "FR-1"]
    assert (f"FR-1 runs warmer from the week of {s['first_week']}: above-range excursions in "
            f"{s['weeks']} of the {s['weeks_after']} weeks since ({s['share_pct']:.0f}%) against "
            f"{s['weeks_before_with']} of the {s['weeks_before']} weeks before, growing from "
            f"{num(s['early_minutes'], 0)} min on average to {num(s['late_minutes'], 0)} min, "
            f"while the weekly mean went from {num(s['mean_before'], 2)} C to "
            f"{num(s['mean_last'], 2)} C") in FLAT


def test_defrost_story_claim():
    s = STORY["defrost", "FZ-1"]
    assert (f"FZ-1 recovers more slowly after each defrost from the week of {s['first_week']}: "
            f"the median time from the defrost peak back to the level before went from "
            f"{num(s['base_minutes'], 0)} min to {num(s['last_minutes'], 0)} min, and "
            f"{s['slow_after']} of {s['cycles_after']} cycles took more than 60 min against "
            f"{s['slow_before']} of {s['cycles_before']} before") in FLAT


def test_lane_story_claim():
    s = STORY["lane", "LN-2"]
    assert (f"LN-2 shipments run out of range from {s['first_day']} to {s['last_day']}: "
            f"{s['with']} of {s['shipments']} shipments in those weeks ({s['share_pct']:.0f}%) "
            f"against {s['with_outside']} of {s['outside']} outside them, at a mean of "
            f"{num(s['mean_inside'], 2)} C in transit against {num(s['mean_outside'], 2)} C") \
        in FLAT


def test_smaller_items_claim():
    flat = next(f for f in AN.findings if f.rule == "CC007")
    assert flat.unit == "FR-2" and f"for {duration(flat.minutes)} (a flatline)" in FLAT
    gap = next(f for f in AN.findings if f.rule == "CC009" and f.unit == "WC-1")
    assert f"WC-1 has a {duration(gap.minutes)} gap" in FLAT
    drift = next(f for f in AN.findings if f.rule == "CC012")
    assert drift.unit == "FZ-2" and "stepped back twice" in FLAT
    assert T["calibration_overdue"] == 2 and T["calibration_due_soon"] == 1
    assert "two loggers are overdue for calibration and one is due within 30 days" in FLAT


def test_planted_sentence_matches_generator():
    assert f"FR-1 loses capacity from {demo.WARM_FROM}" in FLAT
    assert f"FZ-1's defrost recovery slows from {demo.SLOW_FROM}" in FLAT
    a, b = demo.SUMMER
    assert f"on about three summer trips in four from {a} to {b}" in FLAT
    assert demo.SUMMER_SHARE == 0.75
    assert f"runs {demo.DRIFT_MIN_PER_DAY:.0f} minutes a day fast" in FLAT
    assert len(demo.RESYNCS) == 2 and "set back at two downloads" in FLAT
    assert f"{demo.DROP_SHARE * 100:.1f}% of readings dropped one at a time" in FLAT


def test_noise_claim_is_true():
    cc3 = {f.unit for f in AN.findings if f.rule == "CC003" and f.period}
    assert {"FZ-1", "WC-1"} <= cc3


def test_cc005_quiet_is_honest():
    assert T["rule_counts"]["CC005"] == 0


def _collected():
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(
        p for p in (str(ROOT / "src"), os.environ.get("PYTHONPATH")) if p)}
    r = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q", "-p",
                        "no:cacheprovider", str(ROOT / "tests")], capture_output=True, text=True,
                       cwd=ROOT, check=False, env=env)
    m = re.search(r"(\d+) tests? collected", r.stdout)
    assert m, r.stdout[-500:]
    return int(m.group(1))


def test_test_count_line_form_and_truth():
    m = re.search(r"- (\d+) tests \(the suite collects (\d+) when this was written\), ruff "
                  r"clean\.", README)
    assert m and m.group(1) == m.group(2)
    stated = int(m.group(1))
    assert stated >= 900 and abs(_collected() - stated) <= 25


@pytest.mark.parametrize("rid", list(RULES))
def test_rule_table_matches_rules(rid):
    m = re.search(rf"\| {rid} \| (\w+) \| (.+?) \|", README)
    assert m and m.group(1) == RULES[rid].area
    assert m.group(2).startswith(RULES[rid].title)


def test_rule_ranges_stated():
    assert "`CC001` to `CC012`" in FLAT and "`DQ001` to `DQ003`" in FLAT


@pytest.mark.parametrize("key", [k for k in THRESHOLD_KEYS
                                 if k not in ("excursion_min_minutes", "shipment_min_minutes",
                                              "excursion_rejoin_minutes",
                                              "activation_energy_kj_mol")])
def test_rule_table_quotes_policy_defaults(key):
    rules = README.split("## Rules")[1].split("## Limits")[0]
    m = re.search(rf"`{key}` \(([\d.]+)", rules)
    assert m, key
    assert float(m.group(1)) == float(getattr(POLICY, key))


@pytest.mark.parametrize("key", ["excursion_min_minutes", "shipment_min_minutes",
                                 "excursion_rejoin_minutes",
                                 "activation_energy_kj_mol", "quiet_weeks", "min_weeks",
                                 "min_share_pct"])
def test_definitions_quote_policy_defaults(key):
    defs = README.split("## Definitions")[1].split("## Rules")[0]
    m = re.search(rf"`{key}` \(([\d.]+)", defs)
    assert m and float(m.group(1)) == float(getattr(POLICY, key))


def test_minimums_in_rule_table():
    assert POLICY.excursion_min_minutes == 30 and POLICY.shipment_min_minutes == 20
    assert "| CC001 | product | Above range excursion in a storage unit for at least 30 " \
        "minutes |" in README
    assert "| CC010 | product | Shipment out of range in transit for at least 20 minutes |" \
        in README


def test_mkt_formula_matches_reports():
    from cold_chain.reports import MKT_FORMULA

    assert MKT_FORMULA.split(", with")[0] in FLAT
    assert "R = 8.3144 J/(mol K)" in FLAT and "10,000 K" in FLAT


@pytest.mark.parametrize("cmd", ["demo", "analyze", "check", "report", "policy", "rules"])
def test_quickstart_commands_exist(cmd):
    assert f"cold-chain {cmd}" in README


@pytest.mark.parametrize("name", [*FILES, "policy.toml", "loggers/TL-2041.csv",
                                  "loggers/SL-01.csv", "out/report.html", "out/findings.csv"])
def test_committed_example_paths_exist(name):
    assert (ROOT / "examples" / "demo" / name).exists()


SECTION = " ".join(README.split("## Input")[1].split("## Definitions")[0].split())


@pytest.mark.parametrize("col", sorted(set(UNIT_COLUMNS + SHIPMENT_COLUMNS + CALIBRATION_COLUMNS
                                           + LOGGER_COLUMNS)))
def test_readme_input_columns_match_the_loader(col):
    assert re.search(rf"\b{col}\b", SECTION), col


@pytest.mark.parametrize("name", [*FILES, "loggers/<serial>.csv"])
def test_readme_describes_every_file(name):
    assert f"`{name}`" in SECTION


@pytest.mark.parametrize("term", ["reading", "excursion", "peak", "degree-minutes",
                                  "cumulative time", "MKT", "transit", "deduplicated", "story"])
def test_definitions_table_has_term(term):
    assert f"| {term} |" in README


def test_limits_section():
    lim = " ".join(README.split("## Limits")[1].split("## Scope")[0].split())
    assert "Gaps are reported, never filled" in lim and "not the product" in lim


def test_scope_section():
    scope = " ".join(README.split("## Scope")[1].split("## Development")[0].split())
    assert "not a validated or qualified system" in scope and "not a judgment" in scope
