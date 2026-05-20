"""Parameter dynamics patterns for Phase 4 scenario richness.

Each pattern implements a value(tick: int) -> float method.  Patterns are
stateless once constructed; the caller supplies the tick counter.

Available patterns
------------------
StaticPattern         - constant value every tick
SinusoidalPattern     - sinusoidal oscillation around a nominal
RandomWalkPattern     - Brownian random walk with deterministic seed
DriftPattern          - linear drift from nominal, optionally clamped
StepPattern           - static until step_at_tick, then jumps; optionally recovers
ThresholdPattern      - wraps another pattern and signals when threshold is crossed
"""

from __future__ import annotations

import math
import random
from abc import ABC, abstractmethod
from dataclasses import dataclass, field


class ParameterPattern(ABC):
    """Abstract base class for parameter value patterns."""

    @abstractmethod
    def value(self, tick: int) -> float:
        """Return the parameter value for the given simulation tick."""

    @classmethod
    def from_config(cls, config: dict[str, object]) -> "ParameterPattern":
        """Factory: build the correct pattern from a YAML/dict config block."""
        pattern_type = str(config.get("pattern", "sinusoidal"))
        if pattern_type == "static":
            return StaticPattern(value=float(config["value"]))  # type: ignore[arg-type]
        if pattern_type == "sinusoidal":
            return SinusoidalPattern(
                nominal=float(config.get("nominal", 1.0)),  # type: ignore[arg-type]
                amplitude=float(config.get("amplitude", 0.1)),  # type: ignore[arg-type]
                period_ticks=int(config.get("period_ticks", 20)),  # type: ignore[arg-type]
            )
        if pattern_type == "random_walk":
            return RandomWalkPattern(
                nominal=float(config.get("nominal", 1.0)),  # type: ignore[arg-type]
                step_size=float(config.get("step_size", 0.1)),  # type: ignore[arg-type]
                seed=int(config.get("seed", 0)),  # type: ignore[arg-type]
            )
        if pattern_type == "drift":
            return DriftPattern(
                nominal=float(config.get("nominal", 1.0)),  # type: ignore[arg-type]
                drift_rate_per_tick=float(config.get("drift_rate_per_tick", 0.01)),  # type: ignore[arg-type]
            )
        if pattern_type == "step":
            return StepPattern(
                nominal=float(config.get("nominal", 1.0)),  # type: ignore[arg-type]
                step_at_tick=int(config.get("step_at_tick", 10)),  # type: ignore[arg-type]
                step_value=float(config.get("step_value", 10.0)),  # type: ignore[arg-type]
                recovery_at_tick=config.get("recovery_at_tick"),  # type: ignore[arg-type]
                recovery_value=config.get("recovery_value"),  # type: ignore[arg-type]
            )
        raise ValueError(f"Unknown pattern type: {pattern_type!r}")


@dataclass
class StaticPattern(ParameterPattern):
    """Constant value every tick."""

    value_: float

    def __init__(self, value: float) -> None:
        self.value_ = value

    def value(self, tick: int) -> float:  # noqa: ARG002
        return self.value_


@dataclass
class SinusoidalPattern(ParameterPattern):
    """Sinusoidal oscillation around a nominal value.

    v(t) = nominal + amplitude * sin(2π * tick / period_ticks)
    """

    nominal: float
    amplitude: float
    period_ticks: int

    def value(self, tick: int) -> float:
        return self.nominal + self.amplitude * math.sin(2 * math.pi * tick / max(1, self.period_ticks))


@dataclass
class RandomWalkPattern(ParameterPattern):
    """Brownian random walk with a deterministic seed.

    The walk is pre-computed lazily: values for ticks beyond the current
    cache are generated on demand, so calls must always go tick=0,1,2,...
    For out-of-order access, use value_at() which rebuilds from seed each time.
    """

    nominal: float
    step_size: float
    seed: int
    _cache: list[float] = field(default_factory=list, init=False, repr=False)
    _rng: random.Random = field(default=None, init=False, repr=False)  # type: ignore[assignment]

    def __post_init__(self) -> None:
        self._rng = random.Random(self.seed)
        self._cache = [self.nominal]

    def value(self, tick: int) -> float:
        while len(self._cache) <= tick:
            prev = self._cache[-1]
            delta = self._rng.gauss(0, self.step_size)
            self._cache.append(prev + delta)
        return self._cache[tick]


@dataclass
class DriftPattern(ParameterPattern):
    """Linear drift from a nominal value.

    v(t) = nominal + drift_rate_per_tick * tick
    """

    nominal: float
    drift_rate_per_tick: float

    def value(self, tick: int) -> float:
        return self.nominal + self.drift_rate_per_tick * tick


@dataclass
class StepPattern(ParameterPattern):
    """Static value until step_at_tick; then jumps to step_value.

    Optionally recovers to recovery_value at recovery_at_tick.
    """

    nominal: float
    step_at_tick: int
    step_value: float
    recovery_at_tick: int | None = None
    recovery_value: float | None = None

    def value(self, tick: int) -> float:
        if self.recovery_at_tick is not None and tick >= self.recovery_at_tick:
            return self.recovery_value if self.recovery_value is not None else self.nominal
        if tick >= self.step_at_tick:
            return self.step_value
        return self.nominal


@dataclass
class ThresholdPattern(ParameterPattern):
    """Wraps another pattern and signals when a threshold is crossed.

    Attributes
    ----------
    inner:           The underlying parameter pattern.
    threshold:       The value at which an exception should be set.
    exception_name:  The exception to set when threshold is exceeded.
    is_exceeded:     Read-only flag updated after each value() call.
    """

    inner: ParameterPattern
    threshold: float
    exception_name: str
    is_exceeded: bool = field(default=False, init=False)

    def value(self, tick: int) -> float:
        v = self.inner.value(tick)
        self.is_exceeded = v >= self.threshold
        return v
