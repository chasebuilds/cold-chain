"""The committed examples are exactly what the generator writes, byte for byte."""

import csv
import hashlib
import json
import re
from pathlib import Path

import pytest

from cold_chain import demo
from cold_chain.cli import main
from cold_chain.reports import CSV_HEAD

ROOT = Path(__file__).resolve().parents[1]
EX = ROOT / "examples" / "demo"
COMMITTED = sorted(p.relative_to(EX).as_posix() for p in EX.rglob("*") if p.is_file())
JSON = json.loads((EX / "out" / "report.json").read_text(encoding="utf-8"))
LOGGERS = sorted([u[7] for u in demo.UNITS if u[7]] + list(demo.SHIP_LOGGERS))
INPUTS = ["units.csv", "shipments.csv", "calibration.csv", "policy.toml",
          *(f"loggers/{s}.csv" for s in LOGGERS)]
OUTPUTS = ["out/findings.csv", "out/report.html", "out/report.json", "out/report.txt"]


def test_expected_files_are_committed():
    assert COMMITTED == sorted(INPUTS + OUTPUTS)


@pytest.fixture(scope="module")
def fresh(tmp_path_factory):
    d = tmp_path_factory.mktemp("fresh") / "demo"
    assert main(["demo", str(d)]) == 0
    return d


@pytest.mark.parametrize("name", COMMITTED)
def test_committed_file_matches_regenerated_bytes(fresh, name):
    assert (EX / name).read_bytes() == (fresh / name).read_bytes()


@pytest.mark.parametrize("name", COMMITTED)
def test_no_carriage_returns_in_committed_files(name):
    assert b"\r" not in (EX / name).read_bytes()


@pytest.mark.parametrize("name", COMMITTED)
def test_committed_files_end_with_newline(name):
    assert (EX / name).read_bytes().endswith(b"\n")


def test_docs_report_is_byte_identical_to_the_demo_report():
    assert (ROOT / "docs" / "example-report.html").read_bytes() == \
        (EX / "out" / "report.html").read_bytes()


def test_docs_report_matches_a_fresh_demo(fresh):
    a = hashlib.sha256((ROOT / "docs" / "example-report.html").read_bytes()).hexdigest()
    b = hashlib.sha256((fresh / "out" / "report.html").read_bytes()).hexdigest()
    assert a == b


def test_analyze_on_the_committed_inputs_gives_the_committed_outputs(tmp_path):
    assert main(["analyze", str(EX), "-o", str(tmp_path)]) == 0
    for name in OUTPUTS:
        assert (tmp_path / name.split("/")[1]).read_bytes() == (EX / name).read_bytes(), name


def test_inputs_only(tmp_path):
    assert main(["demo", str(tmp_path / "d"), "--inputs-only"]) == 0
    got = sorted(p.relative_to(tmp_path / "d").as_posix() for p in (tmp_path / "d").rglob("*")
                 if p.is_file())
    assert got == sorted(INPUTS)


def test_demo_csvs_are_small():
    total = sum((EX / n).stat().st_size for n in INPUTS)
    assert total < 3_000_000


def test_report_json_identity():
    assert JSON["tool"] == "cold-chain" and JSON["synthetic"] is True
    assert JSON["organisation"] == demo.ORGANISATION and "synthetic" in JSON["note"].lower()
    assert JSON["as_of"] == "2026-07-27 09:00 -04:00"


def test_report_json_counts():
    counts = {r: v["count"] for r, v in JSON["rules"].items()}
    assert counts["DQ001"] == counts["DQ002"] == counts["DQ003"] == 2
    assert len(JSON["findings"]) == JSON["totals"]["findings"] == sum(
        v for r, v in counts.items() if r.startswith("CC"))
    assert len(JSON["data_issues"]) == JSON["totals"]["data_issues"] == 6
    assert {s["unit"] for s in JSON["stories"]} == set(demo.STORY_UNITS)


def test_json_dedup_adds_up():
    t = JSON["totals"]
    assert t["flagged_sum"] - t["flagged_overlap"] == pytest.approx(t["flagged_minutes"])
    assert sum(f["flagged_minutes"] for f in JSON["findings"]) == pytest.approx(t["flagged_sum"])
    assert t["flagged_minutes"] < t["flagged_sum"]


