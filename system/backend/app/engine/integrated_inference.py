"""Shared-feature bidirectional drift and continuous time-to-limit inference."""
from __future__ import annotations

import math
import statistics
from dataclasses import dataclass
from typing import Literal, Optional, Sequence

from app.config.topology import EngineeringLimits

Direction = Literal["HI", "LO"]
MODEL_VERSION = "integrated-bidirectional-v1.2-two-results-thesis-synced"


@dataclass(frozen=True)
class IntegratedParams:
    b_min: float = 0.002
    horizon_minutes: float = 30.0
    minimum_ttl_minutes: float = 5.0
    drift_threshold: float = 2.0
    drift_second_threshold: float = 2.5
    shift_gate_pct: float = 0.08

    forecast_min_direction_ratio: Optional[float] = None

    def validate(self) -> None:
        if self.b_min <= 0:
            raise ValueError("b_min must be > 0")
        if self.minimum_ttl_minutes < 0 or self.horizon_minutes < self.minimum_ttl_minutes:
            raise ValueError("invalid TTL range")
        if not (math.isfinite(self.drift_threshold) and math.isfinite(self.drift_second_threshold)
                and 0 < self.drift_threshold < self.drift_second_threshold):
            raise ValueError("require 0 < drift_threshold < drift_second_threshold")
        if not (0.0 <= self.shift_gate_pct < 1.0):
            raise ValueError("require 0 <= shift_gate_pct < 1")


@dataclass(frozen=True)
class SharedFeatures:
    reference_valid: bool
    recent_valid: bool
    m60: Optional[float]
    x1_up: Optional[int]
    y_up: Optional[int]
    n_up: Optional[float]
    x1_down: Optional[int]
    y_down: Optional[int]
    n_down: Optional[float]
    zero_denominator_up: bool
    zero_denominator_down: bool
    recent_median: Optional[float]
    median_shift: Optional[float]


@dataclass(frozen=True)
class IntegratedResult:
    tag_id: str
    evaluation_time: str
    model_version: str
    direction: Optional[Direction]
    limit_value: Optional[float]
    estimated_minutes: Optional[float]
    slope: Optional[float]
    fitted_at_t: Optional[float]
    rmse: Optional[float]
    drift_valid: bool
    drift_support_valid: bool
    output_path: str
    reason: str
    message: Optional[str]
    features: SharedFeatures


def _ratio(x1: int, y: int) -> tuple[Optional[float], bool]:
    if x1 == 0:
        return None, True
    return y / (x1 / 6.0), False


def compute_shared_features(window: Sequence[object]) -> SharedFeatures:
    if len(window) != 70:
        return SharedFeatures(False, False, None, None, None, None, None, None, None, False, False, None, None)
    reference = window[:60]
    recent = window[60:]
    reference_valid = all(bool(getattr(p, "good")) for p in reference)
    recent_valid = all(bool(getattr(p, "good")) for p in recent)
    if not reference_valid:
        return SharedFeatures(False, recent_valid, None, None, None, None, None, None, None, False, False, None, None)
    m60 = float(statistics.median(float(getattr(p, "v")) for p in reference))
    x1_up = sum(float(getattr(p, "v")) > m60 for p in reference)
    x1_down = sum(float(getattr(p, "v")) < m60 for p in reference)
    if not recent_valid:
        return SharedFeatures(True, False, m60, x1_up, None, None, x1_down, None, None, x1_up == 0, x1_down == 0, None, None)
    y_up = sum(float(getattr(p, "v")) > m60 for p in recent)
    y_down = sum(float(getattr(p, "v")) < m60 for p in recent)
    n_up, z_up = _ratio(x1_up, y_up)
    n_down, z_down = _ratio(x1_down, y_down)
    recent_median = float(statistics.median(float(getattr(p, "v")) for p in recent))
    return SharedFeatures(True, True, m60, x1_up, y_up, n_up, x1_down, y_down, n_down, z_up, z_down,
                          recent_median, recent_median - m60)


def _fit_recent(recent: Sequence[object]) -> tuple[float, float, float]:
    """OLS using actual minute offsets -10..-1; return fitted p(t), slope, RMSE."""
    xs = [float(i) for i in range(-10, 0)]
    ys = [float(getattr(p, "v")) for p in recent]
    xbar = sum(xs) / 10.0
    ybar = sum(ys) / 10.0
    sxx = sum((x - xbar) ** 2 for x in xs)
    slope = sum((x - xbar) * (y - ybar) for x, y in zip(xs, ys)) / sxx
    intercept = ybar - slope * xbar
    residuals = [y - (intercept + slope * x) for x, y in zip(xs, ys)]
    rmse = math.sqrt(sum(r * r for r in residuals) / len(residuals))
    return intercept, slope, rmse


