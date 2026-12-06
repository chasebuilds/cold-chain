"""The command line: in-process for coverage, and as a child process with PYTHONPATH=src."""

import csv
import io
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from helpers import texts, window

from cold_chain import __version__
from cold_chain.cli import main
from cold_chain.policy import POLICY_TOML
from cold_chain.rules import RULES

ROOT = Path(__file__).resolve().parents[1]
EX = ROOT / "examples" / "demo"


def write_site(root, **kw):
    u, s, c, lg = texts(**kw)
    root.mkdir(parents=True, exist_ok=True)
    (root / "units.csv").write_text(u, encoding="utf-8")
    (root / "shipments.csv").write_text(s, encoding="utf-8")
    (root / "calibration.csv").write_text(c, encoding="utf-8")
    (root / "loggers").mkdir(exist_ok=True)
    for k, v in lg.items():
        (root / "loggers" / f"{k}.csv").write_text(v, encoding="utf-8")
    return root


def child(*args, cwd=ROOT):
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(
        p for p in (str(ROOT / "src"), os.environ.get("PYTHONPATH")) if p)}
    return subprocess.run([sys.executable, "-m", "cold_chain", *args], capture_output=True,
                          text=True, encoding="utf-8", cwd=cwd, check=False, env=env)


def test_child_version():
    r = child("--version")
    assert r.returncode == 0 and r.stdout.strip() == f"cold-chain {__version__}"


def test_child_rules():
    r = child("rules")
    assert r.returncode == 0 and len(r.stdout.splitlines()) == len(RULES)
    assert "CC004  product   Mean kinetic temperature above range" in r.stdout


def test_child_policy():
    r = child("policy")
    assert r.returncode == 0 and r.stdout == POLICY_TOML


def test_child_analyze_writes_four_files(tmp_path):
    site = write_site(tmp_path / "site", fridge=window(2, 10, 0, 12, 0, 9.0))
    r = child("analyze", str(site))
    assert r.returncode == 0, r.stderr
    assert sorted(p.name for p in (site / "out").iterdir()) == [
        "findings.csv", "report.html", "report.json", "report.txt"]
    assert "wrote 4 files" in r.stdout and "findings" in r.stdout


def test_child_check_exit_codes(tmp_path):
    site = write_site(tmp_path / "ok", fridge=window(2, 10, 0, 12, 0, 9.0))
    r = child("check", str(site))
    assert r.returncode == 0 and "CC001" in r.stdout
    bad = write_site(tmp_path / "bad")
    lines = (bad / "loggers" / "TL-1.csv").read_text(encoding="utf-8").splitlines()
    lines[5] = lines[5].split(",")[0] + ",ERR"
    (bad / "loggers" / "TL-1.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
    r = child("check", str(bad))
    assert r.returncode == 1 and "DQ002" in r.stdout


def test_child_input_error_exits_2(tmp_path):
    r = child("analyze", str(tmp_path / "missing"))
    assert r.returncode == 2 and r.stderr.startswith("error:")


def test_child_demo_inputs_only(tmp_path):
    r = child("demo", str(tmp_path / "d"), "--inputs-only")
    assert r.returncode == 0 and (tmp_path / "d" / "loggers" / "TL-2041.csv").is_file()
    assert not (tmp_path / "d" / "out").exists()


def test_child_report_html_from_committed_demo():
    r = child("report", str(EX), "--format", "html")
    assert r.returncode == 0
    assert r.stdout == (EX / "out" / "report.html").read_text(encoding="utf-8")


# in-process


@pytest.fixture
def site(tmp_path):
    return write_site(tmp_path / "site", fridge=window(2, 10, 0, 12, 0, 9.0))


@pytest.mark.parametrize("fmt,head", [("text", "cold-chain report"), ("json", "{"),
                                      ("html", "<!doctype html>"), ("csv", "rank,")])
def test_report_formats(site, capsys, fmt, head):
    assert main(["report", str(site), "--format", fmt]) == 0
    assert capsys.readouterr().out.startswith(head)


def test_report_to_file(site, tmp_path):
    out = tmp_path / "r.json"
    assert main(["report", str(site), "--format", "json", "-o", str(out)]) == 0
    assert json.loads(out.read_text(encoding="utf-8"))["tool"] == "cold-chain"


def test_analyze_out_folder(site, tmp_path):
    assert main(["analyze", str(site), "-o", str(tmp_path / "o")]) == 0
    assert len(list((tmp_path / "o").iterdir())) == 4


def test_check_filters(site, capsys):
    assert main(["check", str(site), "--rule", "cc001", "--unit", "FR-T"]) == 0
    rows = list(csv.DictReader(io.StringIO(capsys.readouterr().out)))
    assert rows and {r["rule"] for r in rows} == {"CC001"} and {r["unit"] for r in rows} == {
        "FR-T"}


def test_check_filter_to_nothing(site, capsys):
    assert main(["check", str(site), "--unit", "FZ-T"]) == 0
    assert len(capsys.readouterr().out.splitlines()) == 1


def test_check_unknown_rule_and_unit(site, capsys):
    assert main(["check", str(site), "--rule", "XX999"]) == 2
    assert main(["check", str(site), "--unit", "NOPE"]) == 2
    assert "unknown" in capsys.readouterr().err


def test_folder_policy_is_used(site, capsys):
    (site / "policy.toml").write_text("[thresholds]\nexcursion_min_minutes = 300\n",
                                      encoding="utf-8")
    assert main(["check", str(site), "--rule", "CC001"]) == 0
    assert len(capsys.readouterr().out.splitlines()) == 1


def test_policy_option_wins_over_folder_policy(site, tmp_path, capsys):
    (site / "policy.toml").write_text("[thresholds]\nexcursion_min_minutes = 300\n",
                                      encoding="utf-8")
    p = tmp_path / "p.toml"
    p.write_text("[thresholds]\nexcursion_min_minutes = 30\n", encoding="utf-8")
    assert main(["check", str(site), "--rule", "CC001", "--policy", str(p)]) == 0
    assert len(capsys.readouterr().out.splitlines()) == 2


def test_bad_policy_exits_2(site, tmp_path, capsys):
    p = tmp_path / "p.toml"
    p.write_text("mystery = 1\n", encoding="utf-8")
    assert main(["report", str(site), "--policy", str(p)]) == 2
    assert "unknown policy key" in capsys.readouterr().err


def test_as_of_option(site, capsys):
    assert main(["report", str(site), "--format", "json", "--as-of",
                 "2026-03-01T09:00-05:00"]) == 0
    assert json.loads(capsys.readouterr().out)["as_of"] == "2026-03-01 09:00 -05:00"
    assert main(["report", str(site), "--as-of", "soon"]) == 2


def test_policy_to_file(tmp_path):
    out = tmp_path / "p.toml"
    assert main(["policy", "-o", str(out)]) == 0
    assert out.read_text(encoding="utf-8") == POLICY_TOML


def test_demo_with_seed(tmp_path):
    assert main(["demo", str(tmp_path / "a"), "--inputs-only", "--seed", "1"]) == 0
    assert main(["demo", str(tmp_path / "b"), "--inputs-only"]) == 0
    a = (tmp_path / "a" / "loggers" / "TL-2041.csv").read_bytes()
    b = (tmp_path / "b" / "loggers" / "TL-2041.csv").read_bytes()
    assert a != b


def test_subcommand_required(capsys):
    with pytest.raises(SystemExit):
        main([])
