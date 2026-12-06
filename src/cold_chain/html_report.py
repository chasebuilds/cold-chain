"""Self-contained HTML report: inline SVG charts, tabs, light and dark, no external assets.

Tabs are chosen with a ?tab= query (and ?theme=light or dark), never a #hash, so a link or a
headless screenshot can open any tab directly. Every chart sits in its own horizontal
scroller and never uses colour alone: lines differ in dash pattern and say what they are at
their end, the range band has labelled limit lines, bars print their values and heatmap cells
print their minutes.
"""

from __future__ import annotations

from datetime import date, timedelta
from html import escape
from typing import Any

from cold_chain import __version__
from cold_chain._style import CSS
from cold_chain.analysis import SPAN_RULES, Analysis, rule_counts
from cold_chain.detect import R_J_PER_MOL_K, stamp, union, week_of
from cold_chain.policy import THRESHOLD_KEYS
from cold_chain.reports import DEDUP, LIMITS, MKT_FORMULA, mkt_text, note
from cold_chain.rules import DATA_RULES, REVIEW_RULES, RULES
from cold_chain.values import duration, num, plural, temp

TABS = (("overview", "Overview"), ("units", "Units"), ("shipments", "Shipments"),
        ("findings", "Findings"), ("method", "Method"))
STYLES = ("", "dash", "dot", "dashdot")
SHAPES = ("circle", "square", "triangle", "diamond")
STYLE_WORDS = ("solid", "dashed", "dotted", "dash-dot")
RELATED = (
    ("hvac-fdd", "https://chasebuilds.github.io/hvac-fdd/example-report.html",
     "HVAC fault detection on building trend logs, built the same way"),
    ("supply-par", "https://chasebuilds.github.io/supply-par/example-report.html",
     "supply par level review, built the same way"),
)

JS = """
(function(){
var p=new URLSearchParams(location.search),t=p.get('theme');
if(t==='dark'||t==='light'){document.documentElement.setAttribute('data-theme',t);}
var tabs=%TABS%;
function show(id){if(tabs.indexOf(id)<0)id='overview';
tabs.forEach(function(x){var s=document.getElementById(x);if(s)s.hidden=(x!==id);
var a=document.querySelector('nav a[data-tab="'+x+'"]');if(a)a.classList.toggle('on',x===id);});}
document.querySelectorAll('nav a[data-tab]').forEach(function(a){
a.addEventListener('click',function(ev){ev.preventDefault();var id=a.getAttribute('data-tab');
var q=new URLSearchParams(location.search);q.set('tab',id);
history.replaceState(null,'','?'+q.toString());show(id);window.scrollTo(0,0);});});
show(p.get('tab')||'overview');window.scrollTo(0,0);
setTimeout(function(){window.scrollTo(0,0);},0);
document.getElementById('theme').addEventListener('click',function(){
var r=document.documentElement,d=r.getAttribute('data-theme');
var dark=d?d==='dark':matchMedia('(prefers-color-scheme: dark)').matches;
r.setAttribute('data-theme',dark?'light':'dark');});
var f={unit:'all',rule:'all',area:'all'};
function apply(){var n=0;document.querySelectorAll('#queue tbody tr').forEach(function(tr){
var ok=['unit','rule','area'].every(function(k){
return f[k]==='all'||tr.getAttribute('data-'+k)===f[k];});tr.hidden=!ok;if(ok)n++;});
var c=document.getElementById('shown');if(c)c.textContent=n;}
['unit','rule','area'].forEach(function(k){document.querySelectorAll('#f'+k+' button').forEach(
function(b){b.addEventListener('click',function(){f[k]=b.getAttribute('data-k');
document.querySelectorAll('#f'+k+' button').forEach(function(x){
x.classList.toggle('on',x===b);});apply();});});});
})();
""".replace("%TABS%", "[" + ",".join(f"'{k}'" for k, _ in TABS) + "]")


def _e(v: object) -> str:
    return escape(str(v), quote=True)


def _tile(k: str, v: str, note_: str = "", hi: bool = False) -> str:
    n = f'<div class="n">{_e(note_)}</div>' if note_ else ""
    return (f'<div class="tile{" hi" if hi else ""}"><div class="k">{_e(k)}</div>'
            f'<div class="v">{_e(v)}</div>{n}</div>')


def table(headers: list[str], rows: list[list[Any]], left: int = 1,
          attrs: list[str] | None = None, table_id: str = "",
          cls: list[str] | None = None) -> str:
    """A table; columns before `left` are text, the rest numbers, unless `cls` gives each
    column's class ("" text, "n" number, "w" wide text, "t" no wrap)."""
    cls = cls or ["" if i < left else "n" for i in range(len(headers))]
    head = "".join(f'<th scope="col" class="{cls[i]}">{_e(h)}</th>'
                   for i, h in enumerate(headers))
    body = []
    for k, r in enumerate(rows):
        cells = "".join(f'<td class="{cls[i]}">{_e(c)}</td>' for i, c in enumerate(r))
        body.append(f"<tr{attrs[k] if attrs else ''}>{cells}</tr>")
    tid = f' id="{table_id}"' if table_id else ""
    return (f'<div class="scroll"><table{tid}><thead><tr>{head}</tr></thead>'
            f'<tbody>{"".join(body)}</tbody></table></div>')


