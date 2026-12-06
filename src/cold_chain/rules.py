"""Rule catalogue: what each rule flags, where it applies, what it means for product, and the
likely causes to check. A finding is a pattern in the logger data for a person to review; the
decision about any product belongs to the pharmacist or QA lead under their own SOP and the
manufacturer's stability data."""

from __future__ import annotations

from dataclasses import dataclass

AREAS = {"product": "product", "equipment": "equipment", "logger": "logger"}
PRIORITY = {"product": 1, "equipment": 2, "logger": 3}


@dataclass(frozen=True)
class Rule:
    id: str
    area: str  # product, equipment or logger; "error" for data-quality rules
    title: str
    applies: str
    next_step: str  # what the reviewer does with product, never a decision about it
    causes: tuple[str, ...] = ()

    @property
    def priority(self) -> int:
        return PRIORITY.get(self.area, 4)


REVIEW_STOCK = ("Review the stock stored in this unit during this time before use, against "
                "your SOP and the manufacturer's stability data")
REVIEW_SHIPMENT = ("Review this shipment's product before use or release, against your SOP "
                   "and the manufacturer's stability data")

CC = (
    Rule("CC001", "product", "Above range excursion", "storage units",
         REVIEW_STOCK,
         ("door left ajar or a long restocking session",
          "a unit losing capacity: door gasket, condenser coil, fan or compressor",
          "a probe placed near the door or the evaporator outlet")),
    Rule("CC002", "product", "Below range excursion", "storage units",
         REVIEW_STOCK,
         ("thermostat set too low or a relay that holds the compressor on",
          "product stored against the back wall or the evaporator",
          "a probe touching a cold surface")),
    Rule("CC003", "product", "Cumulative time out of range over budget",
         "storage units by month, shipments",
         "Compare the total time out of range with the product's allowed excursion budget "
         "before use",
         ("many short excursions that are each under the reporting minimum",
          "a budget in units.csv that does not match the product now stored",
          "a unit or lane running close to its limit")),
    Rule("CC004", "product", "Mean kinetic temperature above range",
         "storage units by month, shipments",
         "Use the MKT as one input to the stability review; it does not replace the "
         "excursion record",
         ("a unit or lane that runs warm for long stretches",
          "several excursions in one period",
          "a range in units.csv that does not match the product")),
    Rule("CC005", "equipment", "Repeated door-open spikes", "storage units by week",
         "No product decision by itself; check door habits and the unit's recovery",
         ("busy hours with the door opened often or held open",
          "a door that does not close by itself or a worn gasket",
          "restocking without staging the order first")),
    Rule("CC006", "equipment", "Defrost cycles long or slow to recover", "freezers by week",
         "No product decision by itself; ask maintenance to check the defrost and "
         "refrigeration cycle",
         ("evaporator icing or a defrost heater or termination sensor fault",
          "a condenser coil that needs cleaning or a weak compressor",
          "a defrost schedule set longer than the unit needs")),
    Rule("CC007", "logger", "Logger flatline", "every logger",
         "Treat the flat period as unmonitored time when reviewing stock",
         ("a probe or logger that stopped sampling but kept writing its last value",
          "a probe cable fault", "a logger in a buffered vial frozen solid")),
    Rule("CC008", "logger", "Logger calibration overdue or due soon", "every logger in use",
         "Plan the calibration; readings after the due date carry more doubt",
         ("calibration certificate not filed", "logger missed in the calibration round",
          "calibration.csv not updated after the last calibration")),
    Rule("CC009", "logger", "Gap in logging", "storage loggers, shipments in transit",
         "Treat the gap as unmonitored time when reviewing stock",
         ("battery change or a flat battery", "logger memory full or not restarted after a "
          "download", "logger removed for calibration with no spare")),
    Rule("CC010", "product", "Shipment out of range in transit", "shipments",
         REVIEW_SHIPMENT,
         ("vehicle refrigeration not keeping up on hot days",
          "packing not pre-conditioned or the wrong pack-out for the season",
          "the shipment waiting on a dock or in a vehicle with the engine off")),
    Rule("CC011", "equipment", "Transit time long against the lane median", "shipments",
         "Check whether the pack-out is qualified for this transit time",
         ("a delay, a missed handover or a route change",
          "departed or arrived times entered late",
          "a lane whose normal transit time has changed")),
    Rule("CC012", "logger", "Logger clock drift", "every logger",
         "Confirm the real time of any excursion near the affected readings",
         ("logger clock not set at the last download, or drifting",
          "a logger moved between time zones or reset", "an export that merged two downloads")),
)

DQ = (
    Rule("DQ001", "error", "Unreadable timestamp", "logger rows",
         "Fix the export; the row is left out", ()),
    Rule("DQ002", "error", "Unreadable temperature", "logger rows",
         "Fix the export; the row is left out", ()),
    Rule("DQ003", "error", "Duplicate row", "logger rows",
         "The later copy is left out", ()),
)

RULES = {r.id: r for r in (*CC, *DQ)}
REVIEW_RULES = tuple(r.id for r in CC)
DATA_RULES = tuple(r.id for r in DQ)
EXCURSION_RULES = ("CC001", "CC002", "CC010")
