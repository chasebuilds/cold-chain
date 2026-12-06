"""A small clean site for the tests: one fridge, one freezer and one lane with five trips.

The default world fires no rule: every reading moves a little (never by a door-sized step,
never the same value twice in a row), there are no gaps, every logger is calibrated, and
every shipment takes the same time. Each builder takes a function that changes readings, so
a test changes one thing and looks for one finding.
"""

import csv
import io
from dataclasses import replace
from datetime import datetime, timedelta
from functools import lru_cache

from cold_chain.analysis import analyze
from cold_chain.loader import load_text
from cold_chain.policy import default_policy, parse_as_of

POLICY = default_policy()
START = datetime(2026, 1, 5)  # a Monday, standard time
UNITS_CSV = ("unit,kind,serves,product,low_c,high_c,budget_minutes,logger\n"
             "FR-T,fridge,Test room,Test stock,2,8,120,TL-1\n"
             "FZ-T,freezer,Test room,Test frozen stock,-25,-15,240,TL-2\n"
             "LN-T,lane,Depot to branch,Test stock,2,8,60,\n")
CAL_CSV = ("logger,last_calibrated,interval_days\n"
           "TL-1,2026-01-01,365\nTL-2,2026-01-01,365\nSL-1,2026-01-01,365\n")
WAVE = (-0.3, -0.1, 0.1, 0.3, 0.2, 0.0, -0.2)  # small steps, never twice the same in a row


def iso(local, offset=-300):
    sign = "-" if offset < 0 else "+"
    hh, mm = divmod(abs(offset), 60)
    return local.strftime("%Y-%m-%dT%H:%M") + f"{sign}{hh:02d}:{mm:02d}"


def series(base=4.5, days=7, fn=None, start=START, step=15, offset=-300):
    """Logger CSV text. fn(i, local, value) returns a new value, None to keep it, or False to
    drop the reading."""
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["timestamp", "temp_c"])
    for i in range(days * 24 * 60 // step):
        local = start + timedelta(minutes=step * i)
        v = base + WAVE[i % len(WAVE)]
        if fn:
            got = fn(i, local, v)
            if got is False:
                continue
            if got is not None:
                v = got
        w.writerow([iso(local, offset), f"{v:.1f}"])
    return buf.getvalue()


def trips(n=5, hours=3.0, start=START, extra=None):
    """shipments.csv text and the trip windows: one trip a day at 08:00 on logger SL-1."""
    rows, windows = ["shipment,lane,logger,departed,arrived"], []
    for k in range(n):
        dep = start + timedelta(days=k, hours=8)
        h = (extra or {}).get(k, hours)
        arr = dep + timedelta(hours=h)
        rows.append(f"S{k + 1},LN-T,SL-1,{iso(dep)},{iso(arr)}")
        windows.append((dep, arr))
    return "\n".join(rows) + "\n", windows


def ship_series(windows, fn=None, base=5.0, step=10):
    """The shipping logger: readings from 20 min before departure to 20 min after arrival."""
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["timestamp", "temp_c"])
    for k, (dep, arr) in enumerate(windows):
        t, i = dep - timedelta(minutes=20), 0
        while t <= arr + timedelta(minutes=20):
            v = base + WAVE[i % len(WAVE)]
            if fn:
                got = fn(k, t, v, dep, arr)
                if got is False:
                    t += timedelta(minutes=step)
                    i += 1
                    continue
                if got is not None:
                    v = got
            w.writerow([iso(t), f"{v:.1f}"])
            t += timedelta(minutes=step)
            i += 1
    return buf.getvalue()


def texts(fridge=None, freezer=None, ship=None, days=7, units=UNITS_CSV, cal=CAL_CSV,
          n_trips=5, trip_hours=3.0, extra=None, loggers=None):
    ships, windows = trips(n_trips, trip_hours, extra=extra)
    lg = {"TL-1": series(4.5, days, fridge), "TL-2": series(-20.0, days, freezer),
          "SL-1": ship_series(windows, ship)}
    lg.update(loggers or {})
    return units, ships, cal, lg


def load(**kw):
    return load_text(*texts(**kw))


def policy(**kw):
    if isinstance(kw.get("as_of"), str):
        kw["as_of"] = parse_as_of(kw["as_of"])
    return replace(default_policy(), **kw)


def run(pol=POLICY, **kw):
    return analyze(load(**kw), pol)


def rules_of(pol=POLICY, **kw):
    an = run(pol, **kw)
    return sorted({f.rule for f in an.findings} | {i.rule for i in an.issues})


def of(an, rule):
    return [f for f in an.findings if f.rule == rule]


def window(day, h0, m0, h1, m1, value):
    """A reading function: `value` (a number or a function of the old value) on one day
    index between two clock times."""
    def fn(i, local, v):
        if (local - START).days == day and h0 * 60 + m0 <= local.hour * 60 + local.minute \
                < h1 * 60 + m1:
            return value(v) if callable(value) else value
        return None
    return fn


@lru_cache(maxsize=8)
def demo_run(seed=None):
    """The demo generated and analyzed once per seed for the whole session."""
    from cold_chain import demo
    from cold_chain.policy import parse_policy

    d = demo.generate(demo.SEED if seed is None else seed)
    return d, analyze(load_text(*d.texts()), parse_policy(d.policy))
