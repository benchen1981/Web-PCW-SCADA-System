"""Minute-level PCW drift inference defined by the 2026-11-20 update spec.

The input is exactly 70 completed, qualified minute means ordered from
``t-70`` through ``t-1``.  The first 60 values form the reference window and
the last 10 values form the recent window.  Values equal to Avg60 are not
counted because both counters use a strict greater-than comparison.
"""
from __future__ import annotations

from dataclasses import dataclass
import statistics
from typing import Literal, Protocol, Sequence


class MinutePoint(Protocol):
    v: float
    good: bool

DriftLevel = Literal["NONE", "HI", "HIHI", "INSUFFICIENT_DATA"]
MODEL_VERSION = "chapter3-v1.2-two-independent-results"
WINDOW_MINUTES = 70
REFERENCE_MINUTES = 60
RECENT_MINUTES = 10
N_SATURATED = 999.0


@dataclass(frozen=True)
class MinuteDriftResult:
    avg60: float | None
    y: int | None
    x1: int | None
    x2: float | None
    n: float | None
    level: DriftLevel
    quality_status: str
    zero_denominator: bool
    model_version: str = MODEL_VERSION

    @property
    def valid(self) -> bool:
        return self.level != "INSUFFICIENT_DATA"


def evaluate_minute_drift(
    window: Sequence[MinutePoint],
    threshold: float = 2.0,
    second_threshold: float = 2.5,
) -> MinuteDriftResult:
    """Evaluate one PT at one whole-minute inference time.

    Missing or non-GOOD minute means invalidate the whole inference.  This is
    intentionally stricter than the previous 80% quality-ratio rule.
    """
    if not (0 < threshold < second_threshold):
        raise ValueError("require 0 < threshold < second_threshold")
    if len(window) != WINDOW_MINUTES or any(not p.good for p in window):
        return MinuteDriftResult(
            avg60=None,
            y=None,
            x1=None,
            x2=None,
            n=None,
            level="INSUFFICIENT_DATA",
            quality_status="INSUFFICIENT_DATA",
            zero_denominator=False,
        )

    reference = [float(p.v) for p in window[:REFERENCE_MINUTES]]
    recent = [float(p.v) for p in window[REFERENCE_MINUTES:]]
    # Compatibility field name retained; the baseline is now a median.
    avg60 = float(statistics.median(reference))
    x1 = sum(1 for value in reference if value > avg60)
    y = sum(1 for value in recent if value > avg60)
    x2 = x1 / 6.0
    zero_denominator = x1 == 0

    if x1 == 0:
        n = N_SATURATED if y > 0 else 0.0
    else:
        n = y / x2

    # The unrounded ratio is compared with the same configurable thresholds
    # used by integrated trend output. A zero denominator stays invalid.
    if x1 > 0 and n >= second_threshold:
        level: DriftLevel = "HIHI"
    elif x1 > 0 and n >= threshold:
        level = "HI"
    else:
        level = "NONE"

    return MinuteDriftResult(
        avg60=avg60,
        y=y,
        x1=x1,
        x2=x2,
        n=n,
        level=level,
        quality_status="GOOD",
        zero_denominator=zero_denominator,
    )