def evaluate_integrated(
    tag_id: str,
    window: Sequence[object],
    current_value: float,
    limits: EngineeringLimits,
    params: IntegratedParams,
    evaluation_time: str,
) -> IntegratedResult:
    params.validate()
    features = compute_shared_features(window)
    empty = dict(tag_id=tag_id, evaluation_time=evaluation_time, model_version=MODEL_VERSION, features=features)
    if not features.recent_valid:
        return IntegratedResult(**empty, direction=None, limit_value=None, estimated_minutes=None, slope=None,
                                fitted_at_t=None, rmse=None, drift_valid=features.reference_valid,
                                drift_support_valid=False, output_path="NONE", reason="RECENT_INSUFFICIENT", message=None)

    recent = window[-10:]
    fitted, slope, rmse = _fit_recent(recent)
    if current_value >= limits.high or current_value <= limits.low:
        return IntegratedResult(**empty, direction=None, limit_value=None, estimated_minutes=None, slope=slope,
                                fitted_at_t=fitted, rmse=rmse, drift_valid=features.reference_valid,
                                drift_support_valid=False, output_path="NONE", reason="LIVE_LIMIT_REACHED", message=None)
    if slope >= params.b_min:
        direction: Optional[Direction] = "HI"; limit_value = limits.high
        ratio = features.n_up
    elif slope <= -params.b_min:
        direction = "LO"; limit_value = limits.low
        ratio = features.n_down
    else:
        return IntegratedResult(**empty, direction=None, limit_value=None, estimated_minutes=None, slope=slope,
                                fitted_at_t=fitted, rmse=rmse, drift_valid=features.reference_valid,
                                drift_support_valid=False, output_path="NONE", reason="SLOPE_BELOW_MIN", message=None)

    if (direction == "HI" and fitted >= limit_value) or (direction == "LO" and fitted <= limit_value):
        return IntegratedResult(**empty, direction=direction, limit_value=limit_value, estimated_minutes=None,
                                slope=slope, fitted_at_t=fitted, rmse=rmse, drift_valid=features.reference_valid,
                                drift_support_valid=False, output_path="NONE", reason="FITTED_START_AT_LIMIT", message=None)
    ttl = (limit_value - fitted) / slope
    below_min = ttl < params.minimum_ttl_minutes and not math.isclose(ttl, params.minimum_ttl_minutes, rel_tol=0.0, abs_tol=1e-9)
    above_max = ttl > params.horizon_minutes and not math.isclose(ttl, params.horizon_minutes, rel_tol=0.0, abs_tol=1e-9)
    if not math.isfinite(ttl) or below_min or above_max:
        return IntegratedResult(**empty, direction=direction, limit_value=limit_value, estimated_minutes=None,
                                slope=slope, fitted_at_t=fitted, rmse=rmse, drift_valid=features.reference_valid,
                                drift_support_valid=False, output_path="NONE", reason="TTL_OUT_OF_RANGE", message=None)

    # A valid same-direction ratio at the forecast threshold is
    # mandatory for every live TTL output, including a near-perfect fit.
    span = max(1e-12, limits.high - limits.low)
    magnitude_ok = features.median_shift is not None and (
        features.median_shift >= params.shift_gate_pct * span if direction == "HI"
        else features.median_shift <= -params.shift_gate_pct * span
    )
    forecast_threshold = params.forecast_min_direction_ratio
    if forecast_threshold is None:
        forecast_threshold = params.drift_threshold
    support = features.reference_valid and ratio is not None and ratio >= forecast_threshold and magnitude_ok
    if not support:
        reason = "SAME_DIRECTION_N_REQUIRED" if ratio is None or ratio < forecast_threshold else "SHIFT_MAGNITUDE_REQUIRED"
        return IntegratedResult(**empty, direction=direction, limit_value=limit_value, estimated_minutes=None,
                                slope=slope, fitted_at_t=fitted, rmse=rmse, drift_valid=features.reference_valid,
                                drift_support_valid=support, output_path="NONE", reason=reason, message=None)
    # RMSE is retained as an auditable fit-quality diagnostic.  The completed
    # thesis method does not use it as an additional live output gate.
    path = "SAME_DIRECTION_N_AND_TTL_RANGE"
    message = f"依目前壓力趨勢與同向偏移，預估約 {round(ttl)} 分鐘後達 {direction} 界限"
    return IntegratedResult(**empty, direction=direction, limit_value=limit_value, estimated_minutes=ttl,
                            slope=slope, fitted_at_t=fitted, rmse=rmse, drift_valid=features.reference_valid,
                            drift_support_valid=support, output_path=path, reason="OUTPUT", message=message)