def test_json_units_and_lanes_add_up():
    t = JSON["totals"]
    assert len(JSON["units"]) == t["units"] and len(JSON["lanes"]) == t["lanes"]
    assert sum(x["shipments"] for x in JSON["lanes"]) == t["shipments"] == len(JSON["shipments"])
    assert sum(x["with_excursion"] for x in JSON["lanes"]) == t["shipments_with_excursion"]


def test_json_overlaps_add_up():
    for o in JSON["overlaps"]:
        assert o["sum"] - o["union"] == pytest.approx(o["overlap"]) and len(o["rules"]) >= 2
    assert sum(o["overlap"] for o in JSON["overlaps"]) == pytest.approx(
        JSON["totals"]["flagged_overlap"])


def test_json_findings_ranked_product_first():
    ranks = [f["rank"] for f in JSON["findings"]]
    assert ranks == list(range(1, len(ranks) + 1))
    areas = [f["area"] for f in JSON["findings"]]
    first_other = next(i for i, a in enumerate(areas) if a != "product")
    assert all(a != "product" for a in areas[first_other:])


def test_json_findings_have_next_step_and_causes():
    for f in JSON["findings"]:
        assert f["next_step"] and f["text"]
        if f["area"] != "logger" or f["rule"] != "CC008":
            assert f["likely_causes"]


def test_json_minutes_by_day_add_up():
    for f in JSON["findings"]:
        if f["rule"] in ("CC001", "CC002", "CC010"):
            assert sum(f["minutes_by_day"].values()) == pytest.approx(f["minutes"])


def test_json_states_mkt_dedup_and_limits():
    m = JSON["mkt"]
    assert m["activation_energy_kj_mol"] == 83.144 and m["gas_constant_j_per_mol_k"] == 8.3144
    assert "83.144 kJ/mol" in m["formula"] and "10,000 K" in m["formula"]
    assert JSON["thresholds"]["activation_energy_kj_mol"] == 83.144
    assert "union" in JSON["dedup"] and len(JSON["limits"]) == 7


def _floats(v):
    if isinstance(v, dict):
        for x in v.values():
            yield from _floats(x)
    elif isinstance(v, list):
        for x in v:
            yield from _floats(x)
    elif isinstance(v, float):
        yield v


def test_json_numbers_have_no_float_noise():
    n = 0
    results = {k: v for k, v in JSON.items() if k not in ("mkt", "thresholds")}
    for v in _floats(results):
        n += 1
        assert round(v, 3) == v, v
    assert n > 200


NEG_ZERO = re.compile(r"(?<![\w-])-0(\.0+)?(?![\d.:])")


@pytest.mark.parametrize("name", OUTPUTS)
def test_no_negative_zero_anywhere(name):
    text = (EX / name).read_text(encoding="utf-8")
    text = re.sub(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}( ?[+-]\d{2}:\d{2})?", "", text)
    m = NEG_ZERO.search(text)
    assert not m, text[max(m.start() - 40, 0):m.end() + 20] if m else ""


def test_negative_zero_regex_works():
    assert NEG_ZERO.search("x -0.0 y") and NEG_ZERO.search("(-0)") and NEG_ZERO.search(" -0,")
    assert not NEG_ZERO.search("-0.05 -10 rgba(0,0,0,.4) TL-0 -04:00")


def _rows():
    with (EX / "out" / "findings.csv").open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def test_findings_csv_lists_every_finding_and_issue():
    rows = _rows()
    assert len(rows) == JSON["totals"]["findings"] + 6
    assert tuple(rows[0]) == tuple(CSV_HEAD)
    assert sum(r["area"] == "error" for r in rows) == 6


def test_findings_csv_ranks():
    ranks = [r["rank"] for r in _rows() if r["area"] != "error"]
    assert ranks == [str(i) for i in range(1, len(ranks) + 1)]


def test_policy_example_is_the_built_in_policy_with_demo_values():
    from cold_chain.policy import POLICY_TOML, parse_policy

    text = (EX / "policy.toml").read_text(encoding="utf-8")
    p = parse_policy(text)
    assert p.synthetic and p.organisation == demo.ORGANISATION and p.as_of is not None
    assert text.count("\n") == POLICY_TOML.count("\n")


def test_real_data_policy_is_not_synthetic():
    from cold_chain.policy import default_policy

    assert default_policy().synthetic is False


def test_report_txt_headline():
    txt = (EX / "out" / "report.txt").read_text(encoding="utf-8")
    assert txt.startswith("cold-chain report, Synthetic Cold Chain Co. (fictional)")
    assert "Flagged time, deduplicated" in txt and "Stories found" in txt
