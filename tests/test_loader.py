"""Reading the folder: reference files stop on any error, logger rows become DQ issues."""

import pytest
from helpers import CAL_CSV, UNITS_CSV, load, run, series, texts

from cold_chain.loader import InputError, load_text, parse_logger, parse_time
from cold_chain.model import KINDS, LOGGER_COLUMNS, UNIT_COLUMNS


def with_units(units):
    return load_text(*texts(units=units)[:0] or (units,), *texts()[1:])


def test_clean_load():
    inp = load()
    assert sorted(inp.units) == ["FR-T", "FZ-T", "LN-T"] and len(inp.shipments) == 5
    assert [u.id for u in inp.storage] == ["FR-T", "FZ-T"] and [u.id for u in inp.lanes] == [
        "LN-T"]
    assert inp.issues == [] and inp.loggers["TL-1"].rows == 7 * 96


HEAD = ",".join(UNIT_COLUMNS) + "\n"
LANE = "LN-T,lane,Test,Stock,2,8,60,\n"
FZ = "FZ-T,freezer,Test,Stock,-25,-15,240,TL-2\n"


@pytest.mark.parametrize("row,msg", [
    ("FR-T,fridge,Test,Stock,8,2,120,TL-1\n", "low_c must be below"),
    ("FR-T,fridge,Test,Stock,2,2,120,TL-1\n", "low_c must be below"),
    ("FR-T,cupboard,Test,Stock,2,8,120,TL-1\n", "kind must be one of"),
    ("FR-T,fridge,Test,Stock,x,8,120,TL-1\n", "low_c is not a number"),
    ("FR-T,fridge,Test,Stock,2,nan,120,TL-1\n", "high_c is not a number"),
    ("FR-T,fridge,Test,Stock,2,8,-5,TL-1\n", "budget_minutes below zero"),
    ("FR-T,fridge,Test,Stock,2,8,abc,TL-1\n", "budget_minutes is not a number"),
    ("FR-T,fridge,Test,Stock,2,8,120,\n", "needs its logger serial"),
    ("FR-T,fridge,Test,Stock,-100,8,120,TL-1\n", "range outside"),
    ("FR-T,fridge,Test,Stock,2,80,120,TL-1\n", "range outside"),
    (",fridge,Test,Stock,2,8,120,TL-1\n", "unit id missing"),
    ("FR/T,fridge,Test,Stock,2,8,120,TL-1\n", "reserved character"),
    ("FR-T,fridge,Test,Stock,2,8,120\n", "expected 8 values"),
])
def test_unit_errors(row, msg):
    with pytest.raises(InputError, match=msg):
        load_text(HEAD + row + FZ + LANE, *texts()[1:])


def test_unit_listed_twice():
    with pytest.raises(InputError, match="listed twice"):
        load_text(HEAD + FZ + FZ + LANE, *texts()[1:])


def test_lane_with_logger_is_an_error():
    with pytest.raises(InputError, match="a lane has no fixed logger"):
        load_text(UNITS_CSV.replace("LN-T,lane,Depot to branch,Test stock,2,8,60,",
                                    "LN-T,lane,Depot to branch,Test stock,2,8,60,TL-9"),
                  *texts()[1:])


def test_logger_on_two_units():
    with pytest.raises(InputError, match="fixed to two units"):
        load_text(UNITS_CSV.replace("TL-2", "TL-1"), *texts()[1:])


def test_wrong_header():
    with pytest.raises(InputError, match="expected columns"):
        load_text("unit,kind\nA,fridge\n", *texts()[1:])


def test_empty_units():
    with pytest.raises(InputError, match="empty file"):
        load_text("", *texts()[1:])
    with pytest.raises(InputError, match="no units"):
        load_text(HEAD, *texts()[1:])


def test_header_case_and_bom_are_accepted():
    u, s, c, lg = texts()
    inp = load_text("﻿" + u.replace("unit,kind", "Unit,KIND"), s, c, lg)
    assert "FR-T" in inp.units


def test_blank_lines_are_skipped():
    u, s, c, lg = texts()
    assert len(load_text(u + "\n\n", s, c, lg).units) == 3


SHEAD = "shipment,lane,logger,departed,arrived\n"


