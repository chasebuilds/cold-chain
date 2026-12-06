"""Text, JSON and CSV outputs, and the wording every output shares."""

from __future__ import annotations

import csv
import io
import json
from datetime import date, datetime
from typing import Any

from cold_chain import __version__
from cold_chain.analysis import SPAN_RULES, Analysis, Finding, rule_counts
from cold_chain.detect import R_J_PER_MOL_K, stamp
from cold_chain.policy import THRESHOLD_KEYS, Policy
from cold_chain.rules import DATA_RULES, REVIEW_RULES, RULES
from cold_chain.values import duration, fixed, num, plain, plural, temp

DEDUP = ("The headline does not add findings that cover the same minutes of one subject (a "
         "storage unit, or a shipment): for each subject it takes the union of the time spans "
         f"of every finding that has one ({', '.join(SPAN_RULES)}), so a minute counts once "
         "however many rules mark it. The sum by finding and the overlap removed are shown "
         "on their own.")
MKT_FORMULA = ("MKT = (dH / R) / -ln((exp(-dH / (R T1)) + ... + exp(-dH / (R Tn))) / n), "
               "with each reading's temperature T in kelvin (deg C plus 273.15)")
LIMITS = (
    "The logger measures the air or the buffered probe where it sits, not the product: a "
    "short air excursion can leave product inside its range, and a long mild one can still "
    "matter.",
    "A reading stands for the time until the next one (one logging interval at most across "
    "a gap), so the start, end and length of an excursion are only as fine as the logging "
    "interval.",
    "MKT weights every reading equally. With gaps or a changed logging interval it leans "
    "toward the better covered hours, and it never replaces the excursion record or the "
    "manufacturer's stability data.",
    "Readings that step back in time are left out of every rule except CC012; readings "
    "timestamped after the export are kept and reported under CC012.",
    "Gaps are reported, never filled: time in a gap is unmonitored, not in range.",
    "Transit time is compared with the lane median in this export, so a lane that is always "
    "slow looks normal against itself.",
    "Ranges and budgets come from units.csv and must match the product actually stored or "
    "shipped; this tool does not know any product's stability data.",
)


def note(pol: Policy) -> str:
    """The footer. It says synthetic only when the policy says so."""
    head = (f"All data is synthetic: {pol.organisation}, its units, lanes and loggers are "
            "invented. " if pol.synthetic else f"Data from {pol.organisation}. ")
    return (head + "This is a review queue: each finding is a pattern in the logger data with "
            "likely causes to check, not a conclusion about any person. A decision about "
            "product use belongs to the pharmacist or QA lead under their own SOP and the "
            "manufacturer's stability data. Mean kinetic temperature is modeled on USP <1079>; "
            "nothing here claims compliance with it or with any regulation. Thresholds are "
            "local policy examples.")


def mkt_text(pol: Policy) -> str:
    h = pol.activation_energy_kj_mol * 1000 / R_J_PER_MOL_K
    return (f"{MKT_FORMULA}, dH the activation energy ({num(pol.activation_energy_kj_mol, 3)} "
            f"kJ/mol) and R = {R_J_PER_MOL_K} J/(mol K), so dH / R is {num(h, 0)} K. Every "
            "reading in the period counts once. The formula is modeled on USP <1079>; a "
            "period is a calendar month for a storage unit and the transit for a shipment.")