def _svg(w: int, h: int, aria: str, body: str) -> str:
    return (f'<div class="chart"><svg viewBox="0 0 {w} {h}" width="{w}" role="img" '
            f'aria-label="{_e(aria)}" xmlns="http://www.w3.org/2000/svg">{body}</svg></div>')


def hbar(items: list[tuple[str, float, int, str]], aria: str, left: int = 140,
         right: int = 230, w: int = 720) -> str:
    """Horizontal bars from zero; each item is (label, value, colour index, value text), and
    the value text is printed beside every bar."""
    if not items or max(v for _, v, _, _ in items) <= 0:
        return '<p class="note">Nothing to show.</p>'
    row = 24
    top = max(v for _, v, _, _ in items)
    p = []
    for i, (label, v, c, text) in enumerate(items):
        y = 4 + row * i
        bw = (w - left - right) * max(v, 0) / top
        p.append(f'<text class="muted" x="{left - 8}" y="{y + 15}" text-anchor="end">'
                 f'{_e(label)}</text><rect class="bar b{c}" x="{left}" y="{y + 3}" '
                 f'width="{max(bw, 1.5):.1f}" height="{row - 8}" rx="4"><title>{_e(label)}: '
                 f'{_e(text)}</title></rect><text x="{left + bw + 6:.1f}" y="{y + 15}">'
                 f'{_e(text)}</text>')
    return _svg(w, 8 + row * len(items), aria, "".join(p))


def _marker(shape: str, cls: str, x: float, y: float) -> str:
    if shape == "square":
        return f'<rect class="{cls}" x="{x - 4:.1f}" y="{y - 4:.1f}" width="8" height="8"/>'
    if shape == "triangle":
        return (f'<path class="{cls}" d="M{x:.1f},{y - 5:.1f}L{x + 5:.1f},{y + 4:.1f}'
                f'L{x - 5:.1f},{y + 4:.1f}Z"/>')
    if shape == "diamond":
        return (f'<path class="{cls}" d="M{x:.1f},{y - 5:.1f}L{x + 5:.1f},{y:.1f}'
                f'L{x:.1f},{y + 5:.1f}L{x - 5:.1f},{y:.1f}Z"/>')
    return f'<circle class="{cls}" cx="{x:.1f}" cy="{y:.1f}" r="4"/>'


