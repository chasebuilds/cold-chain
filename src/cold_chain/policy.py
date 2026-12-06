"""Thresholds, the organisation name and the synthetic flag, read from a small TOML file.

Every number here is a local example to tune against your own SOP, not a standard. The mean
kinetic temperature is modeled on USP <1079>; the thresholds are not taken from it.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

POLICY_TOML = """\
# cold-chain policy. Every value is a local example to tune, not a standard.
name = "Example policy (local thresholds, not a standard)"
organisation = "Your organisation"
synthetic = false                  # true only for generated data, never for a real export
# as_of = "2026-07-27T09:00-04:00" # when the export was taken (default: the latest reading)

[thresholds]
excursion_min_minutes = 30         # CC001/CC002: shortest storage excursion that is reported
shipment_min_minutes = 20          # CC010: shortest in-transit excursion that is reported
excursion_rejoin_minutes = 60      # CC001/CC002/CC010: back in range for less is one excursion
activation_energy_kj_mol = 83.144  # CC004: activation energy for mean kinetic temperature
mkt_margin_c = 0                   # CC004: report a period whose MKT is above high_c less this
spike_rise_c = 2                   # CC005: rise from one reading to the next that is a spike
spike_recover_minutes = 45         # CC005: back near the level before within this
spikes_per_day = 6                 # CC005: a day with this many spikes is a busy day
spike_days_per_week = 2            # CC005: busy days in a week before it is reported
defrost_rise_c = 4                 # CC006: freezer rise above its 2-hour median for a defrost
defrost_recover_c = 1.5            # CC006: back within this of that median ends the cycle
defrost_max_minutes = 90           # CC006: a cycle longer than this runs long
defrost_recovery_minutes = 60      # CC006: peak to recovered longer than this is slow
defrost_slow_per_week = 3          # CC006: long or slow cycles in a week before it is reported
flatline_minutes = 240             # CC007: identical readings for this long
calibration_due_days = 30          # CC008: report loggers due within this many days
gap_minutes = 60                   # CC009: time between two readings that is a gap
transit_slack_pct = 50             # CC011: transit longer than the lane median by this share
clock_tolerance_minutes = 5        # CC012: later than as_of by more than this is in the future

