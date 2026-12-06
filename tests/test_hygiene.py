"""Repo hygiene: cold-chain domain only, careful claims, no em dash, packaging, screenshots."""

import re
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SKIP_DIRS = {".git", "build", "dist", "__pycache__", ".pytest_cache", ".ruff_cache", ".venv",
             "venv", ".mypy_cache", ".tox", "node_modules"}
TEXT_EXT = {".py", ".md", ".toml", ".csv", ".json", ".txt", ".html", ".yml", ".yaml", ".cfg", ""}
EM_DASH = chr(0x2014)
LOCAL_PATH = re.compile(r"(?<![A-Za-z])[A-Za-z]:[\\/]|[\\/](Users|home)[\\/]")


def skipped(parts):
    return any(p in SKIP_DIRS or p.endswith(".egg-info") for p in parts)


def text_files():
    out = []
    for p in ROOT.rglob("*"):
        if not p.is_file() or skipped(p.relative_to(ROOT).parts):
            continue
        if p.suffix in TEXT_EXT or p.name in {"LICENSE", ".gitignore", ".gitattributes"}:
            out.append(p)
    return sorted(out)


FILES = text_files()
SMALL = [p for p in FILES if "loggers" not in p.parts]
LOGGER_FILES = [p for p in FILES if "loggers" in p.parts]
ID = {"ids": lambda p: p.relative_to(ROOT).as_posix()}


def test_walker_skips_build_and_cache_folders():
    for parts in ((".venv", "x.py"), ("build", "lib", "x.py"), ("dist", "x"),
                  ("src", "cold_chain.egg-info", "PKG-INFO"), (".pytest_cache", "v"),
                  ("src", "cold_chain", "__pycache__", "x.pyc"), (".ruff_cache", "x")):
        assert skipped(parts), parts
    assert not skipped(("src", "cold_chain", "detect.py"))


def test_found_text_files():
    names = {p.name for p in FILES}
    assert {"README.md", "pyproject.toml", "LICENSE", "ci.yml", "findings.csv", "units.csv",
            "shipments.csv", "calibration.csv", "TL-2041.csv", "SL-01.csv", "policy.toml",
            "report.html", "report.json", "report.txt", "example-report.html",
            "_style.py"} <= names


def test_build_and_cache_leftovers_are_gitignored():
    ignored = (ROOT / ".gitignore").read_text(encoding="utf-8").split()
    for pattern in (".venv/", "*.egg-info/", ".pytest_cache/", "build/", "dist/", "__pycache__/"):
        assert pattern in ignored, pattern


@pytest.mark.parametrize("path", FILES, **ID)
def test_no_em_dash(path):
    assert EM_DASH not in path.read_text(encoding="utf-8")


@pytest.mark.parametrize("path", FILES, **ID)
def test_unix_line_endings(path):
    assert b"\r" not in path.read_bytes()


# Words from the project this repo was cut from. Built in pieces so this file does not trip
# its own check.
OLD_WORDS = [re.compile(x) for x in (r"\bA" + r"HUs?\b", r"\bB" + r"AS\b", r"\bAP" + r"AR\b",
                                     r"\bR" + r"TUs?\b")] + \
    [re.compile(x, re.I) for x in ("econo" + "mizer", "dam" + "per", r"\bther" + r"ms?\b",
                                   "roof" + "top", "air hand" + "ler", "supply " + "air",
                                   "return " + "air", "mixed " + "air", "short cycl" + "ing")]
DOMAIN = [p for p in SMALL if p.relative_to(ROOT).parts[0] in ("src", "docs", "examples")
          or p.name in ("README.md", "pyproject.toml")]


@pytest.mark.parametrize("path", DOMAIN, **ID)
def test_no_words_from_the_old_domain(path):
    text = path.read_text(encoding="utf-8")
    for rx in OLD_WORDS:
        m = rx.search(text)
        assert not m, (rx.pattern, path.name, text[max(m.start() - 30, 0):m.end() + 30])


