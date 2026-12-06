"""The HTML report: tabs, themes, accessible tables and charts, and careful wording."""

import re
from datetime import date
from html.parser import HTMLParser

import pytest
from helpers import demo_run, policy, run, window

from cold_chain.html_report import RELATED, TABS, hbar, heatmap, lines, table, to_html

_, AN = demo_run()
HTML = to_html(AN)
FLAT = " ".join(re.sub(r"<[^>]+>", " ", HTML).split())


class Tags(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags, self.stack, self.errors = [], [], []

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))
        if tag not in ("meta", "link", "br", "img", "input", "path", "rect", "line", "circle",
                       "polyline", "polygon", "text", "title", "g", "tspan"):
            self.stack.append(tag)

    def handle_endtag(self, tag):
        if tag in self.stack:
            while self.stack and self.stack.pop() != tag:
                pass


PARSED = Tags()
PARSED.feed(HTML)
TAGS = PARSED.tags


def test_single_self_contained_file():
    assert HTML.startswith("<!doctype html>") and HTML.rstrip().endswith("</html>")
    assert "<link" not in HTML and 'src="http' not in HTML and "@import" not in HTML
    assert "<script src" not in HTML


@pytest.mark.parametrize("tab,label", TABS)
def test_every_tab_has_a_section_and_a_link(tab, label):
    assert f'<section id="{tab}"' in HTML
    assert f'<a href="?tab={tab}" data-tab="{tab}">{label}</a>' in HTML


def test_tab_names():
    assert [t for t, _ in TABS] == ["overview", "units", "shipments", "findings", "method"]


def test_only_overview_is_shown_without_script():
    assert '<section id="overview">' in HTML
    for tab, _ in TABS[1:]:
        assert f'<section id="{tab}" hidden>' in HTML


def test_tabs_and_theme_come_from_the_query_string_not_a_hash():
    assert "URLSearchParams(location.search)" in HTML and "p.get('tab')" in HTML
    assert "p.get('theme')" in HTML and "location.hash" not in HTML
    assert 'href="#' not in HTML


def test_light_and_dark_themes():
    assert "prefers-color-scheme:dark" in HTML and ":root[data-theme=dark]" in HTML
    assert ":root:not([data-theme=light])" in HTML


def test_theme_button():
    assert '<button id="theme" type="button">' in HTML


def test_every_header_cell_has_scope():
    ths = [a for t, a in TAGS if t == "th"]
    assert ths and all(a.get("scope") in ("col", "row") for a in ths)


def test_every_table_has_a_head():
    assert HTML.count("<table") == HTML.count("<thead>") > 10


def test_every_chart_in_its_own_scroller():
    svgs = [m.start() for m in re.finditer(r"<svg", HTML)]
    assert len(svgs) >= 17
    for at in svgs:
        assert HTML[:at].rstrip().endswith('<div class="chart">'), HTML[at - 80:at]


def test_chart_scroller_css():
    assert re.search(r"\.chart\s*\{[^}]*overflow-x:\s*auto", HTML)


def test_every_chart_has_an_accessible_name():
    for m in re.finditer(r"<svg[^>]*>", HTML):
        assert 'role="img"' in m.group(0) and 'aria-label="' in m.group(0)


def test_every_chart_has_a_legend_or_labels():
    for block in re.findall(r'<div class="chart">(.*?)</div>', HTML, re.S):
        assert "<text" in block


def test_legends_say_what_a_value_is():
    assert "daily maximum" in HTML and "daily mean" in HTML and "daily minimum" in HTML
    assert "minutes out of range" in HTML and "allowed range" in HTML


def test_heatmap_cells_print_their_minutes():
    out = heatmap("U", {date(2026, 1, 5): 75.0}, date(2026, 1, 5), date(2026, 1, 11))
    assert ">75<" in out and "U 2026-01-05: 75 minutes out of range" in out


def test_colour_is_never_the_only_signal_in_lines():
    out = lines(["a", "b", "c"], [("max", [1, 2, 3], "maximum"), ("min", [0, 1, 1], "minimum")],
                "test chart", "C", band=(0.5, 2.5))
    assert 'class="ln l1 dash"' in out and "maximum" in out and "minimum" in out
    assert 'class="mk0"' in out and 'class="mk1"' in out  # a marker shape per line
    assert ".ln.dash{stroke-dasharray" in HTML


def test_hbar_prints_values():
    out = hbar([("FR-1", 120.0, 0, "2 h"), ("FR-2", 30.0, 1, "30 min")], "bars")
    assert "2 h" in out and "30 min" in out


def test_table_helper_scope_and_escape():
    out = table(["A", "B"], [["<x>", 1]])
    assert '<th scope="col"' in out and "&lt;x&gt;" in out