def lines(labels: list[str], series: list[tuple[str, list[float | None], str]], aria: str,
          unit: str = " C", band: tuple[float, float] | None = None,
          limits: tuple[tuple[float, str], ...] = (), w: int = 1080, h: int = 240) -> str:
    """Line chart with gaps where a value is missing. Each series is (name, values, legend):
    it has its own dash pattern and marker, and its legend text (which says what the value
    is) is printed at its right end. `band` shades the allowed range between two labelled
    limit lines; `limits` adds other labelled dashed lines."""
    vals = [v for _, vs, _ in series for v in vs if v is not None]
    if not labels or not vals:
        return '<p class="note">Nothing to show.</p>'
    marks = [x for x, _ in limits] + (list(band) if band else [])
    left, right, top_pad, bottom = 56, 290, 12, 26
    lo, hi = min(vals + marks), max(vals + marks)
    pad = max((hi - lo) * 0.08, 0.5)
    ymin, ymax = lo - pad, hi + pad
    plot = h - top_pad - bottom
    step = (w - left - right) / max(len(labels) - 1, 1)

    def y(v: float) -> float:
        return top_pad + plot * (1 - (v - ymin) / (ymax - ymin))

    p = []
    span = ymax - ymin
    tick_step = next(s for s in (0.5, 1, 2, 5, 10, 20, 25, 50, 100, 200, 500, 1000, 5000)
                     if span / s <= 6)
    tick = (int(ymin // tick_step) + 1) * tick_step
    while tick < ymax:
        p.append(f'<line class="axis" x1="{left}" x2="{w - right}" y1="{y(tick):.1f}" '
                 f'y2="{y(tick):.1f}"/><text class="muted" x="{left - 6}" '
                 f'y="{y(tick) + 4:.1f}" text-anchor="end">'
                 f'{num(tick, 0 if tick_step >= 1 else 1)}{_e(unit)}</text>')
        tick += tick_step
    if band:
        b0, b1 = band
        p.append(f'<rect class="band" x="{left}" y="{y(b1):.1f}" width="{w - left - right}" '
                 f'height="{y(b0) - y(b1):.1f}"><title>allowed range {num(b0)} to {num(b1)}'
                 f'{_e(unit)}</title></rect>')
        limits = ((b1, f"high limit {num(b1)}{unit}"), (b0, f"low limit {num(b0)}{unit}"),
                  *limits)
    for v, label in limits:
        p.append(f'<line class="lim" x1="{left}" x2="{w - right}" y1="{y(v):.1f}" '
                 f'y2="{y(v):.1f}"/><text class="muted small" x="{left + 4}" '
                 f'y="{y(v) - 3:.1f}">{_e(label)}</text>')
    shown = [i for i, lab in enumerate(labels) if lab]
    every = max(1, len(shown) // 10)
    for k, i in enumerate(shown):
        if k % every == 0:
            p.append(f'<line class="axis" x1="{left + i * step:.1f}" x2="{left + i * step:.1f}" '
                     f'y1="{top_pad}" y2="{h - bottom}"/><text class="muted" '
                     f'x="{left + i * step:.1f}" y="{h - 8}" text-anchor="middle">'
                     f'{_e(labels[i])}</text>')
    ends: list[float] = []
    for k, (name, vs, legend) in enumerate(series):
        c = k % 4
        parts, pen = [], "M"
        for i, v in enumerate(vs):
            if v is None:
                pen = "M"
                continue
            parts.append(f"{pen}{left + i * step:.1f},{y(v):.1f}")
            pen = "L"
        if not parts:
            continue
        if len(parts) == 1:
            parts.append(parts[0].replace("M", "L"))
        p.append(f'<path class="ln l{c} {STYLES[c]}" d="{"".join(parts)}"><title>{_e(name)}'
                 f"</title></path>")
        last = next((v for v in reversed(vs) if v is not None), None)
        ly = y(last) + 4 if last is not None else top_pad + 10
        while any(abs(ly - e) < 14 for e in ends):
            ly += 14
        ends.append(ly)
        p.append(f'<line class="ln l{c} {STYLES[c]}" x1="{w - right + 6}" x2="{w - right + 24}" '
                 f'y1="{ly - 4:.1f}" y2="{ly - 4:.1f}"/>'
                 + _marker(SHAPES[c], f"mk{c}", w - right + 15, ly - 4)
                 + f'<text x="{w - right + 30}" y="{ly:.1f}">{_e(legend)}</text>')
    return _svg(w, h, aria, "".join(p))


def _level(minutes: float) -> int:
    return (0 if minutes <= 0 else 1 if minutes <= 15 else 2 if minutes <= 60
            else 3 if minutes <= 180 else 4)


def heatmap(unit: str, heat: dict[date, float], start: date, end: date) -> str:
    """Calendar of minutes out of range by day: one column per week, Monday at the top. Each
    cell prints its minutes, so the shading is never the only signal."""
    first = week_of(start)
    weeks = (end - first).days // 7 + 1
    cw, ch, left, top = 32, 20, 40, 22
    w, h = left + cw * weeks + 10, top + ch * 7 + 8
    p = []
    for r, name in enumerate(("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")):
        p.append(f'<text class="muted" x="{left - 6}" y="{top + r * ch + 14}" '
                 f'text-anchor="end">{name}</text>')
    for k in range(weeks):
        d0 = first + timedelta(days=7 * k)
        if k % 2 == 0:
            p.append(f'<text class="muted small" x="{left + k * cw + 2}" y="{top - 8}">'
                     f'{d0.strftime("%m-%d")}</text>')
        for r in range(7):
            d = d0 + timedelta(days=r)
            if d < start or d > end:
                continue
            m = heat.get(d, 0.0)
            x, yy = left + k * cw, top + r * ch
            p.append(f'<rect class="hm{_level(m)}" x="{x + 1}" y="{yy + 1}" width="{cw - 2}" '
                     f'height="{ch - 2}" rx="3"><title>{_e(unit)} {d}: {num(m, 0)} minutes out '
                     f'of range</title></rect>')
            if m > 0:
                p.append(f'<text class="small" x="{x + cw / 2:.0f}" y="{yy + 14}" '
                         f'text-anchor="middle">{num(m, 0)}</text>')
    return _svg(w, h, f"Minutes out of range by day for {unit}, weeks across, Monday at the top",
                "".join(p))


def _legend_heat() -> str:
    items = [("hm1", "up to 15 min"), ("hm2", "15 to 60 min"), ("hm3", "1 to 3 h"),
             ("hm4", "over 3 h")]
    return ('<div class="legend">' + "".join(f'<span><span class="sw {c}"></span>{t}</span>'
                                             for c, t in items)
            + "<span>Each cell prints its minutes out of range, every reading counted; blank "
              "means none that day.</span></div>")


def _legend_band(styles: str = "daily maximum solid, daily mean dashed, daily minimum "
                 "dotted") -> str:
    return ('<div class="legend"><span><span class="sw band"></span>allowed range, between '
            f"the dashed high and low limit lines</span><span>Lines: {_e(styles)}.</span></div>")


def _kinds(units: list[dict[str, Any]]) -> str:
    order = (("fridge", "fridge", "fridges"), ("freezer", "freezer", "freezers"),
             ("cooler", "walk-in cooler", "walk-in coolers"))
    parts = []
    for k, one, many in order:
        n = sum(1 for u in units if u["kind"] == k)
        if n:
            parts.append(f"{n} {one if n == 1 else many}")
    return ", ".join(parts)


def _story_for(an: Analysis, name: str) -> str:
    return "".join(f'<p class="callout"><b>Story, {_e(s["rule"])}.</b> {_e(s["text"])}</p>'
                   for s in an.stories if s["unit"] == name)


def _unit_panel(an: Analysis, u: dict[str, Any], start: date, end: date) -> str:
    name = u["unit"]
    days = [start + timedelta(days=k) for k in range((end - start).days + 1)]
    dd = an.daily[name]
    vals = [dd.get(d) for d in days]
    hi_v = max((v[2] for v in vals if v), default=None)
    lo_v = min((v[0] for v in vals if v), default=None)
    hi_d = next((d for d, v in zip(days, vals, strict=True) if v and v[2] == hi_v), None)
    lo_d = next((d for d, v in zip(days, vals, strict=True) if v and v[0] == lo_v), None)
    series = [
        ("daily maximum", [v[2] if v else None for v in vals],
         f"daily maximum, highest {temp(hi_v)} on {hi_d:%m-%d}"),
        ("daily mean", [v[1] if v else None for v in vals],
         f"daily mean, {temp(u['mean'], 2)} over the window"),
        ("daily minimum", [v[0] if v else None for v in vals],
         f"daily minimum, lowest {temp(lo_v)} on {lo_d:%m-%d}"),
    ]
    labels = [d.strftime("%m-%d") if d.weekday() == 0 else "" for d in days]
    chart = lines(labels, series, f"Daily maximum, mean and minimum for {name} against its "
                  f"range of {num(u['low'])} to {num(u['high'])} C", band=(u["low"], u["high"]))
    months = [m for m in an.months if m["unit"] == name]
    mrows = [[m["month"], f"{m['readings']:,}", temp(m["mean"], 2), temp(m["max"]),
              temp(m["mkt"], 2), "above range" if m["above"] else "inside range",
              duration(m["out_minutes"]),
              "-" if m["budget"] is None else duration(m["budget"]),
              "-" if m["budget"] is None else ("over budget" if m["out_minutes"] > m["budget"]
                                               else "within budget")]
             for m in months]
    extra = ""
    cyc = an.cycles.get(name)
    if cyc:
        weeks: dict[date, list[tuple[float, float]]] = {}
        for d, mins, rec in cyc:
            weeks.setdefault(week_of(d), []).append((mins, rec))
        keys = sorted(weeks)

        def med(xs: list[float]) -> float:
            xs = sorted(xs)
            n = len(xs)
            return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2

        rec = [med([r for _, r in weeks[k]]) for k in keys]
        cl = [med([m for m, _ in weeks[k]]) for k in keys]
        top_rec = max(rec)
        pol = an.policy
        extra = ("<h3>Defrost cycles by week</h3><p class=\"note\">Weekly medians over "
                 f"{plural(len(cyc), 'detected cycle')}. Median recovery: solid; median cycle "
                 "length: dashed.</p>"
                 + lines([k.strftime("%m-%d") for k in keys],
                         [("median recovery", rec,
                           f"median recovery from the peak, up to {num(top_rec, 0)} min"),
                          ("median cycle", cl,
                           f"median cycle length, up to {num(max(cl), 0)} min")],
                         f"Weekly median defrost recovery and cycle length for {name}",
                         unit=" min",
                         limits=((pol.defrost_recovery_minutes,
                                  f"slow recovery over {num(pol.defrost_recovery_minutes, 0)} "
                                  "min"),)))
    return (
        f'<div class="panel"><h2>{_e(name)} <span class="tag">{_e(u["kind_name"])}</span> '
        f'{_e(u["serves"])}</h2>{_story_for(an, name)}<p class="note">{_e(u["product"])}; '
        f'range {num(u["low"])} to {num(u["high"])} C; logger {_e(u["logger"])} every '
        f'{num(u["interval"], 0)} min; {u["readings"]:,} readings of {u["expected"]:,} '
        f'expected; mean {temp(u["mean"], 2)}, MKT over the window {temp(u["mkt"], 2)}; '
        f'{duration(u["out_minutes"])} out of range, {plural(u["excursions"], "excursion")} '
        f'reported; {duration(u["flagged"])} flagged, deduplicated.</p>'
        f"<h3>Daily temperature against the range</h3>{_legend_band()}{chart}"
        f"<h3>Minutes out of range by day</h3>{_legend_heat()}"
        f"{heatmap(name, an.heat[name], start, end)}"
        f"<h3>By month, with mean kinetic temperature</h3>"
        + table(["Month", "Readings", "Mean", "Highest", "MKT", "MKT against range",
                 "Out of range", "Budget a month", "Budget"], mrows, 1,
                cls=["t", "n", "n", "n", "n", "", "n", "n", ""])
        + extra + "</div>")


def _lane_panel(an: Analysis, lane: dict[str, Any]) -> str:
    ls = [x for x in an.shipments if x["lane"] == lane["lane"]]
    labels = [x["departed"].strftime("%m-%d") for x in ls]
    if len(labels) > 24:
        labels = [lab if k % 3 == 0 else "" for k, lab in enumerate(labels)]
    hot = max((x for x in ls if x["max"] is not None), key=lambda x: x["max"], default=None)
    series = [
        ("highest in transit", [x["max"] for x in ls],
         f"highest in transit, up to {temp(hot['max']) if hot else '-'}"
         + (f" ({hot['shipment']})" if hot else "")),
        ("mean in transit", [x["mean"] for x in ls],
         f"mean in transit, lane average {temp(lane['mean'], 2)}"),
    ]
    chart = lines(labels, series, "Highest and mean temperature in transit for each "
                  f"{lane['lane']} shipment, by departure date", band=(lane["low"], lane["high"]))
    return (f'<div class="panel"><h2>{_e(lane["lane"])} <span class="tag">shipping lane</span> '
            f'{_e(lane["serves"])}</h2>{_story_for(an, lane["lane"])}<p class="note">'
            f'{_e(lane["product"])}; range {num(lane["low"])} to {num(lane["high"])} C; '
            f'{lane["shipments"]} shipments, {lane["with_excursion"]} with an excursion in '
            f'transit; median transit {duration(lane["median_transit"] or 0)}. One point per '
            "shipment by departure date; highest solid, mean dashed.</p>"
            f"{_legend_band('highest in transit solid, mean in transit dashed')}{chart}</div>")


def to_html(an: Analysis) -> str:
    t, pol = an.totals, an.policy
    counts = rule_counts(an)
    start, end = date.fromisoformat(t["start"]), date.fromisoformat(t["end"])
    worst = (f"highest against its range: {t['max_mkt_unit']} {t['max_mkt_month']}, "
             f"{temp(t['max_mkt'], 2)}" if t["max_mkt"] is not None else "no unit-months")
    tiles = "".join([
        _tile("Storage units logged", str(t["units"]),
              f"{_kinds(an.units)}; {t['days']} days from {t['start']} to {t['end']}"),
        _tile("Shipments logged", str(t["shipments"]),
              f"on {plural(t['lanes'], 'lane')}; {t['shipments_with_excursion']} with an "
              "excursion in transit"),
        _tile("Logger rows read", f"{t['rows_read']:,}",
              f"{t['data_issues']} rows with a data error left out"),
        _tile("Findings to review", str(t["findings"]),
              f"{t['by_area']['product']} product, {t['by_area']['equipment']} equipment, "
              f"{t['by_area']['logger']} logger", hi=True),
        _tile("Storage excursions reported", str(t["excursions"]),
              f"{t['excursions_high']} above and {t['excursions_low']} below range on "
              f"{plural(t['excursion_days'], 'unit-day')}, each with a run of at least "
              f"{num(pol.excursion_min_minutes, 0)} min; "
              f"{duration(t['excursion_minutes'])} out of range in total"),
        _tile("Flagged time, deduplicated", duration(t["flagged_minutes"]),
              "unit and shipment time with at least one finding; "
              f"{duration(t['flagged_sum'])} if every finding were added, "
              f"{duration(t['flagged_overlap'])} overlap removed", hi=True),
        _tile("Unit-months with MKT above range",
              f"{t['unit_months_mkt_above']} of {t['unit_months']}", worst),
        _tile("Loggers overdue for calibration", str(t["calibration_overdue"]),
              f"{t['calibration_due_soon']} more due within {pol.calibration_due_days} days, "
              f"{t['calibration_missing']} with no record, of {t['loggers']} in use"),
    ])
    stories = "".join(f'<p class="callout"><b>{_e(s["unit"])}, {_e(s["rule"])}.</b> '
                      f'{_e(s["text"])}</p>' for s in an.stories) or \
        '<p class="note">No story found by the story finder.</p>'
    active = [r for r in REVIEW_RULES if counts[r]]
    subjects = [u["unit"] for u in an.units] + [x["lane"] for x in an.lanes]
    others = sorted({f.unit for f in an.findings} - set(subjects))
    rows_m = []
    for s in subjects + others:
        c = [sum(1 for f in an.findings if f.unit == s and f.rule == r) for r in active]
        rows_m.append([s, *(x if x else "-" for x in c), sum(c)])
    matrix = table(["Unit or lane", *active, "Total"], rows_m, 1)
    flag_items = [(u["unit"], u["flagged"], 0, f"{duration(u['flagged'])} flagged, "
                   f"{plural(u['findings'], 'finding')}") for u in an.units]
    for lane in an.lanes:
        spans: dict[str, list[tuple[float, float]]] = {}
        for f in an.findings:
            if f.unit == lane["lane"] and f.rule in SPAN_RULES:
                spans.setdefault(f.subject, []).extend(f.spans)
        fl = sum(union(v) for v in spans.values())
        n = sum(1 for f in an.findings if f.unit == lane["lane"])
        flag_items.append((lane["lane"], fl, 1, f"{duration(fl)} flagged, "
                           f"{plural(n, 'finding')}"))
    flag_bars = hbar(flag_items, "Flagged time by unit or lane, deduplicated", 70)
    rule_bars = hbar([(f"{r} {RULES[r].title[:34]}", counts[r], 1,
                       plural(counts[r], "finding")) for r in REVIEW_RULES],
                     "Findings by rule", 300, 110)
    # units tab
    unit_rows = [[u["unit"], u["kind_name"], f"{num(u['low'])} to {num(u['high'])}",
                  f"{u['readings']:,}", f"{u['missing']:,}", temp(u["mean"], 2),
                  temp(u["mkt"], 2), duration(u["out_minutes"]), u["excursions"],
                  u["findings"], duration(u["flagged_sum"]), duration(u["overlap"]),
                  duration(u["flagged"])] for u in an.units]
    unit_panels = "".join(_unit_panel(an, u, start, end) for u in an.units)
    # shipments tab
    lane_rows = [[x["lane"], x["serves"], x["product"], f"{num(x['low'])} to {num(x['high'])}",
                  x["shipments"], x["with_excursion"], duration(x["median_transit"] or 0),
                  temp(x["mean"], 2), duration(x["out_minutes"])] for x in an.lanes]
    ship_rows = [[x["shipment"], x["lane"], x["logger"], stamp(x["departed"]),
                  stamp(x["arrived"]), duration(x["transit_minutes"]),
                  f"{num(100 * (x['transit_minutes'] / x['lane_median'] - 1), 0)}%",
                  x["readings"], temp(x["min"]), temp(x["mean"], 2), temp(x["max"]),
                  temp(x["mkt"], 2), duration(x["out_minutes"]),
                  ", ".join(x["rules"]) or "-"] for x in an.shipments]
    lane_panels = "".join(_lane_panel(an, x) for x in an.lanes)
    # findings tab
    q_rows, q_attrs = [], []
    for k, f in enumerate(an.findings, 1):
        q_rows.append([k, f.unit, f.subject, f.rule, f.title, stamp(f.start), stamp(f.end),
                       duration(f.minutes) if f.minutes else "-", temp(f.peak),
                       num(f.degree_minutes, 0) if f.degree_minutes else "-", f.text,
                       f.next_step, "; ".join(f.causes)])
        q_attrs.append(f' data-unit="{_e(f.unit)}" data-rule="{_e(f.rule)}" '
                       f'data-area="{_e(f.area)}"')
    fu = '<span>Unit or lane</span><button class="on" data-k="all">all</button>' + "".join(
        f'<button data-k="{_e(u)}">{_e(u)}</button>' for u in sorted({f.unit for f in an.findings}))
    fr = '<span>Rule</span><button class="on" data-k="all">all</button>' + "".join(
        f'<button data-k="{r}">{r}</button>' for r in active)
    fa = '<span>Area</span><button class="on" data-k="all">all</button>' + "".join(
        f'<button data-k="{a}">{a}</button>' for a in ("product", "equipment", "logger"))
    # method tab
    defs = [
        ["Reading", "one logger row; its timestamp carries its UTC offset, so a daylight "
         "saving change is neither a gap nor an overlap"],
        ["Logging interval", "the median time between a logger's readings"],
        ["Reading weight", "the minutes a reading stands for: until the next reading, or one "
         f"logging interval when the next is more than {num(pol.gap_minutes, 0)} min away"],
        ["Excursion", "a run of readings above the high limit (or below the low limit), from "
         "the first reading out of range to the first reading back in range; a reading "
         "exactly at a limit is in range. Runs back in range for less than "
         f"{num(pol.excursion_rejoin_minutes, 0)} min, with no gap in logging, are one "
         "excursion, whose length is its time out of range. Reported when one of its runs "
         f"lasts at least {num(pol.excursion_min_minutes, 0)} min in storage or "
         f"{num(pol.shipment_min_minutes, 0)} min in transit"],
        ["Peak", "the highest reading of an excursion above range, the lowest below range"],
        ["Degree-minutes", "the sum over an excursion's readings of how far each is past the "
         "limit times its weight; 2 C over the limit for 30 minutes is 60 degree-minutes"],
        ["Time out of range", "every reading outside the range times its weight, short "
         "excursions included; this is what the budget and the heatmap count"],
        ["Budget", "minutes out of range allowed in a calendar month for a storage unit, or "
         "in one transit for a lane, from units.csv"],
        ["Mean kinetic temperature (MKT)", "a single temperature that weights warm readings "
         "more, modeled on USP <1079>; see the formula below"],
        ["Door-open spike", f"a rise of at least {num(pol.spike_rise_c)} C from one reading "
         f"to the next, back within half of that within {num(pol.spike_recover_minutes, 0)} "
         f"min; a day with {pol.spikes_per_day} or more is a busy day"],
        ["Defrost cycle", f"in a freezer, a reading at least {num(pol.defrost_rise_c)} C above "
         "the median of the two hours before it, until the first reading back within "
         f"{num(pol.defrost_recover_c)} C of that median; recovery is from the peak reading "
         "to that reading"],
        ["Flatline", f"identical readings for at least {num(pol.flatline_minutes, 0)} min"],
        ["Gap", f"more than {num(pol.gap_minutes, 0)} min between two readings (in transit, "
         "also from departure to the first reading and from the last reading to arrival)"],
        ["Clock drift", "readings that step back in time in the file, or are timestamped more "
         f"than {num(pol.clock_tolerance_minutes, 0)} min after the export time (as_of)"],
        ["Transit time", "arrived less departed, from shipments.csv; a shipment uses its "
         "logger's readings between the two"],
        ["Lane median", "the median transit time of the lane's shipments in this export"],
        ["Flagged time", "minutes covered by a finding's time spans (rules "
         f"{', '.join(SPAN_RULES)})"],
        ["Deduplicated", DEDUP],
        ["Story", "a change over weeks found from the weekly figures alone, starting after the "
         f"first {pol.quiet_weeks} weeks and showing in at least {num(pol.min_share_pct, 0)}% "
         f"of the weeks (or shipments) after it, in at least {pol.min_weeks} weeks"],
    ]
    th_rows = [[k, num(float(getattr(pol, k)), 3 if k == "activation_energy_kj_mol" else 0
                       if float(getattr(pol, k)).is_integer() else 1)] for k in THRESHOLD_KEYS]
    rule_rows = [[r, RULES[r].area, RULES[r].title, RULES[r].applies, RULES[r].next_step,
                  counts[r]] for r in REVIEW_RULES]
    dq_rows = [[r, RULES[r].title, counts[r]] for r in DATA_RULES]
    dq_list = [[i.file, i.line, i.rule, i.text] for i in an.issues]
    dedup_rows = [["Added by finding (counts overlaps twice)", duration(t["flagged_sum"])],
                  ["Overlap removed", duration(t["flagged_overlap"])],
                  ["Headline, deduplicated", duration(t["flagged_minutes"])]]
    ov_rows = [[o["subject"], o["unit"], ", ".join(o["rules"]), duration(o["sum"]),
                duration(o["overlap"]), duration(o["union"])] for o in an.overlaps]
    related = "".join(f'<li><a href="{_e(u)}">{_e(n)}</a>: {_e(d)}</li>' for n, u, d in RELATED)
    nav = "".join(f'<a href="?tab={k}" data-tab="{k}">{v}</a>' for k, v in TABS)
    head = ('<header><div><h1>cold-chain report</h1><div class="sub">'
            f'{_e(pol.organisation)}, {_e(t["start"])} to {_e(t["end"])}, export taken '
            f'{_e(t["as_of"])}, {_e(pol.name)}, cold-chain {__version__}</div></div>'
            f'<nav>{nav}<button id="theme" type="button">Theme</button></nav></header>')
    h = pol.activation_energy_kj_mol * 1000 / R_J_PER_MOL_K
    sections = f"""
<section id="overview"><div class="panel"><h2>Overview</h2><p class="note">A review queue for
whoever keeps the cold chain. Each finding is a pattern in the logger data with likely causes to
check, not a conclusion about any person. Product findings say what to review before use; the
decision belongs to the pharmacist or QA lead under their SOP and the manufacturer's stability
data. Counts of units, shipments, readings, findings and minutes are different things and are
never added together.</p><div class="tiles">{tiles}</div></div>
<div class="panel"><h2>Stories found</h2>{stories}</div>
<div class="panel"><h2>Findings by unit or lane and rule</h2><p class="note">Number of findings;
a dash means the rule did not fire. Rules with no finding in this export:
{_e(", ".join(t["quiet_rules"]) or "none")}; they are left out of this table and listed with
zero under Method.</p>{matrix}</div>
<div class="panel"><h2>Flagged time by unit or lane</h2><p class="note">Deduplicated within each
storage unit and each shipment, with the number of findings printed beside each bar.</p>
{flag_bars}</div>
<div class="panel"><h2>Findings by rule</h2>{rule_bars}</div></section>
<section id="units" hidden><div class="panel"><h2>Every storage unit</h2><p class="note">Out
of range is the time the readings were outside the range. Flagged is the time covered by any
finding, which also counts in-range minutes inside a slow defrost, a door-spike week or a
flatline, so it is not time out of range. Flagged, added by finding counts a minute once for
every finding that covers it; the overlap is that double count, and only the deduplicated
column is a total.</p>
{table(["Unit", "Kind", "Range, C", "Readings", "Missing", "Mean", "MKT",
        "Out of range", "Excursions", "Findings", "Flagged, added by finding", "Overlap",
        "Flagged, dedup."], unit_rows, 3,
       cls=["t", "", "t", *(["n"] * 10)])}</div>{unit_panels}</section>
<section id="shipments" hidden><div class="panel"><h2>Every lane</h2>
{table(["Lane", "Serves", "Product", "Range, C", "Shipments", "With an excursion",
        "Median transit", "Mean in transit", "Out of range"], lane_rows, 4)}</div>
{lane_panels}<div class="panel"><h2>Every shipment</h2><p class="note">Readings between
departure and arrival only. Against median is the transit time compared with the lane median.
</p>{table(["Shipment", "Lane", "Logger", "Departed", "Arrived", "Transit", "Against median",
            "Readings", "Lowest", "Mean", "Highest", "MKT", "Out of range", "Findings"],
           ship_rows, 3, cls=["t", "", "", "t", "t", "n", "n", "n", "n", "n", "n", "n", "n",
                              ""])}</div></section>
<section id="findings" hidden><div class="panel"><h2>Review queue</h2><p class="note">Product
findings first, then equipment, then logger; within each, by degree-minutes, then minutes.
Each product finding names what to review before use, never a decision about it. Showing
<span id="shown">{len(q_rows)}</span> of {len(q_rows)}.</p>
<div class="filters" id="funit">{fu}</div>
<div class="filters" id="frule">{fr}</div>
<div class="filters" id="farea">{fa}</div>
{table(["#", "Unit or lane", "Subject", "Rule", "Title", "Start", "End", "Length", "Peak",
        "Degree-min", "What was seen", "Next step", "Likely causes to check"], q_rows, 4,
       q_attrs, "queue", ["n", "t", "t", "", "", "t", "t", "n", "n", "n", "w", "w", "w"])}
</div></section>
<section id="method" hidden><div class="panel"><h2>Definitions</h2>
{table(["Term", "Meaning"], defs, 2)}</div>
<div class="panel"><h2>Mean kinetic temperature</h2><p class="note">Modeled on USP &lt;1079&gt;;
nothing here claims compliance with it. A unit-month or shipment is reported under CC004 when
its MKT is above the high limit less mkt_margin_c ({num(pol.mkt_margin_c, 1)} C).</p>
<p class="mono">{_e(MKT_FORMULA)}
dH = {num(pol.activation_energy_kj_mol, 3)} kJ/mol, R = {R_J_PER_MOL_K} J/(mol K),
dH / R = {num(h, 0)} K</p>
<p class="note">{_e(mkt_text(pol))}</p></div>
<div class="panel"><h2>Rules</h2><p class="note">Area says what a finding is about: product
(review the product before use), equipment (a pattern to fix) or logger (how far the record
can be trusted).</p>
{table(["Rule", "Area", "Title", "Applies to", "Next step", "Findings"], rule_rows, 5)}</div>
<div class="panel"><h2>Thresholds</h2><p class="note">Local policy examples from policy.toml, not
standards.</p>{table(["Threshold", "Value"], th_rows, 1)}</div>
<div class="panel"><h2>Double counting</h2><p class="note">{_e(DEDUP)}</p>
{table(["Total", "Flagged time"], dedup_rows, 1)}
{table(["Subject", "Unit or lane", "Rules", "Added by finding", "Overlap", "Deduplicated"],
       ov_rows, 3)}</div>
<div class="panel"><h2>Limits</h2><ul>{"".join(f"<li>{_e(a)}</li>" for a in LIMITS)}</ul></div>
<div class="panel"><h2>Data quality</h2><p class="note">A row with one of these errors is left
out of every rule.</p>{table(["Rule", "Title", "Rows"], dq_rows, 2)}
{table(["File", "Line", "Rule", "Text"], dq_list, 4, cls=["", "n", "", "w"])}</div>
<div class="panel"><h2>Related</h2><ul>{related}</ul></div></section>"""
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            f"<title>cold-chain report</title><style>{CSS}</style></head><body>"
            f'<div class="wrap">{head}{sections}<footer>{_e(note(pol))}</footer></div>'
            f"<script>{JS}</script></body></html>\n")