@pytest.mark.parametrize("path", LOGGER_FILES[:3], **ID)
def test_no_old_words_in_logger_files(path):
    text = path.read_text(encoding="utf-8")
    assert not any(rx.search(text) for rx in OLD_WORDS)


def test_old_word_check_catches_them():
    sample = ("the A" + "HU and R" + "TU, B" + "AS trends, AP" + "AR, the econo" + "mizer "
              "dam" + "per, 81 ther" + "ms, a roof" + "top unit")
    assert sum(bool(rx.search(sample)) for rx in OLD_WORDS) >= 8


def test_old_word_check_allows_cold_chain_words():
    sample = ("basis, base, bash, ambient, temperature, tempered, thermometer, thermal, "
              "chamber, compressor, walk-in cooler, defrost, paper, shahu, drafts")
    assert not any(rx.search(sample) for rx in OLD_WORDS)


def test_css_is_free_of_the_old_domain():
    from cold_chain._style import CSS

    for rx in OLD_WORDS:
        assert not rx.search(CSS)


# Never claim compliance, certification or validation. Built in pieces.
CLAIMS = re.compile("|".join((
    r"usp[- ]comp" + "liant", r"comp" + r"liant with (usp|gdp|gmp|fda|who)",
    r"gdp[- ]comp" + "liant", r"gmp[- ]comp" + "liant", r"fda[- ]appro" + "ved",
    r"certif" + r"ied by", r"\bvalid" + r"ated system\b(?! or)", r"guaran" + "tee",
    r"meets usp", r"21 cfr part 11 comp" + "liant")), re.I)
SPEAKS = [p for p in SMALL if p.relative_to(ROOT).parts[0] in ("src", "docs", "examples")
          or p.name in ("README.md", "pyproject.toml")]


@pytest.mark.parametrize("path", SPEAKS, **ID)
def test_no_compliance_claims(path):
    text = " ".join(path.read_text(encoding="utf-8").split())
    m = CLAIMS.search(text)
    assert not m, (m.group(0) if m else "", path.name)


@pytest.mark.parametrize("phrase", ["USP " + "compliant", "USP-" + "compliant",
                                    "comp" + "liant with USP", "GDP " + "compliant",
                                    "FDA-appro" + "ved", "meets USP <1079>",
                                    "guaran" + "teed safe"])
def test_claims_check_catches_them(phrase):
    assert CLAIMS.search(f"this is {phrase} here")


def test_claims_check_allows_the_disclaimers():
    assert not CLAIMS.search("modeled on USP <1079>; nothing here claims compliance with it, "
                             "not a validated or qualified system")


@pytest.mark.parametrize("path", ["README.md", "examples/demo/out/report.txt",
                                  "examples/demo/out/report.html", "docs/example-report.html",
                                  "examples/demo/out/report.json"])
def test_usp_named_with_modeled_on(path):
    text = " ".join((ROOT / path).read_text(encoding="utf-8").split())
    assert "odeled on USP &lt;1079&gt;" in text or "odeled on USP <1079>" in text


@pytest.mark.parametrize("path", SPEAKS, **ID)
def test_every_usp_mention_is_modeled_on(path):
    text = " ".join(path.read_text(encoding="utf-8").split())
    for m in re.finditer(r"USP", text):
        around = text[max(m.start() - 20, 0):m.start()].lower()
        assert "modeled on" in around, text[max(m.start() - 80, 0):m.end() + 40]


# Product is for review before use; never a disposal instruction. Built in pieces.
DISPOSE = re.compile(r"\b(" + "|".join(("disc" + "ard\\w*", "dest" + "roy\\w*", "throw away",
                                        "dispose of", "bin the", "unsa" + "fe to use",
                                        "must not be used")) + r")\b", re.I)


@pytest.mark.parametrize("path", SPEAKS, **ID)
def test_never_tells_anyone_to_dispose_of_stock(path):
    m = DISPOSE.search(path.read_text(encoding="utf-8"))
    assert not m, (m.group(0) if m else "", path.name)


def test_dispose_check_catches_them():
    assert DISPOSE.search("disc" + "ard the vials") and DISPOSE.search("unsa" + "fe to use")