def _round(v: Any) -> Any:
    if isinstance(v, dict):
        return {str(k): _round(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_round(x) for x in v]
    if isinstance(v, bool) or v is None:
        return v
    if isinstance(v, float):
        return fixed(v, 2)
    if isinstance(v, datetime):
        return stamp(v)
    if isinstance(v, date):
        return v.isoformat()
    return v


def finding_dict(f: Finding, rank: int) -> dict[str, Any]:
    return {"rank": rank, "unit": f.unit, "subject": f.subject, "shipment": f.shipment,
            "rule": f.rule, "area": f.area, "title": f.title, "logger": f.logger,
            "start": stamp(f.start) if f.start else None,
            "end": stamp(f.end) if f.end else None, "minutes": f.minutes, "peak_c": f.peak,
            "degree_minutes": f.degree_minutes, "count": f.count, "period": f.period,
            "flagged_minutes": f.flagged, "text": f.text, "next_step": f.next_step,
            "likely_causes": list(f.causes), "minutes_by_day": f.days}


CSV_HEAD = ["rank", "unit", "subject", "rule", "area", "title", "logger", "start", "end",
            "minutes", "peak_c", "degree_minutes", "count", "period", "detail", "next_step",
            "likely_causes"]


def findings_csv(an: Analysis) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(CSV_HEAD)
    for k, f in enumerate(an.findings, 1):
        w.writerow([k, f.unit, f.subject, f.rule, f.area, f.title, f.logger,
                    stamp(f.start) if f.start else "", stamp(f.end) if f.end else "",
                    plain(f.minutes, 0), "" if f.peak is None else plain(f.peak, 1),
                    plain(f.degree_minutes, 0), f.count, f.period, f.text, f.next_step,
                    "; ".join(f.causes)])
    units = {u.logger: u.id for u in an.inputs.storage}
    for i in an.issues:
        w.writerow(["", units.get(i.logger, i.logger), i.logger, i.rule, "error",
                    RULES[i.rule].title, i.logger, "", "", "0", "", "0", 1, "",
                    f"{i.file} line {i.line}: {i.text}", RULES[i.rule].next_step, ""])
    return buf.getvalue()


def to_json(an: Analysis) -> str:
    counts = rule_counts(an)
    pol = an.policy
    t = {k: v for k, v in an.totals.items() if k != "rule_counts"}
    data: dict[str, Any] = {
        "tool": "cold-chain", "version": __version__, "note": note(pol),
        "organisation": pol.organisation, "synthetic": pol.synthetic, "policy": pol.name,
        "as_of": an.totals["as_of"],
        "thresholds": {k: getattr(pol, k) for k in THRESHOLD_KEYS},
        "story": {"quiet_weeks": pol.quiet_weeks, "min_weeks": pol.min_weeks,
                  "min_share_pct": pol.min_share_pct},
        "mkt": {"formula": mkt_text(pol), "activation_energy_kj_mol":
                pol.activation_energy_kj_mol, "gas_constant_j_per_mol_k": R_J_PER_MOL_K},
        "dedup": DEDUP, "limits": list(LIMITS), "totals": t,
        "rules": {r: {"area": RULES[r].area, "title": RULES[r].title, "count": counts[r]}
                  for r in RULES},
        "units": [{k: v for k, v in u.items() if k != "kind_name"} for u in an.units],
        "unit_months": an.months, "lanes": an.lanes, "shipments": an.shipments,
        "findings": [finding_dict(f, k) for k, f in enumerate(an.findings, 1)],
        "overlaps": an.overlaps,
        "minutes_out_of_range_by_day": an.heat,
        "stories": an.stories,
        "data_issues": [{"file": i.file, "line": i.line, "rule": i.rule, "logger": i.logger,
                         "text": i.text} for i in an.issues],
    }
    out = _round(data)
    # Policy values and constants are inputs, not results: keep them exact.
    out["thresholds"], out["mkt"] = data["thresholds"], data["mkt"]
    return json.dumps(out, indent=2, ensure_ascii=False) + "\n"


def _table(headers: list[str], rows: list[list[object]]) -> list[str]:
    cells = [[str(c) for c in r] for r in rows]
    widths = [max(len(h), *(len(r[i]) for r in cells)) if cells else len(h)
              for i, h in enumerate(headers)]
    out = ["  ".join(h.ljust(w) for h, w in zip(headers, widths, strict=True)).rstrip()]
    for r in cells:
        out.append("  ".join(c.ljust(w) for c, w in zip(r, widths, strict=True)).rstrip())
    return out


def headline(an: Analysis) -> list[str]:
    t = an.totals
    return [
        f"Storage units: {t['units']}; lanes: {t['lanes']} with {t['shipments']} shipments; "
        f"{t['days']} days from {t['start']} to {t['end']}, export taken {t['as_of']}.",
        f"Logger rows read: {t['rows_read']:,}; {t['data_issues']} had a data-quality error and "
        "were left out.",
        f"Findings to review: {t['findings']} ({t['by_area']['product']} product, "
        f"{t['by_area']['equipment']} equipment, {t['by_area']['logger']} logger).",
        f"Storage excursions reported: {t['excursions']} ({t['excursions_high']} above range, "
        f"{t['excursions_low']} below) on {t['units_with_excursions']} units and "
        f"{plural(t['excursion_days'], 'unit-day')}, {duration(t['excursion_minutes'])} out of "
        f"range in total; back in range for less than "
        f"{num(an.policy.excursion_rejoin_minutes, 0)} min continues the same excursion.",
        f"Shipments with an excursion in transit: {t['shipments_with_excursion']} of "
        f"{t['shipments']}.",
        f"Flagged time, deduplicated: {duration(t['flagged_minutes'])} "
        f"({duration(t['flagged_sum'])} if every finding were added; "
        f"{duration(t['flagged_overlap'])} of overlap removed).",
        f"Loggers overdue for calibration: {t['calibration_overdue']}; due within "
        f"{an.policy.calibration_due_days} days: {t['calibration_due_soon']}; with no "
        f"calibration record: {t['calibration_missing']}.",
        "Rules with no finding: " + (", ".join(t["quiet_rules"]) or "none") + ".",
    ]


def to_text(an: Analysis) -> str:
    counts = rule_counts(an)
    pol = an.policy
    out = [f"cold-chain report, {pol.organisation}, cold-chain {__version__}", "",
           *headline(an), "", DEDUP, "", "Stories found"]
    out += [f"- {s['text']}" for s in an.stories] or ["- No story found by the story finder."]
    out += ["", "Storage units"]
    out += _table(["Unit", "Kind", "Range", "Readings", "Mean", "MKT", "Out of range",
                   "Excursions", "Flagged, dedup.", "Findings"],
                  [[u["unit"], u["kind_name"], f"{num(u['low'])} to {num(u['high'])} C",
                    f"{u['readings']:,}", temp(u["mean"], 2), temp(u["mkt"], 2),
                    duration(u["out_minutes"]), u["excursions"], duration(u["flagged"]),
                    u["findings"]] for u in an.units])
    out += ["", "Lanes"]
    out += _table(["Lane", "Serves", "Shipments", "With an excursion", "Median transit",
                   "Mean in transit"],
                  [[x["lane"], x["serves"], x["shipments"], x["with_excursion"],
                    duration(x["median_transit"] or 0), temp(x["mean"], 2)] for x in an.lanes])
    out += ["", "Review queue (product first, then by degree-minutes and minutes)"]
    out += _table(["#", "Unit", "Subject", "Rule", "Start", "End", "Length", "Peak",
                   "Degree-min"],
                  [[k, f.unit, f.subject, f.rule, stamp(f.start), stamp(f.end),
                    duration(f.minutes) if f.minutes else "-", temp(f.peak),
                    num(f.degree_minutes, 0) if f.degree_minutes else "-"]
                   for k, f in enumerate(an.findings, 1)])
    out += ["", "What was seen, next step and likely causes to check"]
    for k, f in enumerate(an.findings, 1):
        out.append(f"{k}. {f.rule} {f.title}. {f.text}. Next step: {f.next_step}. "
                   f"Check: {'; '.join(f.causes)}.")
    out += ["", "Rules"]
    out += _table(["Rule", "Area", "Title", "Findings"],
                  [[r, RULES[r].area, RULES[r].title, counts[r]] for r in REVIEW_RULES])
    out += ["", "Data quality"]
    out += _table(["Rule", "Title", "Rows"], [[r, RULES[r].title, counts[r]] for r in DATA_RULES])
    out += [f"- {i.file} line {i.line}, {i.rule}: {i.text}" for i in an.issues]
    out += ["", "Mean kinetic temperature", mkt_text(pol)]
    out += ["", "Limits"] + [f"- {a}" for a in LIMITS]
    out += ["", note(pol), ""]
    return "\n".join(out)