@pytest.mark.parametrize("row,msg", [
    ("S1,LN-X,SL-1,2026-01-05T08:00-05:00,2026-01-05T11:00-05:00\n", "is not a lane"),
    ("S1,FR-T,SL-1,2026-01-05T08:00-05:00,2026-01-05T11:00-05:00\n", "is not a lane"),
    ("S1,LN-T,,2026-01-05T08:00-05:00,2026-01-05T11:00-05:00\n", "logger serial missing"),
    ("S1,LN-T,SL-1,2026-01-05T08:00,2026-01-05T11:00-05:00\n", "UTC offset"),
    ("S1,LN-T,SL-1,yesterday,2026-01-05T11:00-05:00\n", "UTC offset"),
    ("S1,LN-T,SL-1,2026-01-05T08:00-05:00,2026-01-05T08:00-05:00\n", "not after departed"),
    ("S1,LN-T,TL-1,2026-01-05T08:00-05:00,2026-01-05T11:00-05:00\n", "fixed to a storage"),
    (",LN-T,SL-1,2026-01-05T08:00-05:00,2026-01-05T11:00-05:00\n", "id missing"),
])
def test_shipment_errors(row, msg):
    u, _, c, lg = texts()
    with pytest.raises(InputError, match=msg):
        load_text(u, SHEAD + row, c, lg)


def test_shipment_listed_twice_and_overlapping_logger():
    u, _, c, lg = texts()
    row = "S1,LN-T,SL-1,2026-01-05T08:00-05:00,2026-01-05T11:00-05:00\n"
    with pytest.raises(InputError, match="listed twice"):
        load_text(u, SHEAD + row + row, c, lg)
    row2 = "S2,LN-T,SL-1,2026-01-05T10:00-05:00,2026-01-05T12:00-05:00\n"
    with pytest.raises(InputError, match="at the same time"):
        load_text(u, SHEAD + row + row2, c, lg)


@pytest.mark.parametrize("row,msg", [
    ("TL-1,2026-13-01,365\n", "not a date"), ("TL-1,2026-01-01,0\n", "above zero"),
    ("TL-1,2026-01-01,1.5\n", "whole number"), ("TL-1,2026-01-01,x\n", "not a number"),
    (",2026-01-01,365\n", "logger missing")])
def test_calibration_errors(row, msg):
    u, s, _, lg = texts()
    with pytest.raises(InputError, match=msg):
        load_text(u, s, "logger,last_calibrated,interval_days\n" + row, lg)


def test_calibration_listed_twice():
    u, s, _, lg = texts()
    with pytest.raises(InputError, match="listed twice"):
        load_text(u, s, CAL_CSV + "TL-1,2026-02-01,365\n", lg)


def test_missing_logger_file():
    u, s, c, lg = texts()
    del lg["TL-2"]
    with pytest.raises(InputError, match="loggers/TL-2.csv"):
        load_text(u, s, c, lg)


def test_extra_logger_file_is_fine():
    u, s, c, lg = texts()
    lg["XX-9"] = series(4.0, 1)
    assert "XX-9" in load_text(u, s, c, lg).loggers


def test_logger_header_must_match():
    with pytest.raises(InputError, match="expected columns"):
        parse_logger("TL-9", "time,temp\n", [])


@pytest.mark.parametrize("ts", ["2026-01-05 25:00", "2026-01-05T08:00", "08:00", "",
                                "2026-02-30T08:00-05:00", "not a time"])
def test_dq001_unreadable_timestamp(ts):
    issues = []
    lf = parse_logger("TL-9", f"timestamp,temp_c\n{ts},4.5\n2026-01-05T08:15-05:00,4.6\n",
                      issues)
    assert [i.rule for i in issues] == ["DQ001"] and len(lf.readings) == 1 and lf.rows == 2


@pytest.mark.parametrize("v", ["ERR", "-999.0", "999", "", "nan", "inf", "4,5", "-91", "61"])
def test_dq002_unreadable_temperature(v):
    issues = []
    text = f'timestamp,temp_c\n2026-01-05T08:00-05:00,"{v}"\n'
    lf = parse_logger("TL-9", text, issues)
    assert [i.rule for i in issues] == ["DQ002"] and lf.readings == []