@pytest.mark.parametrize("path", ["README.md", "docs/example-report.html",
                                  "examples/demo/out/report.txt"])
def test_review_before_use_and_who_decides(path):
    text = " ".join((ROOT / path).read_text(encoding="utf-8").split())
    assert "before use" in text and "pharmacist or QA" in text


# Findings describe equipment and data, never people. Built in pieces.
BLAME = re.compile(r"\b(" + "|".join((
    "negl" + "ig\\w*", "incom" + "petent", "la" + "zy", "fau" + "lt of", "bla" + "me\\w*",
    "care" + "less", "stu" + "pid", "sloppy")) + r")\b", re.I)


@pytest.mark.parametrize("path", SPEAKS, **ID)
def test_no_words_that_blame_anyone(path):
    m = BLAME.search(path.read_text(encoding="utf-8"))
    assert not m, (m.group(0) if m else "", path.name)


def test_blame_check_catches_them():
    assert BLAME.search("a negl" + "igent driver") and BLAME.search("the fau" + "lt of staff")
    assert not BLAME.search("a probe cable fault, default, faults")


PUBLIC = [p for p in SMALL
          if p.relative_to(ROOT).parts[0] in ("docs", "examples") or p.name == "README.md"]


@pytest.mark.parametrize("path", PUBLIC, **ID)
def test_no_local_paths_in_public_files(path):
    assert not LOCAL_PATH.search(path.read_text(encoding="utf-8"))


def test_local_path_regex_works():
    assert LOCAL_PATH.search("C:" + chr(92) + "x") and LOCAL_PATH.search("/" + "home" + "/x")
    assert not LOCAL_PATH.search("https://github.com/chasebuilds/cold-chain")


@pytest.mark.parametrize("path", LOGGER_FILES, **ID)
def test_logger_files_hold_only_logger_columns(path):
    from cold_chain.model import LOGGER_COLUMNS

    head = path.read_text(encoding="utf-8").splitlines()[0].split(",")
    assert tuple(head) == LOGGER_COLUMNS


SRC = sorted((ROOT / "src" / "cold_chain").glob("*.py"))


def test_source_files():
    assert [p.name for p in SRC] == [
        "__init__.py", "__main__.py", "_style.py", "analysis.py", "cli.py", "demo.py",
        "detect.py", "html_report.py", "loader.py", "model.py", "policy.py", "reports.py",
        "rules.py", "story.py", "values.py"]


@pytest.mark.parametrize("path", SRC, ids=lambda p: p.name)
def test_no_builtin_hash_or_global_seed(path):
    text = path.read_text(encoding="utf-8")
    assert "hash" + "(" not in text and "random.seed(" not in text


@pytest.mark.parametrize("path", SRC, ids=lambda p: p.name)
def test_stdlib_only_imports(path):
    allowed = set(sys.stdlib_module_names) | {"cold_chain", "__future__"}
    found = 0
    for m in re.finditer(r"^\s*(?:from\s+([A-Za-z_]\w*)[\w.]*\s+import\b|import\s+([A-Za-z_]\w*))",
                         path.read_text(encoding="utf-8"), re.M):
        found += 1
        name = m.group(1) or m.group(2)
        assert name in allowed, name
    assert found or path.name in ("__init__.py", "_style.py")


@pytest.mark.parametrize("path", SRC, ids=lambda p: p.name)
def test_no_zoneinfo_or_wall_clock(path):
    text = path.read_text(encoding="utf-8")
    assert "zoneinfo" not in text and "datetime.now" not in text and "today(" not in text
    assert "time.time(" not in text


@pytest.mark.parametrize("path", SRC, ids=lambda p: p.name)
def test_source_is_typed_with_future_annotations(path):
    if path.name in ("__init__.py", "__main__.py", "_style.py"):
        pytest.skip("no annotations here")
    assert "from __future__ import annotations" in path.read_text(encoding="utf-8")