def test_no_em_dash():
    assert chr(0x2014) not in HTML


NEG_ZERO = re.compile(r"(?<![\w-])-0(\.0+)?(?![\d.:])")


def test_no_negative_zero():
    text = re.sub(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}( ?[+-]\d{2}:\d{2})?", "", FLAT)
    assert not NEG_ZERO.search(text)


@pytest.mark.parametrize("label", [
    "Storage units logged", "Shipments logged", "Logger rows read", "Findings to review",
    "Storage excursions reported", "Flagged time, deduplicated",
    "Unit-months with MKT above range", "Loggers overdue for calibration"])
def test_overview_tiles(label):
    over = HTML.split('<section id="overview">')[1].split("</section>")[0]
    assert label in over


def test_review_before_use_never_discard():
    low = FLAT.lower()
    assert "review" in low and "before use" in low
    for word in ("discard", "destroy", "throw away", "quarantine all", "unsafe"):
        assert word not in low, word


def test_decision_belongs_to_pharmacist_or_qa():
    assert "pharmacist or QA" in FLAT and "stability data" in FLAT


def test_usp_named_only_with_modeled_on():
    for m in re.finditer(r"USP", FLAT):
        around = FLAT[max(m.start() - 40, 0):m.start()].lower()
        assert "modeled on" in around, around
    assert "compliant" not in FLAT.lower()


def test_mkt_formula_and_activation_energy_on_method_tab():
    method = HTML.split('<section id="method"')[1].split("</section>")[0]
    assert "MKT = (dH / R)" in method and "83.144" in method and "8.3144" in method
    assert "10,000 K" in method


def test_method_lists_every_threshold():
    method = HTML.split('<section id="method"')[1].split("</section>")[0]
    from cold_chain.policy import THRESHOLD_KEYS

    for k in THRESHOLD_KEYS:
        assert k in method, k


def test_method_explains_dedup_and_limits():
    from cold_chain.reports import LIMITS

    assert "union of the time spans" in FLAT
    for lim in LIMITS:
        assert " ".join(lim.split())[:60] in FLAT


@pytest.mark.parametrize("name,url,_", RELATED)
def test_related_links(name, url, _):
    assert f'href="{url}"' in HTML and name in HTML


def test_findings_queue_has_filters_and_rows():
    assert 'id="queue"' in HTML and 'id="funit"' in HTML and 'id="frule"' in HTML
    rows = re.findall(r'<tr data-unit="([^"]+)" data-rule="([^"]+)" data-area="([^"]+)"', HTML)
    assert len(rows) == len(AN.findings)
    for i in AN.issues:
        assert f"{i.file}" in HTML and i.rule in HTML


def test_units_tab_has_a_panel_per_unit():
    units = HTML.split('<section id="units"')[1].split("</section>")[0]
    for u in AN.inputs.storage:
        assert f"{u.id}" in units
    assert units.count('<div class="chart">') >= 2 * len(AN.inputs.storage)


def test_shipments_tab_lists_lanes():
    ships = HTML.split('<section id="shipments"')[1].split("</section>")[0]
    for ln in AN.inputs.lanes:
        assert ln.id in ships


def test_stories_shown_on_overview():
    over = HTML.split('<section id="overview">')[1].split("</section>")[0]
    for s in AN.stories:
        assert s["unit"] in over


def test_synthetic_label_follows_policy():
    an = run(fridge=window(2, 10, 0, 11, 0, 9.0))
    real = to_html(an)
    assert "synthetic" not in real.lower() and "Your organisation" in real
    fake = to_html(run(policy(synthetic=True, organisation="Test Org")))
    assert "All data is synthetic" in fake and "Test Org" in fake


def test_demo_report_says_synthetic_and_fictional():
    assert "All data is synthetic" in FLAT and "Synthetic Cold Chain Co. (fictional)" in FLAT


def test_report_is_deterministic():
    assert to_html(AN) == HTML


def test_clean_site_report_renders_without_findings():
    out = to_html(run())
    assert "Findings to review" in out and "No story found" in out


def test_quiet_rules_named_on_the_overview():
    over = HTML.split('<section id="overview">')[1].split("</section>")[0]
    assert "Rules with no finding in this export: CC005;" in " ".join(over.split())


def test_units_table_never_calls_the_overlapping_sum_a_total():
    units = " ".join(HTML.split('<section id="units"')[1].split("</section>")[0].split())
    assert "Sum of findings" not in HTML
    assert ">Flagged, added by finding<" in units and "so it is not time out of range" in units


def test_excursion_tile_counts_unit_days_and_time_out_of_range():
    over = " ".join(HTML.split('<section id="overview">')[1].split("</section>")[0].split())
    assert "unit-days, each with a run of at least 30 min" in over
    assert "out of range in total" in over
