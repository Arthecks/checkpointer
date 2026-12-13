"""Provider-neutral types for scoped usage snapshots and required budgets."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Context, Decimal, localcontext
from typing import Literal

State = Literal["ok", "warn", "stop", "unknown", "stale"]
Metric = Literal["manual", "quota", "tokens", "estimated_cost", "actual_charge", "context"]
Number = Decimal | int

# Enough digits for (100 - margin) * limit even at the smallest accepted scale.
MAX_DIGITS = 64
MAX_EXPONENT = 1000
BUDGET_PRECISION = MAX_EXPONENT + 2 * MAX_DIGITS + 3


def valid_number(value: object) -> bool:
    """Bound arithmetic and reject bool, floats and non-finite decimals."""
    if type(value) is int:
        return abs(value) < 10**MAX_DIGITS
    if not isinstance(value, Decimal) or not value.is_finite():
        return False
    parts = value.as_tuple()
    return len(parts.digits) <= MAX_DIGITS and abs(parts.exponent) <= MAX_EXPONENT


@dataclass(frozen=True)
class Thresholds:
    """Both percentages refer to the original limit."""

    warning_percent: Number = 80
    safety_margin_percent: Number = 0

    def __post_init__(self):
        warning, margin = self.warning_percent, self.safety_margin_percent
        if not (valid_number(warning) and valid_number(margin)
                and 0 < warning < 100 and 0 <= margin < 100):
            raise ValueError("Invalid threshold percentages")
        if self.warning_percent >= self.stop_percent:
            raise ValueError("Warning must be below the stop threshold")

    @property
    def stop_percent(self) -> Decimal:
        with localcontext(Context(prec=BUDGET_PRECISION)):
            return Decimal(100) - self.safety_margin_percent


@dataclass(frozen=True)
class Signal:
    """Use local labels only. All fields participate in matching."""

    provider: str
    scope: str
    source: str
    metric: Metric
    unit: str
    window: str
    bucket: str = "default"

    def __post_init__(self):
        labels = (self.provider, self.scope, self.source, self.metric, self.unit,
                  self.window, self.bucket)
        if not all(isinstance(label, str) and label.strip() for label in labels):
            raise ValueError("Signal labels must be nonempty strings")
        units = {"quota": "%", "context": "%", "tokens": "tokens"}
        if self.metric in units:
            if self.unit != units[self.metric]:
                raise ValueError("Incompatible metric and unit")
        elif self.metric in ("estimated_cost", "actual_charge"):
            if not (len(self.unit) == 3 and self.unit.isascii()
                    and self.unit.isalpha() and self.unit.isupper()):
                raise ValueError("Use a three-letter uppercase currency code")
        elif self.metric != "manual":
            raise ValueError("Unknown metric")


@dataclass(frozen=True)
class Observation:
    """One absolute snapshot. Missing or malformed data is evaluated as unknown."""

    signal: Signal
    value: Number | None
    observed_at: datetime | None
    resets_at: datetime | None = None


@dataclass(frozen=True)
class Rule:
    signal: Signal
    limit: Number
    max_age: timedelta
    thresholds: Thresholds = Thresholds()

    def __post_init__(self):
        if not isinstance(self.signal, Signal) or not isinstance(self.thresholds, Thresholds):
            raise ValueError("Invalid rule configuration")
        if not isinstance(self.max_age, timedelta) or self.max_age <= timedelta(0):
            raise ValueError("A positive maximum age is required")
        if not valid_number(self.limit) or self.limit <= 0:
            raise ValueError("Invalid budget limit")
        if self.signal.metric == "quota" and self.limit > 100:
            raise ValueError("Quota limit cannot exceed 100 percent")
        if self.signal.metric == "tokens" and self.limit != int(self.limit):
            raise ValueError("Token limit must be an integer")


@dataclass(frozen=True)
class Finding:
    signal: Signal
    state: State
    reason: str


@dataclass(frozen=True)
class Decision:
    state: State
    findings: tuple[Finding, ...]