@pytest.mark.parametrize("path", SRC, ids=lambda p: p.name)
def test_functions_have_return_annotations(path):
    text = path.read_text(encoding="utf-8")
    for m in re.finditer(r"^\s*def \w+\((?:[^()]|\([^()]*\))*\)(\s*->)?", text, re.M):
        assert m.group(1), m.group(0)[:60]


@pytest.mark.parametrize("path", SRC, ids=lambda p: p.name)
def test_source_has_a_docstring_or_is_tiny(path):
    text = path.read_text(encoding="utf-8")
    assert text.startswith('"""') or len(text) < 100


def test_generator_uses_explicit_seeded_randoms():
    text = (ROOT / "src" / "cold_chain" / "demo.py").read_text(encoding="utf-8")
    assert "random.Random(seed" in text and "import time" not in text


def test_story_finder_has_no_planted_names():
    text = (ROOT / "src" / "cold_chain" / "story.py").read_text(encoding="utf-8")
    for word in ("demo", "WARM_", "SLOW_", "SUMMER", "FR-1", "FZ-1", "LN-2"):
        assert word not in text


@pytest.mark.parametrize("name", ["analysis.py", "detect.py", "rules.py", "reports.py",
                                  "html_report.py"])
def test_analysis_code_has_no_planted_names(name):
    text = (ROOT / "src" / "cold_chain" / name).read_text(encoding="utf-8")
    for word in ("FR-1", "FZ-1", "FZ-2", "LN-2", "WC-1", "TL-2041", "2026-05-11", "2026-04-20"):
        assert word not in text, word


@pytest.mark.parametrize("path", PUBLIC + SRC, **ID)
def test_no_street_addresses_emails_or_phones(path):
    text = path.read_text(encoding="utf-8")
    assert not re.search(r"\b\d{1,5} [A-Z][a-z]+ (Street|St|Avenue|Ave|Road|Rd|Drive|Dr|Lane|"
                         r"Ln|Boulevard|Blvd|Court|Ct|Way|Hwy|Place|Pl)\b", text)
    assert not re.search(r"[\w.+-]+@[\w-]+\.(com|org|net|edu)\b", text)
    assert not re.search(r"\b\d{3}[-.]\d{3}[-.]\d{4}\b", text)


def test_demo_files_have_no_personal_columns():
    for name in ("units.csv", "shipments.csv", "calibration.csv"):
        head = (ROOT / "examples" / "demo" / name).read_text(
            encoding="utf-8").splitlines()[0].lower().split(",")
        for word in ("name", "driver", "staff", "owner", "address", "phone", "email", "patient",
                     "user", "signed"):
            assert not any(word in h for h in head), (name, word)


def test_no_real_brand_names_in_demo():
    text = " ".join((ROOT / "examples" / "demo" / n).read_text(encoding="utf-8")
                    for n in ("units.csv", "shipments.csv"))
    assert "Branch pharmacy 1" in text
    for word in ("Pfizer", "Moderna", "Walgreens", "CVS", "McKesson", "Cardinal", "UPS ",
                 "FedEx", "DHL", "Comirnaty", "Lantus"):
        assert word not in text


def test_fictional_org_named_plainly():
    assert "Synthetic Cold Chain Co. (fictional)" in (ROOT / "README.md").read_text(
        encoding="utf-8")


@pytest.fixture(scope="module")
def pyproject():
    return tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))


def test_pyproject_script_and_python(pyproject):
    assert pyproject["project"]["scripts"]["cold-chain"] == "cold_chain.cli:main"
    assert pyproject["project"]["requires-python"] == ">=3.11"
    assert pyproject["project"]["dependencies"] == []


def test_pyproject_identity(pyproject):
    assert pyproject["project"]["authors"] == [{"name": "chasebuilds"}]
    assert pyproject["project"]["name"] == "cold-chain"
    assert pyproject["project"]["urls"]["Homepage"] == "https://github.com/chasebuilds/cold-chain"


@pytest.mark.parametrize("word", ["cold-chain", "temperature logger", "excursion",
                                  "mean kinetic temperature", "modeled on USP <1079>",
                                  "review before use", "Synthetic data", "pharmacist or QA"])
