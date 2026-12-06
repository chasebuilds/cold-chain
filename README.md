# cold-chain

[![ci](https://github.com/chasebuilds/cold-chain/actions/workflows/ci.yml/badge.svg)](https://github.com/chasebuilds/cold-chain/actions) ![python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue) ![license MIT](https://img.shields.io/badge/license-MIT-green)

Cold-chain temperature logger review for a pharmacy group or a small food or pharma
distributor. It reads the exports the data loggers already write (one CSV of timestamped
temperatures per logger), the list of storage units and shipping lanes with their ranges and
excursion budgets, the shipment list and the calibration record. Twelve review rules `CC001` to
`CC012` find excursions above and below range with their start, end, length, peak and
degree-minutes, cumulative time out of range against the budget, mean kinetic temperature (MKT)
per unit per month and per shipment, modeled on USP <1079>, repeated door-open spikes, defrost
cycles that run long or recover slowly, logger flatlines, calibration overdue or due soon, gaps
in logging, shipments out of range in transit, transit times long against the lane median and
logger clock drift. Three data-quality rules `DQ001` to `DQ003` list export rows that cannot be
read. Output is text, JSON, CSV and a single-file HTML report with inline SVG charts, tabs, and
light and dark themes.

**Who it's for:** a pharmacist in charge, a QA lead or a warehouse supervisor with a folder of
logger downloads and no time to scroll them, who wants a review queue: which excursion to look
at first, how long and how warm it was, and which stock to review before use.

**All data in this repository is synthetic.** The demo comes from a seeded generator in the
repo and describes Synthetic Cold Chain Co. (fictional): two pharmacy fridges in two branch
pharmacies, two freezers and a walk-in cooler at a central depot, and three shipping lanes
with a logger in every shipment. There are no real places, companies, products, staff or people
anywhere in the files. Do not put a real logger export into the demo folders, an issue or a
pull request. The demo policy says `synthetic = true`; the built-in policy for real data says
`false`, and only then do the reports call the data synthetic.

**This is a review queue, not a verdict.** A finding is a pattern in the logger data with
likely causes to check, not a judgment about the stock or anyone who handles it: an excursion
can be a door left open, a unit losing capacity or a logger in the wrong place. Product flagged
here is for review before use; whether it can be used is a decision for the pharmacist or QA
lead under their own SOP and the manufacturer's stability data. Mean kinetic temperature is
modeled on USP <1079>; nothing here claims compliance with it or with any regulation. Every
threshold in `policy.toml` is a local example, not a standard.

![Overview of the cold-chain report, light theme](docs/overview-light.png)

![Units tab with each unit's daily range and the heatmap of excursion minutes, dark theme](docs/units-dark.png)

[Live example report](https://chasebuilds.github.io/cold-chain/example-report.html) (the committed demo, rendered from synthetic data).

## What it answers

Numbers below are from the committed synthetic demo (`examples/demo`, 148 days from 2026-03-02
to 2026-07-27, 5 storage units and 3 lanes with 119 shipments, with the daylight saving change
on 2026-03-08 inside the window).

- How clean are the logs? 81,291 logger rows read from 11 loggers; 6 rows have a data-quality error and leave the analysis: two unreadable timestamps, two logger error values (`ERR` and `-999.0`) and two duplicate rows from a download read twice.
- What should be reviewed first? 120 findings (97 product, 16 equipment, 7 logger), product first and then by degree-minutes. The top of the queue is LN-2 shipments in June and July, the longest out of range for 13 h 30 min with a peak of 10.3 C.
- How much time was out of range? 61 storage excursions with a run of at least 30 min (60 above range, 1 below) on 5 units and 57 unit-days, 121 h 45 min out of range in total; 10 of 119 shipments had an excursion in transit. A return to range shorter than 60 min continues the same excursion, so FR-1's warm afternoons in July are one finding each, not three or four: counted run by run, the same data gives 91 excursions.
- How much time is flagged? 384 h 57 min of unit and shipment time with at least one finding, deduplicated. Adding the findings one by one gives 574 h 39 min; 189 h 42 min of that is the same minutes counted under two or three rules (an excursion that is also part of the month over budget, a slow defrost inside an excursion), so the headline leaves it out and shows it on its own.
- Did any unit run warm on average? 0 of 25 unit-months have an MKT above range; the highest is FR-1 in 2026-07 at 6.82 C. Six LN-2 shipments have a transit MKT above 8 C.
- What changed, and when? The story finder looks at the weekly figures for a change that starts after the first four weeks and keeps coming back. It finds three, from the data alone:
  - FR-1 runs warmer from the week of 2026-06-01: above-range excursions in 8 of the 9 weeks since (89%) against 0 of the 13 weeks before, growing from 52 min on average to 312 min, while the weekly mean went from 4.81 C to 6.70 C.
  - FZ-1 recovers more slowly after each defrost from the week of 2026-06-01: the median time from the defrost peak back to the level before went from 30 min to 75 min, and 72 of 169 cycles took more than 60 min against 3 of 254 before.
  - LN-2 shipments run out of range from 2026-06-12 to 2026-07-03: 6 of 7 shipments in those weeks (86%) against 3 of 32 outside them, at a mean of 8.21 C in transit against 4.98 C.
- Which rules stayed quiet? Door-open spikes (CC005) fire in no week. Every unit has door spikes, and WC-1 has 5 days with 6 or more, but never two such days in one week; before June, FR-1's door openings reach 8 to 11 C on 12 days, each for one reading (15 min), under the 30 min an excursion needs.
- Anything smaller? FR-2's logger read one value for 7 h 30 min (a flatline), WC-1 has a 5 h 45 min gap, FZ-2's logger clock stepped back twice at downloads and its last readings are stamped after the export, two loggers are overdue for calibration and one is due within 30 days.

Planted in the demo (in `src/cold_chain/demo.py`, as behaviour, not answers): FR-1 loses capacity from 2026-05-11, so it warms most on busy afternoons and its door-open spikes recover more slowly; FZ-1's defrost recovery slows from 2026-04-20; the LN-2 van runs warm on about three summer trips in four from 2026-06-08 to 2026-07-19; the FZ-2 logger clock runs 3 minutes a day fast and is set back at two downloads. Noise that should rarely fire is planted too: compressor cycling, defrost cycles, door openings in working hours with quieter weekends, restocking sessions, a stuck relay now and then, warm first readings when a box is packed late, delayed shipments, 0.3% of readings dropped one at a time, and the daylight saving change. Some of it fires, as noise does in real logs: the month-over-budget rule catches FZ-1's and WC-1's defrost and door peaks in quiet months too.

- Stdlib only at runtime (Python 3.11+). No dependencies.
- 1292 tests (the suite collects 1292 when this was written), ruff clean.
- Everything is deterministic: the generator is seeded with `random.Random(int)`, times are read with their UTC offsets and measured in real minutes, and every rule is plain code.
- Related: [hvac-fdd](https://chasebuilds.github.io/hvac-fdd/example-report.html), HVAC fault detection on building trend logs, and [supply-par](https://chasebuilds.github.io/supply-par/example-report.html), a supply par level review, both built the same way.

## Quickstart

```text
pip install -e ".[dev]"
cold-chain demo examples/demo
cold-chain analyze examples/demo
cold-chain check examples/demo
cold-chain check examples/demo --rule CC001 --unit FR-1
cold-chain report examples/demo
cold-chain report examples/demo --format html -o report.html
cold-chain report examples/demo --format json
cold-chain report examples/demo --format csv
cold-chain policy -o my-policy.toml
cold-chain analyze my-loggers --policy my-policy.toml --as-of 2026-07-27T09:00-04:00
cold-chain rules
```

`python -m cold_chain` works the same without installing the script. `analyze` writes
`report.html`, `report.json`, `report.txt` and `findings.csv` to `<folder>/out` (or `-o`).
`check` writes every finding as CSV and exits 1 when any data-quality error exists; review
findings alone exit 0. A folder's own `policy.toml` is used when there is one. The HTML report
opens a tab from the query string, such as `report.html?tab=units&theme=dark`.

## Input

A folder with three reference files and one logger file per logger. Reference files must be
right: any error stops the run with its line number. A logger row with an error is left out and
listed under `DQ001` to `DQ003`.

`units.csv`: `unit, kind, serves, product, low_c, high_c, budget_minutes, logger`. Kind is
`fridge`, `freezer`, `cooler` or `lane`. `low_c` and `high_c` are the allowed range;
`budget_minutes` is the cumulative time out of range allowed a month for a storage unit, or per
shipment for a lane. A storage unit names its fixed logger; a lane has none.

`shipments.csv`: `shipment, lane, logger, departed, arrived`, one row per shipment, with the
times as ISO 8601 with the UTC offset. A shipping logger can make many trips, never two at once.

`calibration.csv`: `logger, last_calibrated, interval_days`.

`loggers/<serial>.csv`: `timestamp, temp_c`. Timestamps are ISO 8601 with the UTC offset
(`2026-03-08T03:00-04:00`), so the daylight saving change is neither a gap nor a duplicate.
Temperatures are degrees C.

## Definitions

| Term | Meaning |
| --- | --- |
| reading | one logger row; it stands for the time until the next reading, or one logging interval (the median step) across a gap |
| excursion | a run of readings outside the range, from the first reading out to the first reading back in range; runs back in range for less than `excursion_rejoin_minutes` (60), with no gap in logging, are one excursion whose length is its time out of range; reported when one of its runs lasts at least `excursion_min_minutes` (30) in storage or `shipment_min_minutes` (20) in transit |
| peak | the warmest reading of an excursion above range, the coldest of one below |
| degree-minutes | the sum over the excursion of how far each reading is past the limit times its minutes; the queue is sorted by it |
| cumulative time | every minute out of range in a month (or a shipment), reported excursions or not, against `budget_minutes` |
| MKT | mean kinetic temperature, modeled on USP <1079>, over the readings of a unit's month or a shipment's transit, with `activation_energy_kj_mol` (83.144) |
| transit | departed to arrived in real minutes; only readings in that window count for the shipment |
| deduplicated | for each subject (a storage unit or a shipment), the union of the time spans of its findings, instead of their sum; the overlap removed is reported on its own |
| story | a change in the weekly figures that starts after `quiet_weeks` (4) weeks, shows in at least `min_weeks` (4) weeks and at least `min_share_pct` (50%) of the weeks or shipments after it, and is rare before |

The MKT formula, stated in every report:

MKT = (dH / R) / -ln((exp(-dH / (R T1)) + ... + exp(-dH / (R Tn))) / n), with each
reading's temperature T in kelvin, dH the activation energy and R = 8.3144 J/(mol K), so with
the default dH / R is 10,000 K. Every reading counts once.

## Rules

| Rule | Area | What it flags |
| --- | --- | --- |
| CC001 | product | Above range excursion in a storage unit for at least 30 minutes |
| CC002 | product | Below range excursion in a storage unit for at least 30 minutes |
| CC003 | product | Cumulative time out of range over budget: a storage unit's month or a shipment over `budget_minutes` |
| CC004 | product | Mean kinetic temperature above range: a unit-month or a shipment with MKT above `high_c` less `mkt_margin_c` (0) |
| CC005 | equipment | Repeated door-open spikes: rises of `spike_rise_c` (2 C) that recover within `spike_recover_minutes` (45), at least `spikes_per_day` (6) a day on `spike_days_per_week` (2) days of a week |
| CC006 | equipment | Defrost cycles long or slow to recover: a cycle starts when a freezer rises `defrost_rise_c` (4 C) above its 2-hour median and ends back within `defrost_recover_c` (1.5 C) of it; cycles longer than `defrost_max_minutes` (90) or slower than `defrost_recovery_minutes` (60) from peak to recovered, `defrost_slow_per_week` (3) or more in a week |
| CC007 | logger | Logger flatline: the same reading for `flatline_minutes` (240) or more |
| CC008 | logger | Logger calibration overdue or due soon: within `calibration_due_days` (30) of the export |
| CC009 | logger | Gap in logging of `gap_minutes` (60) or more, in storage or in transit |
| CC010 | product | Shipment out of range in transit for at least 20 minutes |
| CC011 | equipment | Transit time long against the lane median: longer by `transit_slack_pct` (50%) |
| CC012 | logger | Logger clock drift: readings that step back in time, or stamped more than `clock_tolerance_minutes` (5) after the export |
| DQ001 | error | Unreadable timestamp: not ISO 8601 with a UTC offset |
| DQ002 | error | Unreadable temperature: not a number, or outside -90 to 60 C |
| DQ003 | error | Duplicate row: the same instant and value twice (the later copy is left out) |

## Limits

The logger measures the air or the buffered probe where it sits, not the product: a short air
excursion can leave product inside its range, and a long mild one can still matter. Start, end
and length are only as fine as the logging interval. MKT weights every reading equally and
never replaces the excursion record or the manufacturer's stability data. Gaps are reported,
never filled: time in a gap is unmonitored, not in range. Transit time is compared with the
lane median in the same export, so a lane that is always slow looks normal against itself.
Ranges and budgets come from `units.csv`; this tool knows no product's stability data.

## Scope

This is an analytics sketch built from general knowledge of how pharmacy fridges, freezers and
cold rooms behave and how temperature excursions and mean kinetic temperature are described in
public literature. It is not a monitoring system, not a validated or qualified system, not a
regulatory record and not a judgment about any person. It reads a folder of logger exports and
points at patterns; the pharmacist or QA lead decides what they mean for the stock.

## Development

```text
python -m venv .venv
.venv/bin/pip install -e ".[dev]"     # on Windows: .venv\Scripts\pip
ruff check .
python -m pytest
```

The tests also run without installing: `pyproject.toml` puts `src` on the path, and the tests
that start `python -m cold_chain` set `PYTHONPATH` for the child. The demo is regenerated byte
for byte by `cold-chain demo examples/demo`; a test compares it with the committed files, and
`docs/example-report.html` is the same file as `examples/demo/out/report.html`.