@pytest.mark.parametrize("v", ["-90", "60", "-89.9", "0", "-0.0", "59.9", "4.25"])
def test_temperatures_in_range_are_kept(v):
    issues = []
    lf = parse_logger("TL-9", f"timestamp,temp_c\n2026-01-05T08:00-05:00,{v}\n", issues)
    assert not issues and lf.readings[0].temp == float(v)


def test_dq002_wrong_number_of_values():
    issues = []
    parse_logger("TL-9", "timestamp,temp_c\n2026-01-05T08:00-05:00,4.5,extra\n", issues)
    assert issues[0].rule == "DQ002" and "expected 2 values" in issues[0].text


def test_dq003_exact_duplicate_row():
    issues = []
    text = ("timestamp,temp_c\n2026-01-05T08:00-05:00,4.5\n2026-01-05T08:15-05:00,4.6\n"
            "2026-01-05T08:00-05:00,4.5\n2026-01-05T08:15-05:00,4.6\n")
    lf = parse_logger("TL-9", text, issues)
    assert [i.rule for i in issues] == ["DQ003", "DQ003"] and len(lf.readings) == 2
    assert [i.line for i in issues] == [4, 5]


def test_same_instant_written_with_another_offset_is_a_duplicate():
    issues = []
    text = ("timestamp,temp_c\n2026-01-05T08:00-05:00,4.5\n2026-01-05T13:00+00:00,4.5\n")
    parse_logger("TL-9", text, issues)
    assert [i.rule for i in issues] == ["DQ003"]


def test_issues_reach_the_analysis():
    u, s, c, lg = texts()
    lines = lg["TL-1"].splitlines()
    lines[10] = "2026-01-05 25:00,4.5"
    lines[20] = lines[20].split(",")[0] + ",ERR"
    lines.insert(31, lines[30])
    lg["TL-1"] = "\n".join(lines) + "\n"
    an = run(loggers={"TL-1": lg["TL-1"]})
    assert sorted(i.rule for i in an.issues) == ["DQ001", "DQ002", "DQ003"]
    assert an.totals["data_issues"] == 3
    assert an.totals["rows_read"] - an.totals["readings"] == 3


@pytest.mark.parametrize("v,ok", [("2026-01-05T08:00-05:00", True), ("2026-01-05T08:00Z", True),
                                  ("2026-01-05T08:00:30+01:00", True), ("2026-01-05", False),
                                  ("2026-01-05T08:00", False), ("junk", False)])
def test_parse_time(v, ok):
    assert (parse_time(v) is not None) == ok


def test_column_constants():
    assert LOGGER_COLUMNS == ("timestamp", "temp_c") and "lane" in KINDS
    assert with_units(UNITS_CSV).units["LN-T"].is_lane


def test_load_folder(tmp_path):
    from cold_chain.loader import load as load_folder

    u, s, c, lg = texts()
    (tmp_path / "units.csv").write_text(u, encoding="utf-8")
    (tmp_path / "shipments.csv").write_text(s, encoding="utf-8")
    (tmp_path / "calibration.csv").write_text(c, encoding="utf-8")
    (tmp_path / "loggers").mkdir()
    for k, v in lg.items():
        (tmp_path / "loggers" / f"{k}.csv").write_text(v, encoding="utf-8")
    assert len(load_folder(tmp_path).loggers) == 3


@pytest.mark.parametrize("missing", ["units.csv", "shipments.csv", "calibration.csv",
                                     "loggers"])
def test_load_folder_missing_parts(tmp_path, missing):
    from cold_chain.loader import load as load_folder

    u, s, c, lg = texts()
    for name, text in (("units.csv", u), ("shipments.csv", s), ("calibration.csv", c)):
        if name != missing:
            (tmp_path / name).write_text(text, encoding="utf-8")
    if missing != "loggers":
        (tmp_path / "loggers").mkdir()
    with pytest.raises(InputError, match="not found"):
        load_folder(tmp_path)


def test_load_folder_not_a_folder(tmp_path):
    from cold_chain.loader import load as load_folder

    with pytest.raises(InputError, match="folder not found"):
        load_folder(tmp_path / "nope")