[story]
quiet_weeks = 4                    # a story must start after this many weeks of data
min_weeks = 4                      # and show in at least this many weeks
min_share_pct = 50                 # of the weeks (or shipments) after it starts
"""

THRESHOLD_KEYS = ("excursion_min_minutes", "shipment_min_minutes", "excursion_rejoin_minutes",
                  "activation_energy_kj_mol",
                  "mkt_margin_c", "spike_rise_c", "spike_recover_minutes", "spikes_per_day",
                  "spike_days_per_week", "defrost_rise_c", "defrost_recover_c",
                  "defrost_max_minutes", "defrost_recovery_minutes", "defrost_slow_per_week",
                  "flatline_minutes", "calibration_due_days", "gap_minutes",
                  "transit_slack_pct", "clock_tolerance_minutes")
INT_KEYS = {"spikes_per_day", "spike_days_per_week", "defrost_slow_per_week",
            "calibration_due_days"}
ZERO_OK = {"excursion_rejoin_minutes", "mkt_margin_c", "calibration_due_days",
           "clock_tolerance_minutes", "transit_slack_pct"}
STORY_KEYS = ("quiet_weeks", "min_weeks", "min_share_pct")


class PolicyError(ValueError):
    pass


@dataclass(frozen=True)
class Policy:
    name: str = "Example policy (local thresholds, not a standard)"
    organisation: str = "Your organisation"
    synthetic: bool = False
    as_of: datetime | None = None
    excursion_min_minutes: float = 30
    shipment_min_minutes: float = 20
    excursion_rejoin_minutes: float = 60
    activation_energy_kj_mol: float = 83.144
    mkt_margin_c: float = 0
    spike_rise_c: float = 2
    spike_recover_minutes: float = 45
    spikes_per_day: int = 6
    spike_days_per_week: int = 2
    defrost_rise_c: float = 4
    defrost_recover_c: float = 1.5
    defrost_max_minutes: float = 90
    defrost_recovery_minutes: float = 60
    defrost_slow_per_week: int = 3
    flatline_minutes: float = 240
    calibration_due_days: int = 30
    gap_minutes: float = 60
    transit_slack_pct: float = 50
    clock_tolerance_minutes: float = 5
    quiet_weeks: int = 4
    min_weeks: int = 4
    min_share_pct: float = 50


def _number(where: str, v: Any, zero_ok: bool = False) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise PolicyError(f"{where}: expected a number, got {v!r}")
    if v < 0 or (not zero_ok and v == 0):
        raise PolicyError(f"{where}: must be above zero, got {v!r}")
    return float(v)


def _text(data: dict[str, Any], key: str) -> str:
    v = data[key]
    if not isinstance(v, str) or not v.strip():
        raise PolicyError(f"{key}: expected text")
    return v.strip()


def parse_policy(text: str) -> Policy:
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise PolicyError(f"policy is not valid TOML: {e}") from e
    known = {"name", "organisation", "synthetic", "as_of", "thresholds", "story"}
    extra = set(data) - known
    if extra:
        raise PolicyError(f"unknown policy key: {sorted(extra)[0]}")
    kw: dict[str, Any] = {}
    for key in ("name", "organisation"):
        if key in data:
            kw[key] = _text(data, key)
    if "synthetic" in data:
        if not isinstance(data["synthetic"], bool):
            raise PolicyError("synthetic: expected true or false")
        kw["synthetic"] = data["synthetic"]
    if "as_of" in data:
        kw["as_of"] = parse_as_of(data["as_of"])
    for k, v in data.get("thresholds", {}).items():
        if k not in THRESHOLD_KEYS:
            raise PolicyError(f"unknown threshold: {k}")
        n = _number(f"thresholds.{k}", v, zero_ok=k in ZERO_OK)
        if k in INT_KEYS:
            if n != int(n):
                raise PolicyError(f"thresholds.{k}: expected a whole number")
            kw[k] = int(n)
        else:
            kw[k] = n
    if kw.get("transit_slack_pct", 0) > 1000:
        raise PolicyError("thresholds.transit_slack_pct: at most 1000")
    for k, v in data.get("story", {}).items():
        if k not in STORY_KEYS:
            raise PolicyError(f"unknown story setting: {k}")
        n = _number(f"story.{k}", v)
        if k == "min_share_pct":
            if n > 100:
                raise PolicyError("story.min_share_pct: at most 100")
            kw[k] = n
        else:
            if n != int(n):
                raise PolicyError(f"story.{k}: expected a whole number")
            kw[k] = int(n)
    return Policy(**kw)


def parse_as_of(v: Any) -> datetime:
    """An ISO 8601 date and time with its UTC offset (TOML dates are accepted too)."""
    if isinstance(v, datetime):
        dt = v
    elif isinstance(v, str):
        try:
            dt = datetime.fromisoformat(v.strip())
        except ValueError as e:
            raise PolicyError(f"as_of: not an ISO 8601 date and time: {v!r}") from e
    else:
        raise PolicyError(f"as_of: expected a date and time with its UTC offset, got {v!r}")
    if dt.tzinfo is None:
        raise PolicyError("as_of: needs a UTC offset, such as 2026-07-27T09:00-04:00")
    return dt


def default_policy() -> Policy:
    return parse_policy(POLICY_TOML)


def load_policy(path: str | Path | None) -> Policy:
    if path is None:
        return default_policy()
    p = Path(path)
    if not p.is_file():
        raise PolicyError(f"policy file not found: {p}")
    return parse_policy(p.read_text(encoding="utf-8"))
