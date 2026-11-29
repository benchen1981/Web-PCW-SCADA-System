"""Chapter-3 inference facade: one read, two independently stored results.

The 70-minute historical-data window is split into a 60-minute reference interval
``[t-70,t-10)`` and a 10-minute current interval ``[t-10,t)``.  The live
time-to-limit result uses one OLS fit and always requires valid same-direction
drift evidence. Drift and trend results are persisted separately. The live
model has no T-10/T-20/T-30 categories and no fused decision state.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, asdict
from typing import Dict, List, Literal, Optional, Sequence, Tuple

from app.config.topology import EngineeringLimits
from app.engine.minute_drift import MODEL_VERSION, evaluate_minute_drift
from app.engine.integrated_inference import IntegratedParams, evaluate_integrated

PredictionState = Literal[
    "NORMAL",
    "TREND_WARNING",
    "LIMIT_REACHED",
    "DISABLED",
    "INSUFFICIENT_DATA",
]
DriftState = Literal["NORMAL", "HI", "HIHI", "LO", "LOLO", "LIMIT_REACHED", "DISABLED", "INSUFFICIENT_DATA"]

WINDOW = 70
N10_SATURATED = 999.0
MIN_VALID_RATIO = 0.8
T_975_DF8 = 2.306

SEVERITY: Dict[PredictionState, int] = {
    "DISABLED": -2,
    "INSUFFICIENT_DATA": -1,
    "NORMAL": 0,
    "TREND_WARNING": 1,
    "LIMIT_REACHED": 2,
}


def severity_of(state: PredictionState) -> int:
    return SEVERITY.get(state, 0)


def _clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def _js_round(x: float) -> int:
    """Match JavaScript Math.round for non-negative values."""
    return int(math.floor(x + 0.5))


@dataclass(frozen=True)
class WindowPoint:
    v: float
    good: bool = True


@dataclass(frozen=True)
class EngineParams:
    sensitivity: float = 2.0
    slope_gate_pct: float = 5.0
    b_min: float = 0.002
    horizon_minutes: float = 30.0
    drift_threshold: float = 2.0
    drift_second_threshold: float = 2.5
    shift_gate_pct: float = 0.08
    sudden_gate_pct: float = 0.20
    sudden_min_points: int = 3
    minimum_ttl_minutes: float = 5.0


@dataclass
class PredictionResult:
    tag_id: str
    evaluation_time: str
    current_value: float
    base_avg_60: float
    m60: int
    m10: int
    n10: float
    slope: float
    state: PredictionState
    trigger_path: str = ""
    detector: Literal["FORECAST", "NONE"] = "NONE"
    drift_state: DriftState = "NORMAL"
    forecast_state: PredictionState = "NORMAL"
    drift_alert: bool = False
    forecast_alert: bool = False
    drift_trigger_path: str = ""
    forecast_trigger_path: str = ""
    forecast_horizon_minutes: Optional[float] = None
    forecast_limit: Optional[str] = None
    slope_ols: float = 0.0
    r2: float = 0.0
    ttl_minutes: Optional[float] = None
    ttl_limit: Optional[str] = None
    risk_score: int = 0
    valid_ratio: float = 0.0
    hold_count: int = 0
    drift_y: Optional[int] = None
    drift_x1: Optional[int] = None
    drift_x2: Optional[float] = None
    drift_level: Optional[str] = None
    drift_zero_denominator: bool = False
    drift_quality_status: str = "INSUFFICIENT_DATA"
    model_version: str = MODEL_VERSION
    integrated_direction: Optional[str] = None
    integrated_limit_value: Optional[float] = None
    integrated_minutes: Optional[float] = None
    integrated_fitted_at_t: Optional[float] = None
    integrated_rmse: Optional[float] = None
    integrated_output_path: str = "NONE"
    integrated_reason: str = "NOT_EVALUATED"
    integrated_message: Optional[str] = None
    n_up: Optional[float] = None
    n_down: Optional[float] = None
    same_direction_n: Optional[float] = None
    drift_threshold: float = 2.0
    drift_up_level: str = "NORMAL"
    drift_down_level: str = "NORMAL"

    def to_camel_dict(self) -> dict:
        payload = {
            "tagId": self.tag_id,
            "evaluationTime": self.evaluation_time,
            "currentValue": self.current_value,
            "baseAvg60": self.base_avg_60,
            "m60": self.m60,
            "m10": self.m10,
            "n10": self.n10,
            "slope": self.slope,
            "state": self.state,
            "triggerPath": self.trigger_path,
            "detector": self.detector,
            "driftState": self.drift_state,
            "forecastState": self.forecast_state,
            "driftAlert": self.drift_alert,
            "forecastAlert": self.forecast_alert,
            "driftTriggerPath": self.drift_trigger_path,
            "forecastTriggerPath": self.forecast_trigger_path,
            "forecastHorizonMinutes": self.forecast_horizon_minutes,
            "forecastLimit": self.forecast_limit,
            "slopeOls": self.slope_ols,
            "r2": self.r2,
            "ttlMinutes": self.ttl_minutes,
            "ttlLimit": self.ttl_limit,
            "riskScore": self.risk_score,
            "validRatio": self.valid_ratio,
            "holdCount": self.hold_count,
            "driftY": self.drift_y,
            "driftX1": self.drift_x1,
            "driftX2": self.drift_x2,
            "driftLevel": self.drift_level,
            "driftZeroDenominator": self.drift_zero_denominator,
            "driftQualityStatus": self.drift_quality_status,
            "modelVersion": self.model_version,
            "integratedDirection": self.integrated_direction,
            "integratedLimitValue": self.integrated_limit_value,
            "integratedMinutes": self.integrated_minutes,
            "integratedFittedAtT": self.integrated_fitted_at_t,
            "integratedRmse": self.integrated_rmse,
            "integratedOutputPath": self.integrated_output_path,
            "integratedReason": self.integrated_reason,
            "integratedMessage": self.integrated_message,
            "nUp": self.n_up,
            "nDown": self.n_down,
            "sameDirectionN": self.same_direction_n,
            "driftThreshold": self.drift_threshold,
        }
        # One PT inference round always exposes two independently traceable
        # results. They share the same read/features but are not collapsed into
        # one decision state.
        payload["driftResult"] = {
            "state": self.drift_state,
            "upState": self.drift_up_level,
            "downState": self.drift_down_level,
            "alert": self.drift_alert,
            "nUp": self.n_up,
            "nDown": self.n_down,
            "threshold": self.drift_threshold,
            "qualityStatus": self.drift_quality_status,
            "triggerPath": self.drift_trigger_path,
        }
        payload["trendResult"] = {
            "state": self.forecast_state,
            "alert": self.forecast_alert,
            "direction": self.integrated_direction,
            "limitValue": self.integrated_limit_value,
            "estimatedMinutes": self.integrated_minutes,
            "slope": self.slope_ols,
            "fittedAtT": self.integrated_fitted_at_t,
            "rmse": self.integrated_rmse,
            "sameDirectionN": self.same_direction_n,
            "threshold": self.drift_threshold,
            "outputPath": self.integrated_output_path,
            "reason": self.integrated_reason,
            "message": self.integrated_message,
        }
        return payload


def compute_n10(m60: int, m10: int) -> float:
    if m60 == 0 and m10 > 0:
        return N10_SATURATED
    if m60 == 0:
        return 0.0
    return m10 / (m60 / 6.0)


def ols(y: Sequence[float]) -> dict:
    n = len(y)
    if n < 3:
        return {"slope": 0.0, "intercept": float(y[0]) if n else 0.0, "r2": 0.0, "s": 0.0, "sxx": 0.0, "xbar": 0.0, "n": n}
    xbar = (n - 1) / 2.0
    ybar = sum(y) / n
    sxx = 0.0
    sxy = 0.0
    syy = 0.0
    for i, val in enumerate(y):
        dx = i - xbar
        dy = val - ybar
        sxx += dx * dx
        sxy += dx * dy
        syy += dy * dy
    slope = sxy / sxx if sxx > 0.0 else 0.0
    intercept = ybar - slope * xbar
    sse = sum((y[i] - (intercept + slope * i)) ** 2 for i in range(n))
    r2 = _clamp01(1.0 - sse / syy) if syy > 0.0 else 0.0
    s = math.sqrt(sse / max(1, n - 2))
    return {"slope": slope, "intercept": intercept, "r2": r2, "s": s, "sxx": sxx, "xbar": xbar, "n": n}


def prediction_band(fit: dict, h: float) -> float:
    if fit["n"] < 3 or fit["sxx"] == 0.0:
        return 0.0
    xh = fit["n"] - 1 + h
    return T_975_DF8 * fit["s"] * math.sqrt(1.0 + 1.0 / fit["n"] + ((xh - fit["xbar"]) ** 2) / fit["sxx"])


def classify_limit(val: float, lim: EngineeringLimits) -> Optional[str]:
    if val >= lim.high_high:
        return f"HH ({lim.high_high})"
    if val >= lim.high:
        return f"H ({lim.high})"
    if val <= lim.low_low:
        return f"LL ({lim.low_low})"
    if val <= lim.low:
        return f"L ({lim.low})"
    return None


def time_to_limit(value: float, slope: float, lim: EngineeringLimits, horizon_cap: float = 1440.0) -> Tuple[Optional[float], Optional[str]]:
    if not math.isfinite(slope) or abs(slope) < 1e-12:
        return None, None
    targets = (
        (("H", lim.high), ("HH", lim.high_high))
        if slope > 0.0
        else (("L", lim.low), ("LL", lim.low_low))
    )
    for name, target_val in targets:
        ahead = (value < target_val) if slope > 0.0 else (value > target_val)
        if ahead:
            minutes = (target_val - value) / slope
            return (minutes, name) if minutes <= horizon_cap else (None, None)
    return 0.0, ("HH" if slope > 0.0 else "LL")


def evaluate_window(
    tag_id: str,
    window: Sequence[WindowPoint],
    current_value: float,
    limits: EngineeringLimits,
    params: EngineParams,
    now_iso: str,
) -> PredictionResult:
    if len(window) < WINDOW:
        return PredictionResult(
            tag_id=tag_id,
            evaluation_time=now_iso,
            current_value=current_value,
            base_avg_60=0.0,
            m60=0,
            m10=0,
            n10=0.0,
            slope=0.0,
            state="INSUFFICIENT_DATA",
            trigger_path=f"[Hold] INSUFFICIENT_DATA (need {WINDOW} pts, have {len(window)})",
            drift_state="INSUFFICIENT_DATA",
            drift_up_level="INSUFFICIENT_DATA",
            drift_down_level="INSUFFICIENT_DATA",
            forecast_state="INSUFFICIENT_DATA",
            drift_trigger_path=f"INSUFFICIENT_DATA: need {WINDOW} points",
            forecast_trigger_path=f"INSUFFICIENT_DATA: need {WINDOW} points",
            valid_ratio=0.0,
        )

    w = window[-WINDOW:]
    valid_ratio = sum(1 for p in w if p.good) / WINDOW
    integrated = evaluate_integrated(
        tag_id, w, current_value, limits,
        IntegratedParams(
            b_min=params.b_min,
            horizon_minutes=params.horizon_minutes,
            minimum_ttl_minutes=params.minimum_ttl_minutes,
            drift_threshold=params.drift_threshold,
            drift_second_threshold=params.drift_second_threshold,
            shift_gate_pct=params.shift_gate_pct,
        ),
        now_iso,
    )
    minute_drift = evaluate_minute_drift(w, params.drift_threshold, params.drift_second_threshold)
    if not minute_drift.valid:
        ttl = integrated.estimated_minutes
        fstate: PredictionState = "TREND_WARNING" if ttl is not None else "INSUFFICIENT_DATA"
        return PredictionResult(
            tag_id=tag_id,
            evaluation_time=now_iso,
            current_value=current_value,
            base_avg_60=0.0,
            m60=0,
            m10=0,
            n10=0.0,
            slope=0.0,
            state=fstate,
            trigger_path=integrated.message or integrated.reason,
            detector="FORECAST" if ttl is not None else "NONE",
            drift_state="INSUFFICIENT_DATA",
            drift_up_level="INSUFFICIENT_DATA",
            drift_down_level="INSUFFICIENT_DATA",
            forecast_state=fstate,
            drift_trigger_path="INSUFFICIENT_DATA: incomplete reference or recent minute window",
            forecast_trigger_path=integrated.message or integrated.reason,
            forecast_alert=ttl is not None,
            forecast_horizon_minutes=ttl,
            forecast_limit=integrated.direction,
            ttl_minutes=ttl,
            ttl_limit=integrated.direction,
            valid_ratio=valid_ratio,
            drift_quality_status="INSUFFICIENT_DATA",
            integrated_direction=integrated.direction,
            integrated_limit_value=integrated.limit_value,
            integrated_minutes=integrated.estimated_minutes,
            integrated_fitted_at_t=integrated.fitted_at_t,
            integrated_rmse=integrated.rmse,
            integrated_output_path=integrated.output_path,
            integrated_reason=integrated.reason,
            integrated_message=integrated.message,
            n_up=integrated.features.n_up,
            n_down=integrated.features.n_down,
            same_direction_n=(integrated.features.n_up if integrated.direction == "HI" else integrated.features.n_down),
            drift_threshold=params.drift_threshold,
            model_version=integrated.model_version,
        )

    b_vals = [p.v for p in w[0:60]]
    p_vals = [p.v for p in w[60:65]]
    r_vals = [p.v for p in w[65:70]]
    last10 = [p.v for p in w[60:70]]
    base_avg_60 = float(integrated.features.m60)
    slope = (sum(r_vals) / len(r_vals) - sum(p_vals) / len(p_vals)) / 5.0
    m60 = int(integrated.features.x1_up or 0)
    m10 = int(integrated.features.y_up or 0)
    n10 = float(integrated.features.n_up or 0.0)

    span = max(1e-9, limits.high - limits.low)

    fit = ols(last10)

    ttl_min, ttl_lim = integrated.estimated_minutes, integrated.direction

    now_hit = current_value >= limits.high or current_value <= limits.low

    # Decision A — drift detection.  It compares the reference and current
    # windows and is only an early warning while the live PV is still between
    # the H/L limits.  It does not set or modify a forecast horizon.
    shift = integrated.features.median_shift or 0.0
    up_ok = shift >= params.shift_gate_pct * span
    down_ok = shift <= -params.shift_gate_pct * span
    # A short abrupt in-limit change cannot accumulate ten shifted minutes.
    # Detect it independently when at least three completed minutes remain in
    # the same direction and the live displacement is at least 20% of the
    # engineering span.  This path affects drift only; it never creates a
    # trend time-to-limit output.
    tail = last10[-max(1, params.sudden_min_points):]
    sudden_up = len(tail) >= params.sudden_min_points and all(v > base_avg_60 for v in tail) and current_value - base_avg_60 >= params.sudden_gate_pct * span
    sudden_down = len(tail) >= params.sudden_min_points and all(v < base_avg_60 for v in tail) and base_avg_60 - current_value >= params.sudden_gate_pct * span
    up_level = "HIHI" if up_ok and integrated.features.n_up is not None and integrated.features.n_up >= params.drift_second_threshold else ("HI" if (up_ok and integrated.features.n_up is not None and integrated.features.n_up >= params.drift_threshold) or sudden_up else "NORMAL")
    down_level = "LOLO" if down_ok and integrated.features.n_down is not None and integrated.features.n_down >= params.drift_second_threshold else ("LO" if (down_ok and integrated.features.n_down is not None and integrated.features.n_down >= params.drift_threshold) or sudden_down else "NORMAL")
    drift_state = up_level if up_level != "NORMAL" else down_level
    drift_alert = drift_state != "NORMAL"
    if drift_alert:
        drift_trigger_path = (
            f"M60={integrated.features.m60:.6f}; N+={integrated.features.n_up}; "
            f"N-={integrated.features.n_down}; sudden_up={sudden_up}; "
            f"sudden_down={sudden_down} -> {drift_state}"
        )
    else:
        drift_state = "NORMAL"
        drift_trigger_path = (
            f"Avg60={base_avg_60:.6f}; Y={m10}; X1={m60}; "
            f"X2={minute_drift.x2:.6f}; N={n10:.6f} -> NO_DRIFT"
        )

    # Continuous time-to-limit is the only live trend output.
    forecast_state: PredictionState = "NORMAL"
    forecast_trigger_path = integrated.reason
    forecast_horizon_minutes: Optional[float] = None
    forecast_limit: Optional[str] = None
    forecast_alert = False
    if integrated.estimated_minutes is not None:
        ttl = integrated.estimated_minutes
        forecast_state = "TREND_WARNING"
        forecast_alert = True
        forecast_horizon_minutes = ttl
        forecast_limit = integrated.direction
        forecast_trigger_path = integrated.message or "INTEGRATED_TTL"
    elif integrated.reason == "LIVE_LIMIT_REACHED":
        forecast_state = "LIMIT_REACHED"
        forecast_alert = False
        forecast_trigger_path = integrated.reason
    else:
        forecast_state = "NORMAL"
        forecast_alert = False
        forecast_horizon_minutes = None
        forecast_limit = None
        forecast_trigger_path = integrated.reason
    # Backward-compatible aliases: state/triggerPath now mean forecast only.
    state = forecast_state
    detector: Literal["FORECAST", "NONE"] = "FORECAST" if forecast_state != "NORMAL" else "NONE"
    trigger_path = forecast_trigger_path

    centre = limits.baseline if limits.baseline is not None else (limits.high + limits.low) / 2.0
    margin_factor = _clamp01(abs(current_value - centre) / (span / 2.0))
    ttl_factor = 0.0 if ttl_min is None else _clamp01(1.0 - ttl_min / 60.0)
    if n10 >= N10_SATURATED:
        density_factor = 1.0
    else:
        density_factor = _clamp01(n10 / 2.5)
    risk = 100.0 * _clamp01(0.4 * margin_factor + 0.4 * ttl_factor + 0.2 * density_factor)
    floor_map: Dict[PredictionState, float] = {"LIMIT_REACHED": 100.0, "TREND_WARNING": 50.0}
    risk = max(risk, floor_map.get(state, 0.0))
    if state == "NORMAL":
        risk = min(risk, 49.0)

    return PredictionResult(
        tag_id=tag_id,
        evaluation_time=now_iso,
        current_value=current_value,
        base_avg_60=base_avg_60,
        m60=m60,
        m10=m10,
        n10=n10,
        slope=slope,
        state=state,
        trigger_path=trigger_path,
        detector=detector,
        drift_state=drift_state,  # type: ignore[arg-type]
        forecast_state=forecast_state,
        drift_alert=drift_alert,
        forecast_alert=forecast_alert,
        drift_trigger_path=drift_trigger_path,
        forecast_trigger_path=forecast_trigger_path,
        forecast_horizon_minutes=forecast_horizon_minutes,
        forecast_limit=forecast_limit,
        slope_ols=fit["slope"],
        r2=fit["r2"],
        ttl_minutes=ttl_min,
        ttl_limit=ttl_lim,
        risk_score=_js_round(risk),
        valid_ratio=valid_ratio,
        hold_count=0,
        drift_y=m10,
        drift_x1=m60,
        drift_x2=minute_drift.x2,
        drift_level=drift_state,
        drift_up_level=up_level,
        drift_down_level=down_level,
        drift_zero_denominator=minute_drift.zero_denominator,
        drift_quality_status=minute_drift.quality_status,
        model_version=integrated.model_version,
        integrated_direction=integrated.direction,
        integrated_limit_value=integrated.limit_value,
        integrated_minutes=integrated.estimated_minutes,
        integrated_fitted_at_t=integrated.fitted_at_t,
        integrated_rmse=integrated.rmse,
        integrated_output_path=integrated.output_path,
        integrated_reason=integrated.reason,
        integrated_message=integrated.message,
        n_up=integrated.features.n_up,
        n_down=integrated.features.n_down,
        same_direction_n=(integrated.features.n_up if integrated.direction == "HI" else integrated.features.n_down),
        drift_threshold=params.drift_threshold,
    )


class DriftForecastEngine:
    """Compatibility wrapper; every call returns both independent decisions.

    The previous implementation latched a single fused state.  That behaviour
    is intentionally removed because it could cause a drift decision to alter
    the forecast result.  Alarm persistence belongs to the alarm state machine,
    not to the inference model.
    """

    def __init__(self, release_hold: int = 3) -> None:
        self.release_hold = max(0, int(release_hold))
        self._latch: Dict[str, dict] = {}

    def set_release_hold(self, n: int) -> None:
        self.release_hold = max(0, int(n))

    def reset(self, tag_id: Optional[str] = None) -> None:
        if tag_id:
            self._latch.pop(tag_id, None)
        else:
            self._latch.clear()

    def evaluate(
        self,
        tag_id: str,
        window: Sequence[WindowPoint],
        current_value: float,
        limits: EngineeringLimits,
        params: EngineParams,
        now_iso: str,
    ) -> PredictionResult:
        return evaluate_window(tag_id, window, current_value, limits, params, now_iso)


def evaluate_pair(pts_pred: PredictionResult, ptr_pred: PredictionResult) -> dict:
    """Display-only Supply/Return summary; it does not form a joint decision."""
    s_sev = severity_of(pts_pred.state)
    r_sev = severity_of(ptr_pred.state)
    pair_state = pts_pred.state if s_sev >= r_sev else ptr_pred.state
    parts = pts_pred.tag_id.split(".")
    return {
        "systemId": parts[0],
        "submainId": parts[1],
        "supplyTag": pts_pred.tag_id,
        "returnTag": ptr_pred.tag_id,
        "supplyPressure": round(pts_pred.current_value, 4),
        "returnPressure": round(ptr_pred.current_value, 4),
        "pairDeltaP": round(pts_pred.current_value - ptr_pred.current_value, 4),
        "supplyState": pts_pred.state,
        "returnState": ptr_pred.state,
        "supplyDriftState": pts_pred.drift_state,
        "returnDriftState": ptr_pred.drift_state,
        "supplyForecastState": pts_pred.forecast_state,
        "returnForecastState": ptr_pred.forecast_state,
        "pairState": pair_state,
        "couplingMode": "NOT_APPLICABLE",
        "pairRiskScore": max(pts_pred.risk_score, ptr_pred.risk_score),
    }
