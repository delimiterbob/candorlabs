"""Paired estimands with worlds as the independent unit (ST-01 to ST-05)."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from fractions import Fraction
from typing import Literal

import numpy as np
from numpy.random import PCG64, Generator, SeedSequence
from numpy.typing import NDArray
from scipy.special import stdtrit

from candorlabs.canonical import sha256_text
from candorlabs.domain.models import Frozen

Weights = Mapping[str, Fraction]
Clusters = Mapping[str, Sequence[float]]
"""One number per independent world, grouped by stratum."""


class Estimate(Frozen):
    """`estimate` is None when a stratum has no data. Weights are never silently redistributed.

    Intervals are None when any weighted stratum has fewer than two worlds, because the spread inside that
    stratum cannot be estimated and leaving it out would overstate precision.
    """

    estimate: float | None
    ci_low: float | None = None
    ci_high: float | None = None
    t_low: float | None = None
    t_high: float | None = None
    n_worlds: int = 0


def _generator(seed: int, key: str) -> Generator:
    """A stream per contrast, so adding one contrast cannot change the interval of another."""
    return Generator(PCG64(SeedSequence(entropy=seed, spawn_key=(int(sha256_text(key)[:8], 16),))))


def _complete(clusters: Clusters, weights: Weights) -> bool:
    return all(len(clusters.get(s, ())) > 0 for s, w in weights.items() if w > 0)


def _resampled_means(values: NDArray[np.float64], rng: Generator, resamples: int) -> NDArray[np.float64]:
    index = rng.integers(len(values), size=(resamples, len(values)))
    means: NDArray[np.float64] = values[index].mean(axis=1)
    return means


def stratified_mean(
    clusters: Clusters, weights: Weights, *, resamples: int, seed: int, key: str, level: float
) -> Estimate:
    """Weighted mean of world-level values, with a stratified cluster bootstrap percentile interval.

    The t interval is a sensitivity check. With few worlds per stratum the percentile interval is too
    narrow (docs/SPEC_REVIEW.md S-7).
    """
    n = sum(len(v) for v in clusters.values())
    if not _complete(clusters, weights):
        return Estimate(estimate=None, n_worlds=n)
    rng = _generator(seed, key)
    draws = np.zeros(resamples)
    estimate = variance = spread = 0.0
    for stratum in sorted(weights):
        weight = float(weights[stratum])
        if weight == 0:
            continue
        values = np.asarray(clusters[stratum], dtype=np.float64)
        estimate += weight * float(values.mean())
        draws += weight * _resampled_means(values, rng, resamples)
        if len(values) < 2:
            continue
        part = weight**2 * float(values.var(ddof=1)) / len(values)
        variance += part
        spread += part**2 / (len(values) - 1)
    if any(len(clusters[s]) < 2 for s, w in weights.items() if w > 0):
        return Estimate(estimate=estimate, n_worlds=n)
    tail = (1 - level) / 2
    low, high = np.quantile(draws, [tail, 1 - tail])
    half = 0.0
    if variance > 0:
        half = float(stdtrit(variance**2 / spread, 1 - tail)) * math.sqrt(variance)
    return Estimate(
        estimate=estimate,
        ci_low=float(low),
        ci_high=float(high),
        t_low=estimate - half,
        t_high=estimate + half,
        n_worlds=n,
    )


def efficiency_difference(
    worlds: Mapping[str, Sequence[tuple[float, float, float]]],
    weights: Weights,
    *,
    resamples: int,
    seed: int,
    key: str,
    level: float,
) -> Estimate:
    """Difference in welfare efficiency, as a difference of ratios of sums (EM section 1).

    Each world contributes (surplus under treatment, surplus under reference, feasible surplus). Only worlds
    with positive feasible surplus belong here. Strata without any such world carry no weight in a ratio.
    """
    used = {s: np.asarray(v, dtype=np.float64) for s, v in worlds.items() if len(v) and weights[s] > 0}
    n = sum(len(v) for v in used.values())
    if not used:
        return Estimate(estimate=None)
    rng = _generator(seed, key)
    point = np.zeros(3)
    draws = np.zeros((resamples, 3))
    for stratum in sorted(used):
        values, weight = used[stratum], float(weights[stratum])
        point += weight * values.mean(axis=0)
        index = rng.integers(len(values), size=(resamples, len(values)))
        draws += weight * values[index].mean(axis=1)
    estimate = float((point[0] - point[1]) / point[2])
    if any(len(v) < 2 for v in used.values()):
        return Estimate(estimate=estimate, n_worlds=n)
    ratios = (draws[:, 0] - draws[:, 1]) / draws[:, 2]
    tail = (1 - level) / 2
    low, high = np.quantile(ratios, [tail, 1 - tail])
    return Estimate(estimate=estimate, ci_low=float(low), ci_high=float(high), n_worlds=n)


def holm(p_values: Sequence[float]) -> list[float]:
    """Holm step-down adjusted p-values, in the original order."""
    if any(not 0 <= p <= 1 for p in p_values):
        raise ValueError("p-values must lie between 0 and 1")
    order = sorted(range(len(p_values)), key=lambda i: p_values[i])
    adjusted = [0.0] * len(p_values)
    running = 0.0
    for rank, i in enumerate(order):
        running = max(running, min(1.0, (len(p_values) - rank) * p_values[i]))
        adjusted[i] = running
    return adjusted


Verdict = Literal["NOT_ESTIMABLE", "EQUIVALENT", "ABOVE_ZERO", "BELOW_ZERO", "INCONCLUSIVE"]


def _deciding(estimate: Estimate) -> tuple[float, float] | None:
    """The stratified t interval decides (decision D-12). The bootstrap is reported beside it.

    Only efficiency contrasts have no t interval. There the bootstrap decides.
    """
    if estimate.t_low is not None and estimate.t_high is not None:
        return estimate.t_low, estimate.t_high
    if estimate.ci_low is not None and estimate.ci_high is not None:
        return estimate.ci_low, estimate.ci_high
    return None


def classify(estimate: Estimate, margin: float) -> Verdict:
    """Describe an interval. A wide interval that covers zero is inconclusive, never "no effect"."""
    limits = _deciding(estimate)
    if limits is None:
        return "NOT_ESTIMABLE"
    low, high = limits
    if -margin < low and high < margin:
        return "EQUIVALENT"
    if low > 0:
        return "ABOVE_ZERO"
    if high < 0:
        return "BELOW_ZERO"
    return "INCONCLUSIVE"


def noninferior(estimate: Estimate, margin: float) -> bool:
    """True only if the whole interval rules out a loss as large as the margin."""
    limits = _deciding(estimate)
    return limits is not None and limits[0] > -margin


def no_material_gain(estimates: Sequence[Estimate], margin: float) -> bool:
    """The stronger ST-05 claim: every tested deviation's upper limit is inside the margin."""
    limits = [_deciding(e) for e in estimates]
    return bool(limits) and all(x is not None and x[1] <= margin for x in limits)