def test_pyproject_description_is_cold_chain_domain(pyproject, word):
    d = pyproject["project"]["description"]
    assert word.lower() in d.lower()
    assert not any(rx.search(d) for rx in OLD_WORDS) and not CLAIMS.search(d)


def test_pyproject_keywords_are_cold_chain_domain(pyproject):
    kw = pyproject["project"]["keywords"]
    assert {"cold-chain", "temperature-logger", "excursion", "mean-kinetic-temperature", "mkt",
            "pharmacy", "vaccine-fridge", "shipping-lane"} <= set(kw)
    assert not any(rx.search(" ".join(kw)) for rx in OLD_WORDS)
    assert not ({"hvac", "fdd", "bas", "economizer", "energy"} & set(kw))


@pytest.mark.parametrize("word", ["cold-chain", "temperature logger", "excursion",
                                  "degree-minutes", "excursion budget", "mean kinetic temperature",
                                  "door-open spikes", "defrost", "flatline", "calibration",
                                  "gaps in logging", "shipping lanes", "lane median",
                                  "clock drift", "review queue", "likely causes to check",
                                  "review before use"])
def test_readme_is_cold_chain_domain(word):
    text = " ".join((ROOT / "README.md").read_text(encoding="utf-8").split()).lower()
    assert text.startswith("# cold-chain") and word in text


def test_pytest_config(pyproject):
    ini = pyproject["tool"]["pytest"]["ini_options"]
    assert ini["pythonpath"] == ["src"] and ini["testpaths"] == ["tests"]


def test_ruff_config(pyproject):
    assert {"build", "dist"} <= set(pyproject["tool"]["ruff"]["extend-exclude"])
    assert pyproject["tool"]["ruff"]["target-version"] == "py311"


def test_license_text():
    text = (ROOT / "LICENSE").read_text(encoding="utf-8")
    assert text.startswith("MIT License") and "Copyright (c) 2026 chasebuilds" in text


def test_ci_workflow():
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    for s in ("ubuntu-latest", "windows-latest", '"3.11"', '"3.14"', "actions/checkout@v7",
              "actions/setup-python@v7", "contents: read", "ruff check .", "pytest"):
        assert s in ci, s


def test_gitignore_covers_caches():
    text = (ROOT / ".gitignore").read_text(encoding="utf-8")
    for s in (".venv/", "__pycache__/", ".pytest_cache/", ".ruff_cache/", "*.egg-info/"):
        assert s in text


def test_gitattributes_forces_lf():
    assert "eol=lf" in (ROOT / ".gitattributes").read_text(encoding="utf-8")


def test_version_matches(pyproject):
    from cold_chain import __version__

    assert pyproject["project"]["version"] == __version__


def test_readme_urls_are_allowlisted():
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    for url in re.findall(r"https?://[^\s)\]>\"'`]+", text):
        assert url.startswith(("https://github.com/chasebuilds/", "https://img.shields.io/",
                               "https://chasebuilds.github.io/")), url


def test_report_urls_are_allowlisted():
    text = (ROOT / "docs" / "example-report.html").read_text(encoding="utf-8")
    for url in re.findall(r"https?://[^\s)\]>\"'`<]+", text):
        assert url.startswith(("https://github.com/chasebuilds/",
                               "https://chasebuilds.github.io/", "http://www.w3.org/2000/svg")), url


def test_docs_folder_contents():
    names = sorted(p.name for p in (ROOT / "docs").iterdir())
    assert names == ["example-report.html", "overview-light.png", "units-dark.png"]


@pytest.mark.parametrize("name", ["overview-light.png", "units-dark.png"])
def test_screenshots_are_real_pngs(name):
    data = (ROOT / "docs" / name).read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) > 20000
    assert int.from_bytes(data[16:20], "big") == 1280
    assert int.from_bytes(data[20:24], "big") == 900


def test_no_leftover_files_from_the_old_repo():
    for p in ("src/hvac_fdd", "examples/demo/trends", "docs/trends-dark.png",
              "examples/demo/schedule.csv", "examples/demo/rates.csv"):
        assert not (ROOT / p).exists(), p
